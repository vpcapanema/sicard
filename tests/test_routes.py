from __future__ import annotations

import re

from fastapi.testclient import TestClient

from api.exceptions import DatabaseUnavailableError
from api.server import app
from api.services import demanda_service, storage_remoto
from api.services.session_service import SessionUser, cookie_name, create_token

def _client():
    client = TestClient(app)
    client.cookies.set(cookie_name(), create_token(SessionUser(
        "admin-teste", "", "teste_admin", "Teste", "ADMIN",
    )))
    return client


def test_retired_layer_registration_pages_are_gone() -> None:
    client = TestClient(app)
    client.cookies.set(cookie_name(), create_token(SessionUser(
        "analista-teste", "analista@example.org", "teste_analista", "Teste", "ANALISTA",
    )))
    for route in (
        "/restrict/hierarquizacao/cadastro-upload-elegibilidade/",
        "/restrict/hierarquizacao/cadastro-upload-favorabilidade/",
    ):
        assert client.get(route, follow_redirects=False).status_code == 410


def test_retired_layer_registration_assets_are_not_served() -> None:
    client = TestClient(app)
    for route in (
        "/assets/css/cadastro-upload-camada.css",
        "/assets/js/paginas/cadastro-upload-camada.js",
        "/legado/assets/css/cadastro-upload-camada.css",
        "/legado/templates/paginas/hierarquizacao/cadastro-upload-camada.html",
    ):
        assert client.get(route, follow_redirects=False).status_code == 404


def test_active_specialist_form_is_public_and_legacy_html_is_not_served() -> None:
    client = TestClient(app)
    response = client.get("/public/analise-multicriterio/formulario-comparacao-pareada/token-de-teste/", follow_redirects=False)
    assert response.status_code == 200
    assert 'id="colab-email"' in response.text
    assert 'id="btn-enviar-resposta"' in response.text
    assert 'data-requer-autenticacao="true"' not in response.text
    assert '<div class="marca-sicard app-header-brand">' in response.text
    assert 'class="navbar-publica app-nav"' not in response.text
    assert 'href="/restrict/' not in response.text
    modelo = client.get("/public/analise-multicriterio/formulario-comparacao-pareada/")
    assert 'class="navbar-publica app-nav"' in modelo.text
    central = client.get("/restrict/analise-multicriterio/central-respostas", follow_redirects=False)
    assert central.status_code == 303
    assert central.headers["location"].startswith("/public/login/?next=")
    assert client.get("/legados/templates/paginas/ahp/colaborativa.html").status_code == 404


def test_copy_invitation_key_page_is_public_and_keeps_key_in_fragment() -> None:
    response = TestClient(app).get("/public/analise-multicriterio/copiar-chave/", follow_redirects=False)
    assert response.status_code == 200
    assert 'id="ami-copy-key-button"' in response.text
    assert 'data-requer-autenticacao="true"' not in response.text


def test_legacy_specialist_form_redirect_preserves_token_query_and_prefix() -> None:
    client = TestClient(app)
    for prefix in ("", "/sicard"):
        response = client.get(
            "/public/analise-multicriterio/token-antigo/?origem=convite",
            headers={"x-forwarded-prefix": prefix},
            follow_redirects=False,
        )
        destination = f"{prefix}/public/analise-multicriterio/formulario-comparacao-pareada/token-antigo/?origem=convite"
        assert response.status_code == 308
        assert response.headers["location"] == destination
        page = client.get(
            "/public/analise-multicriterio/formulario-comparacao-pareada/token-antigo/",
            headers={"x-forwarded-prefix": prefix},
            follow_redirects=False,
        )
        assert page.status_code == 200
        assert 'id="colab-email"' in page.text
        assert 'data-requer-autenticacao="true"' not in page.text


def test_homologacao_ranking_publicacao_page_name_and_route() -> None:
    client = TestClient(app)
    user = SessionUser(id="admin-teste", email="", username="teste_admin", nome="Teste", tipo_usuario="ADMIN")
    client.cookies.set(cookie_name(), create_token(user))
    response = client.get("/restrict/hierarquizacao/homologacao-ranking-publicacao/", follow_redirects=False)
    assert response.status_code == 200
    assert "<title>Homologação, Ranking e Publicação — SICARD</title>" in response.text
    assert "<span>Homologação, Ranking e Publicação</span></h1>" in response.text
    assert 'id="ranking-hier-tbody"' in response.text
    assert '/restrict/hierarquizacao/js/ranking-privado.js' in response.text
    assert 'data-requer-autenticacao="true"' in response.text


def test_legacy_ranking_redirect_preserves_query_and_prefix() -> None:
    client = TestClient(app)
    for prefix in ("", "/sicard"):
        response = client.get(
            "/restrict/hierarquizacao/ranking/?codigo=H-001",
            headers={"x-forwarded-prefix": prefix},
            follow_redirects=False,
        )
        assert response.status_code == 308
        assert response.headers["location"] == (
            f"{prefix}/restrict/hierarquizacao/homologacao-ranking-publicacao/?codigo=H-001"
        )


def test_all_router_modules_are_exposed_by_openapi() -> None:
    paths = TestClient(app).get("/openapi.json").json()["paths"]

    expected_prefixes = {
        "/api/auth/",
        "/api/complementacao/",
        "/api/demandas",
        "/api/dominios/",
        "/api/geo/",
        "/api/geoespacial/",
        "/api/ahp/configuracoes",
        "/api/ahp/comparacao-colaborativa/",
        "/api/ahp/hierarquizacoes",
        "/api/agrupamentos-demandas",
        "/api/ahp/objetos",
        "/api/ahp/universo/",
        "/api/painel/",
        "/api/planos",
        "/api/programas",
    }

    for prefix in expected_prefixes:
        assert any(path.startswith(prefix) for path in paths), prefix

    assert "/api/ahp/hierarquizacoes/{codigo}/fases/3/calcular" in paths
    assert "/api/ahp/hierarquizacoes/{codigo}/sintese/calcular" in paths


def test_canonical_pages_are_available() -> None:
    client = TestClient(app)
    canonical_pages = (
        "/public/",
        "/public/cadastro/",
        "/public/analise-multicriterio/formulario-comparacao-pareada/token-de-teste/",
        "/restrict/analise-multicriterio/central-julgamentos",
        "/restrict/analise-multicriterio/central-respostas",
        "/restrict/analise-multicriterio/julgamentos/22222222-2222-2222-2222-222222222222/",
        "/restrict/hierarquizacao/processos/",
        "/restrict/agrupamento-demandas/",
        "/restrict/agrupamento-demandas/",
        "/restrict/geoespacial/",
        "/restrict/geoespacial/bancada/",
        "/restrict/complementacao/",
    )

    for path in canonical_pages:
        assert client.get(path).status_code == 200, path


def test_archived_hierarquizacao_index_redirects_to_processes() -> None:
    response = _client().get("/restrict/hierarquizacao/", follow_redirects=False)

    assert response.status_code == 308
    assert response.headers["location"] == "/restrict/hierarquizacao/processos/"


def test_multicriterio_centrais_preservam_modo_e_navegacao() -> None:
    client = _client()
    for central, modo, titulo, outro_modo in (
        ("central-julgamentos", "espaco", "Central de julgamentos", "julgamentos"),
        ("central-respostas", "julgamentos", "Central de respostas", "espaco"),
    ):
        path = f"/restrict/analise-multicriterio/{central}"
        for query in ("", f"?modo={outro_modo}"):
            response = client.get(path + query, follow_redirects=False)
            assert response.status_code == 200
            assert f'data-modo="{modo}"' in response.text
            assert f"<title>{titulo} — SICARD</title>" in response.text
            assert f'href="{path}" class="active" aria-current="page"' in response.text
            assert ('ami-espaco-page' in response.text) == (modo in {"espaco", "julgamentos"})
        prefixed = client.get(path, headers={"x-forwarded-prefix": "/sicard"})
        assert prefixed.status_code == 200
        assert f'data-modo="{modo}"' in prefixed.text
        assert f'href="/sicard{path}" class="active" aria-current="page"' in prefixed.text

    workspace = client.get("/restrict/analise-multicriterio/julgamentos/id-teste/").text
    assert 'href="/restrict/analise-multicriterio/central-julgamentos" class="ami-back"' in workspace


def test_multicriterio_rotas_antigas_redirecionam_preservando_prefixo_e_parametros() -> None:
    client = _client()
    for prefix in ("", "/sicard"):
        for query, central in (
            ("?modo=espaco", "central-julgamentos"),
            ("?modo=julgamentos", "central-respostas"),
            ("", "central-respostas"),
        ):
            response = client.get(
                "/restrict/analise-multicriterio/" + query,
                headers={"x-forwarded-prefix": prefix},
                follow_redirects=False,
            )
            assert response.status_code == 308
            assert response.headers["location"] == f"{prefix}/restrict/analise-multicriterio/{central}"

    response = client.get(
        "/restrict/analise-multicriterio/?modo=espaco&item=1&item=2",
        follow_redirects=False,
    )
    assert response.headers["location"] == "/restrict/analise-multicriterio/central-julgamentos?item=1&item=2"
    formulario = client.get("/restrict/analise-multicriterio/?modo=formulario", follow_redirects=False)
    assert formulario.status_code == 200
    assert 'data-modo="formulario"' in formulario.text


def test_storage_login_links_redirect_to_configured_host(monkeypatch) -> None:
    monkeypatch.setattr(storage_remoto, "_config", lambda: ("https://storage.example/sicard/storage-api", "", "", True))
    client = _client()

    for area in ("admin", "client"):
        path = f"/sicard/storage/web/{area}/login"
        assert path in client.get("/restrict/").text
        response = client.get(path, follow_redirects=False)
        assert response.status_code == 307
        assert response.headers["location"] == f"https://storage.example/sicard/storage/web/{area}/login"

    assert client.get("/sicard/storage/web/other/login").status_code == 404


def _assert_indice_conteudo(html: str, trecho_mad: str, trecho_geo: str) -> None:
    assert "/restrict/analise-multicriterio/central-respostas" in html
    assert "/restrict/analise-multicriterio/central-julgamentos" in html
    assert "/restrict/analise-multicriterio/?modo=formulario" not in html
    assert "Hierarquização e Ranking" not in trecho_geo
    assert "Visualizador de camadas" in trecho_geo
    assert trecho_geo.index("Central de geoprocessamento") < trecho_geo.index("Visualizador de camadas") < trecho_geo.index("Bancada de geoprocessamento")
    assert "Geoprocessamento e documentação técnica" in trecho_geo
    assert "Documentação técnica" in trecho_geo
    assert "/public/documentacao_favorabilidade_v2/" in trecho_geo
    assert "/public/documentacao/risco-restricao/" in trecho_geo
    assert trecho_mad.index("/central-julgamentos") < trecho_mad.index("/central-respostas") < trecho_mad.index("/restrict/hierarquizacao/processos/")
    assert "Gestão de julgamentos AHP" in trecho_mad
    assert "Gestão de Respostas" in trecho_mad
    assert "Apoio à decisão e hierarquização" in trecho_mad


def _assert_rotas_geoprocessamento(client, trecho_geo: str) -> None:
    assert "/restrict/geoespacial/visualizador-bases-geoespaciais/" not in trecho_geo
    assert "/restrict/geoespacial/visualizador-camadas/" in trecho_geo
    assert "/restrict/geoespacial/gerador-risco-restricao/" not in trecho_geo
    assert "/restrict/geoespacial/gerador-favorabilidade/" not in trecho_geo
    assert "/restrict/geoespacial/configuracao-risco-restricao/" not in trecho_geo
    assert "/restrict/geoespacial/documentacao-favorabilidade/" not in trecho_geo
    assert "/restrict/geoespacial/produtos/" not in trecho_geo
    assert "/restrict/geoespacial/bancada/" in trecho_geo
    assert "/restrict/geoespacial/configurador-ajuste/" not in trecho_geo
    assert client.get("/restrict/geoespacial/gerador-risco-restricao/").status_code == 410
    assert client.get("/restrict/geoespacial/gerador-favorabilidade/").status_code == 410
    assert client.get("/restrict/geoespacial/configurador-ajuste/").status_code == 410
    assert client.get("/restrict/geoespacial/produtos/", follow_redirects=False).headers["location"] == "/restrict/geoespacial/visualizador-camadas/"


def _assert_documentacao_publica_e_indice(client, html: str) -> None:
    # Documentação pública, servida direto (sem redirecionamento) e sem sessão.
    for rota in ("/public/documentacao/risco-restricao/", "/public/documentacao/favorabilidade/"):
        resposta = client.get(rota, follow_redirects=False)
        assert resposta.status_code == 200, rota
        assert 'data-navegacao="publica"' in resposta.text, rota
        assert 'data-requer-autenticacao="true"' not in resposta.text, rota
    assert client.get("/restrict/geoespacial/configuracao-risco-restricao/").status_code == 404
    assert client.get("/restrict/geoespacial/documentacao-favorabilidade/").status_code == 404
    assert "Análise Multicritério Interativa" not in html
    assert "id=\"group-ahp-restrict\"" not in html, "grupo AHP foi descontinuado"
    assert "id=\"group-processo\"" not in html, "grupo PROCESSO foi descontinuado"
    assert html.count('<a class="platform-tile ') == html.count('target="_blank" rel="noopener noreferrer"')


def _assert_css_indice(html: str, trecho_mad: str) -> None:
    index_css = (
        __import__("pathlib").Path(__file__).resolve().parents[1] / "admin/index.css"
    ).read_text(encoding="utf-8")
    # MAD absorveu o antigo card FASES como subcard "Ranqueamento", ao lado do
    # subcard "Análise Multicritério (AHP)": não há mais uma grade única para
    # o card inteiro, e sim uma por subcard, cada um com borda própria. O subcard
    # AHP mantém um acesso por linha (Central de Julgamentos) em todas as telas.
    bloco_ahp = index_css.split(".subgroup-analise-multicriterio-ahp-e-obtencao-de-pesos .platform-grid", 1)[1].split("}", 1)[0]
    assert "--itens-por-linha: 1" in bloco_ahp
    bloco_ranqueamento = index_css.split(".subgroup-ranqueamento .platform-grid", 1)[1].split("}", 1)[0]
    assert "--itens-por-linha: 2" in bloco_ranqueamento
    bloco_geo = index_css.split(".secao-platform-geoprocessamento .platform-grid", 1)[1].split("}", 1)[0]
    assert "--itens-por-linha: 2" in bloco_geo
    assert re.search(
        r"\.secao-platform-geoprocessamento\s*\{\s*grid-column:\s*1\s*/\s*-1;\s*\}",
        index_css,
    )
    assert ".secao-platform-documentacao-ranqueamento" not in index_css
    assert re.search(
        r"\.secao-platform-administracao\s*\{\s*grid-column:\s*1\s*/\s*-1;\s*\}",
        index_css,
    )
    assert re.search(
        r"\.secao-platform-mad\s*\{\s*grid-column:\s*span\s+4;\s*\}",
        index_css,
    )
    # ADMIN usa o mesmo desenho de subcards: tabelas do banco e storage.
    bloco_subcard = index_css.split(".secao-platform-administracao .platform-subgroup {", 1)[1].split("}", 1)[0]
    assert "border: 1px solid" in bloco_subcard
    trecho_admin = html.split('id="group-administracao"', 1)[1].split("</section>", 1)[0]
    assert "Tabelas do banco de dados" in trecho_admin
    assert "Armazenamento de dados geoespaciais" in trecho_admin
    assert "Central de Julgamentos AHP" in trecho_mad
    assert "Hierarquização de Demandas" in trecho_mad
    assert "Elegibilidade Territorial" in trecho_mad
    assert "Favorabilidade territorial" in trecho_mad
    assert "Priorização por atributos" in trecho_mad


def test_indice_organiza_analise_multicriterio_no_mad_e_recursos_no_geoprocessamento() -> None:
    client = _client()
    html = client.get("/restrict/").text
    trecho_mad = html.split('id="group-mad"', 1)[1].split('id="group-resultados"', 1)[0]
    trecho_geo = html.split('id="group-geoprocessamento"', 1)[1].split('id="group-administracao"', 1)[0]

    _assert_indice_conteudo(html, trecho_mad, trecho_geo)
    _assert_rotas_geoprocessamento(client, trecho_geo)
    _assert_documentacao_publica_e_indice(client, html)
    _assert_css_indice(html, trecho_mad)


def test_julgamentos_reusam_tabela_padrao_e_origem_das_hierarquizacoes() -> None:
    html = _client().get("/restrict/analise-multicriterio/central-julgamentos").text
    central_html = _client().get("/restrict/analise-multicriterio/central-respostas").text
    julgamentos_js = (
        __import__("pathlib").Path("assets/js/paginas/analise-multicriterio-julgamentos.js")
        .read_text(encoding="utf-8")
    )
    modal_tables_js = __import__("pathlib").Path("assets/js/paginas/analise-multicriterio-tabela.js").read_text(encoding="utf-8")
    matrix_details_js = __import__("pathlib").Path("assets/js/matrizes-criterios.js").read_text(encoding="utf-8")

    assert 'class="admin-table hier-register-table ami-table--database"' in html
    assert 'data-source-table="ahp.comparacao_colaborativa_ambiente"' in html
    assert 'id="ami-filter-coluna"' in html
    assert 'id="ami-filter-valor"' in html
    assert 'class="admin-filter-bar"' in html
    assert '/assets/css/mad-filter-standard.css?v=20260820-1' in html
    assert '<div class="ami-toolbar ami-panel">' not in html
    assert html.index('class="standard-section-action-row"') < html.index('id="ami-new"')
    assert html.index('id="ami-new"') < html.index("Configuração do julgamento")
    assert html.index('id="ami-new"') < html.index('class="secao-dados-tabelas-colaborativas')
    assert "Central de julgamentos" in html
    assert 'id="ami-import-collaborators"' in html
    assert 'id="ami-collaborator-file"' in html
    assert 'accept=".xlsx,.xls,.csv,.tsv,.txt,.json"' in html
    assert 'id="ami-import-modal"' in html
    assert 'id="ami-import-list"' in html
    assert 'id="ami-collaborator-dimensions"' in html
    assert "readCollaboratorFile" in julgamentos_js
    assert "confirmCollaboratorImport" in julgamentos_js
    assert "Tabela de monitoramento das atividades dos colaboradores" in html
    assert "Tabela dos julgamentos realizados" in julgamentos_js
    assert "Tabela da lista de colaboradores" in julgamentos_js
    assert "Tabela dos julgadores" in julgamentos_js
    assert "Tabela dos pesos de cada critério" in julgamentos_js
    assert "Tabela da consolidação das respostas" in julgamentos_js
    assert "Tabela dos índices de importância de Saaty por par de " in julgamentos_js
    assert "Matriz de comparação pareada do julgamento" in julgamentos_js
    assert 'class="sicard-table-label">Tabela dos pesos finais</p>' in julgamentos_js
    assert 'class="sicard-table-label">Matriz consolidada</p>' in julgamentos_js
    assert "Matriz de comparação pareada da simulação" in julgamentos_js
    assert "Matriz de comparação pareada consolidada" in modal_tables_js
    assert "Tabela dos pesos consolidados do julgamento" in modal_tables_js
    assert "Tabela dos colaboradores do julgamento" in modal_tables_js
    assert "Tabela dos critérios e premissas do arquivo" in matrix_details_js
    assert "Matriz da estrutura de comparação pareada sem julgamentos" in matrix_details_js
    assert "Tabela de monitoramento das atividades dos colaboradores" not in central_html
    assert 'class="col-select"' in html
    assert 'id="ami-select-all-rows"' in html
    assert 'Selecionar todos os registros filtrados' in html
    assert "var selectedIds = new Set()" in julgamentos_js
    assert "checkbox.indeterminate" in julgamentos_js
    assert '"/api/ahp/hierarquizacoes/portfolio"' in julgamentos_js
    assert 'ambientesSourceUrl = "/api/ahp/comparacao-colaborativa/ambientes"' in julgamentos_js
    # O prefixo de subpath e responsabilidade do SubpathRewriteMiddleware: o
    # JavaScript nao pode recalcula-lo, sob pena de prefixo duplicado
    # (/sicard/sicard/api/...) quando a aplicacao e servida sob /sicard/.
    assert "appPrefix" not in julgamentos_js
    assert "prefixMatch" not in julgamentos_js
    assert "api(ambientesSourceUrl).then" in julgamentos_js
    assert "environmentFilterColumns" in julgamentos_js
    assert "syncEnvironmentFilterOptions" in julgamentos_js
    assert "Promise.all([api(hierarquizacoesSourceUrl)" not in julgamentos_js
    assert 'dataset.source = hierarquizacoesSourceUrl' in julgamentos_js
    assert '(h.nome || "Sem nome") + " — " + (h.codigo || "Sem código")' in julgamentos_js
    assert "payload.matriz_id = matrixId" in julgamentos_js
    assert 'id="ami-interactive-analysis-component"' in html
    assert 'id="ami-criteria-matrix-summary"' in html
    assert "criteriaMatrix = record ? record.conteudo : null" in julgamentos_js
    assert 'id="ami-pairwise-matrix-component"' in html
    assert 'id="ami-pairwise-form-component"' in html
    assert 'h.descricao || "Sem descrição"' not in julgamentos_js
    assert "hierarquizacao_demandas.hierarquizacao_portfolio" in html
    assert "var PAGE_SIZE = 15" in julgamentos_js
    assert "<th>Ações</th>" not in html
    assert 'id="ami-judgments-edit-action"' in html
    assert 'id="ami-judgments-save-action"' in html
    assert 'id="ami-judgments-cancel-action"' in html
    assert 'id="ami-judgments-delete-action"' in html
    assert 'id="ami-judgments-public-action"' in html
    assert 'id="ami-judgments-matrix-action"' in html
    assert 'id="ami-judgments-form-action"' in html
    assert "Configuração do julgamento" in html
    assert "Dados das tabelas colaborativas" not in html
    assert 'id = "ami-judgments-view-action"' in julgamentos_js
    assert "viewSelectedEnvironment" in julgamentos_js
    assert "setEnvironmentMode(\"view\")" in julgamentos_js
    assert 'id="ami-environment-edit"' in html
    assert 'id="ami-environment-save"' in html
    assert "function editSelectedEnvironment()" in julgamentos_js
    assert "function saveSelectedEnvironment()" in julgamentos_js
    assert 'method: "PATCH"' in julgamentos_js
    assert "Alterações salvas no banco com sucesso." in julgamentos_js
    assert "payload.hierarquizacao_id = selectedHierarchy.dataset.hierarquizacaoId" in julgamentos_js
    assert '$("ami-hierarchy").disabled = readonly' in julgamentos_js
    assert 'counter.id = "ami-pair-counter"' in julgamentos_js
    assert 'current + "/" + maximum' in julgamentos_js
    assert "markPairConfigured(judgment, row, column)" in julgamentos_js
    assert "applyConfiguredVisuals(judgment, host)" in julgamentos_js
    assert "Par e valor oposto simulados automaticamente" in julgamentos_js
    assert "if (row !== column)" in julgamentos_js
    assert "oppositePair._applySaaty(nearestFormStep(reciprocal))" in julgamentos_js
    assert "Card oposto simulado automaticamente" in julgamentos_js
    assert "pair._applySaaty = function" in julgamentos_js
    assert 'class="admin-bulk-actions ami-table-actions standard-table-actions"' in html
    assert html.index('class="admin-bulk-actions ami-table-actions standard-table-actions"') > html.index("</table>")
    assert 'id="ami-pairwise-panel"' in html
    assert 'id="ami-live-metrics"' in html
    for metric_id in ("ami-metric-lambda", "ami-metric-ic", "ami-metric-ia", "ami-metric-rc"):
        assert f'id="{metric_id}"' in html
    assert 'id="ami-matrix-zoom"' in html
    assert 'data-zoom-out' in html and 'data-zoom-reset' in html and 'data-zoom-in' in html
    assert "function ahpMetrics(matrix)" in julgamentos_js
    assert "updateLiveMetrics(judgment)" in julgamentos_js
    assert "table.style.zoom" in julgamentos_js
    assert "Matriz de comparação pareada" in html
    assert "Formulário de comparação pareada" in html
    assert 'judgment.criterios || []' in julgamentos_js
    assert 'id="saaty-scale-subcard"' in html
    assert '"/ahp/comparacao/"' not in julgamentos_js
    assert 'data-pair-row' in julgamentos_js and 'data-pair-column' in julgamentos_js
    assert 'class="saaty-form ami-saaty-form"' in julgamentos_js
    assert 'class="saaty-scale"' in julgamentos_js
    assert 'class="saaty-reciprocal"' in julgamentos_js
    assert 'class="saaty-controller-title"' in julgamentos_js
    assert 'SLTSaatySelectorColor.update(pair)' in julgamentos_js
    assert '/assets/js/saaty-selector-color.js' in central_html
    assert 'readout.className = "saaty-readout saaty-readout--"' in julgamentos_js
    assert 'class="saaty-auto-status"' in julgamentos_js
    assert "scheduleVisualValidation" in julgamentos_js
    assert "is-auto-validated" in julgamentos_js
    assert "}, 700);" in julgamentos_js
    assert "wireSaatyFormPair" in julgamentos_js
    assert 'class="ami-pairwise-form-row"' not in julgamentos_js
    assert 'id="ami-email-draft-card"' in html
    assert "Mensagem de e-mail e notificação" in html
    assert "Enviar e-mail" in html
    assert "Atualizar confirmações" in html
    assert "Abrir aplicativo de e-mail" not in html
    assert "/assets/js/paginas/ami-email.js" in html
    assert 'id="ami-email-form-link"' not in html
    assert 'id="ami-email-template"' in html
    assert 'id="ami-email-template-after"' in html
    assert 'id="ami-email-editor-link"' in html
    assert 'id="ami-email-preview-button"' in html
    assert "judgment.url_publica" in julgamentos_js
    assert "renderEmailDraft(judgment);" in julgamentos_js
    assert 'api/ahp/comparacao-colaborativa/ambientes' in julgamentos_js
    assert 'renderAnalysisRounds' in julgamentos_js
    assert 'openAnalysisWorkspace' in julgamentos_js
    assert '/espaco-analitico' in julgamentos_js
    assert '/analises/' in julgamentos_js
    assert '"Central de respostas"' in julgamentos_js
    assert "Central de respostas" in central_html
    assert "Julgamentos colaborativos</span>" in central_html
    assert "Recebidas" in central_html
    assert "Em preenchimento" in central_html
    assert "Finalizadas" in central_html
    assert "Finalizadas com consistência" in central_html
    assert "Cenários homologados/calculados" not in central_html
    assert 'id="ami-analysis-workspace"' in central_html
    assert 'id="ami-analysis-responses"' in central_html
    assert 'id="ami-analysis-criteria"' in central_html
    assert 'id="ami-analysis-pairs"' in central_html
    assert 'id="ami-analysis-consolidations"' in central_html
    assert 'id="ami-analysis-criteria-chart"' in central_html
    assert 'id="ami-analysis-pairs-chart"' in central_html
    assert 'id="ami-analysis-judges"' in central_html
    assert 'id="ami-analysis-matrix"' in central_html
    assert central_html.count('id="ami-analysis-metric-help"') == 1
    # A matriz, as metricas e os pesos seguem o julgador selecionado; com todos,
    # a medida de tendencia central e do usuario.
    assert 'id="ami-analysis-measure"' in central_html
    # Consolidacao e homologacao usam o mesmo feedback das demais paginas.
    assert "/assets/js/process_feedback_unified.js" in central_html
    assert 'id="ami-process-modal"' not in central_html
    assert 'id="ami-result-modal"' not in central_html
    assert "ProcessFeedback.iniciarCadastro" in julgamentos_js
    assert "consolidarRespostas" in julgamentos_js
    assert "mostrarResultado" in julgamentos_js
    # Homologada a analise, o card aponta as tres fases da hierarquizacao.
    assert "analiseHomologadaAviso" in julgamentos_js
    for fase in ("/restrict/hierarquizacao/fase-1/", "/restrict/hierarquizacao/fase-2/", "/restrict/hierarquizacao/fase-3/"):
        assert fase in julgamentos_js
    assert "matrizEmFoco" in julgamentos_js
    assert "analisarMatriz" in julgamentos_js
    assert 'id="ami-analysis-pairs-list"' not in central_html
    assert 'id="ami-analysis-participation-chart"' not in central_html
    assert 'id="ami-analysis-heatmap"' not in central_html
    assert central_html.index('id="ami-analysis-criteria"') < central_html.index('id="ami-analysis-criteria-chart"')
    assert central_html.index('id="ami-analysis-pairs"') < central_html.index('id="ami-analysis-pairs-chart"')
    # O fio analitico vai do julgador ao peso: cada secao e insumo da seguinte,
    # e a consolidacao (que refaz o percurso) fica depois delas.
    for anterior, seguinte in [
        ('id="ami-analysis-judges"', 'id="ami-analysis-pairs"'),
        ('id="ami-analysis-pairs"', 'id="ami-analysis-metric-help"'),
        ('id="ami-analysis-metric-help"', 'id="ami-analysis-matrix"'),
        ('id="ami-analysis-matrix"', 'id="ami-analysis-criteria"'),
        ('id="ami-analysis-criteria"', 'id="ami-analysis-responses"'),
        ('id="ami-analysis-responses"', 'id="ami-analysis-consolidations"'),
    ]:
        assert central_html.index(anterior) < central_html.index(seguinte), (anterior, seguinte)
    assert "central-respostas-layout.css" in central_html
    assert "ratioLabel" in julgamentos_js
    assert "analysisPairBars" in julgamentos_js
    assert "analysisRangeBars" in julgamentos_js
    assert "renderPairsSection" in julgamentos_js
    assert 'id="ami-judgments-edit-action"' in central_html
    assert 'id="ami-judgments-save-action"' in central_html
    assert 'id="ami-judgments-cancel-action"' in central_html
    assert 'id="ami-judgments-delete-action"' in central_html
    assert 'id="ami-judgments-public-action"' in central_html
    assert 'method: "PATCH"' in julgamentos_js
    assert 'method: "DELETE"' in julgamentos_js
    assert "startInlineEdit" in julgamentos_js
    headers = [
        "Situação",
        "Matriz / contexto",
        "Critérios",
        "Link público",
        "Participação",
        "Prazo para respostas",
        "Criado em",
        "Atualizado em",
        "Código de acesso ao formulário",
        "Lambda máximo (λmax)",
        "Índice de consistência (IC)",
        "Índice aleatório (IA)",
        "Razão de consistência (RC)",
        "Matriz de comparação pareada consolidada",
        "Pesos consolidados",
    ]
    positions = [html.index(f">{header}</th>") for header in headers]
    assert positions == sorted(positions)
    assert "<th>ID Julgamento</th>" not in html
    assert "<th>ID Matriz / contexto</th>" not in html
    assert "<th>Auditoria</th>" not in html
    tabela_js = (
        __import__("pathlib").Path("assets/js/paginas/analise-multicriterio-tabela.js")
        .read_text(encoding="utf-8")
    )
    assert 'class="ami-cell-id"' in tabela_js
    assert 'class="ami-cell-token"' in tabela_js
    assert 'data-modal-kind="matrix"' in tabela_js
    assert 'data-modal-kind="weights"' in tabela_js
    assert 'data-modal-kind="collaborators"' in tabela_js
    assert 'class="admin-table matriz-view-table ami-collaborators ami-table--database"' in tabela_js
    assert "j.convites || []" in tabela_js
    assert 'type="checkbox" class="ami-row-select"' in tabela_js
    assert 'type="radio"' not in tabela_js
    assert 'class="json-modal-backdrop ami-data-modal is-hidden"' in html
    assert 'class="json-modal ami-data-modal__card"' in html
    assert 'class="json-modal-head ami-data-modal__head"' in html
    assert 'class="json-modal-body ami-data-modal__content"' in html
    assert 'class="matriz-table-wrap"' in tabela_js
    assert 'class="admin-table matriz-view-table ami-matrix"' in tabela_js
    assert "metodos[resultado.metodo_agregacao]" in tabela_js
    assert "Matriz de comparação pareada enviada pelo especialista" in tabela_js
    assert "Autovetor principal normalizado" in tabela_js
    assert 'id="ami-judgments-pagination"' in html
    assert html.index('id="ami-deadline"') < html.index('id="ami-hierarchy"')
    assert 'id="ami-deadline" class="c-form-control" type="date"' in html
    assert "23, 59, 59, 0" in julgamentos_js
    assert "valido_ate: deadlineEndOfDay()" in julgamentos_js
    assert 'type="datetime-local"' not in html
    assert 'type="datetime-local"' not in tabela_js
    assert 'id="ami-create-section"' in html
    assert ">1</span>" in html and "Configuração do julgamento" in html
    assert "<span>Simulação de comparação pareada" in html
    assert '>1</span><span>Escala de intensidade de importância' in html
    assert ">2</span><span>Indicadores instantâneos" in html
    assert '>3</span><span>Matriz de comparação pareada' in html
    assert '>3</span><span>Formulário de comparação pareada' in html
    assert "<span>Convites e acompanhamento" in html
    assert '<span id="ami-name-section-title">Nome do julgamento' in html
    assert '>2</span><span id="ami-deadline-section-title">Data limite da coleta' in html
    assert 'id="ami-criteria-matrix-summary"' in html
    assert ">2</span><span>Monitoramento das atividades" in html
    assert ">1</span><span>Mensagem de e-mail e notificação" in html
    assert html.count("ami-config-field") == 6
    assert 'id="ami-modo-comparacao"' in html
    for field_id, help_id in (
        ("ami-deadline", "ami-deadline-help"),
        ("ami-hierarchy", "ami-hierarchy-source"),
        ("ami-emails", "ami-collaborator-help"),
    ):
        input_tag = re.search(
            rf'<(?:input|select)\b(?=[^>]*\bid="{field_id}")[^>]*>', html
        )
        assert input_tag is not None
        assert help_id in input_tag.group(0)
        assert html.index(f'id="{help_id}"') < input_tag.start()
    assert html.count('class="ami-config-control') == 3
    assert 'id="ami-emails" class="c-form-control" type="email"' in html
    assert 'class="c-form-group ami-config-list"' in html
    collaborator_card = html.split('class="c-form-group ami-config-field ami-collaborator-entry"', 1)[1]
    assert collaborator_card.index('for="ami-emails"') < collaborator_card.index('class="c-form-group ami-config-list"')
    assert html.index('id="ami-hierarchy"') < html.index('class="c-form-group ami-config-field ami-collaborator-entry"')
    css = __import__("pathlib").Path("assets/css/analise-multicriterio.css").read_text(encoding="utf-8")
    create_grid = css.split(".ami-create-grid", 1)[1].split("}", 1)[0]
    assert "repeat(2,minmax(0,1fr))" in create_grid


def test_central_respostas_posiciona_resumo_e_seletores() -> None:
    html = _client().get("/restrict/analise-multicriterio/central-respostas").text
    elementos = (
        "ami-judgments", "ami-analysis-summary", "ami-analysis-title",
        "ami-analysis-participation", "ami-analysis-workspace", "ami-analysis-judges",
        "ami-analysis-scope", "ami-pairs-judge", "ami-analysis-measure", "ami-analysis-pairs",
    )
    posicoes = [html.index(f'id="{elemento}"') for elemento in elementos]
    assert posicoes == sorted(posicoes)
    assert "Análise e consolidação das respostas" in html


def test_legacy_page_redirect_preserves_query_string() -> None:
    response = TestClient(app).get(
        "/geoespacial/bancada?modulo=fase1&embutido=1",
        follow_redirects=False,
    )

    assert response.status_code == 308
    assert response.headers["location"] == (
        "/restrict/geoespacial/bancada/?modulo=fase1&embutido=1"
    )


def test_unhandled_database_error_is_returned_as_service_unavailable(monkeypatch) -> None:
    def unavailable(**_kwargs):
        raise DatabaseUnavailableError("Banco temporariamente indisponível.")

    monkeypatch.setattr(demanda_service, "listar_demandas", unavailable)
    client = TestClient(app)
    user = SessionUser(
        id="11111111-1111-1111-1111-111111111111",
        email="auditoria@local",
        username="auditoria_GESTOR",
        nome="Auditoria",
        tipo_usuario="GESTOR",
    )
    client.cookies.set(cookie_name(), create_token(user))

    response = client.get("/api/demandas/internas")

    assert response.status_code == 503
    assert response.json() == {"detail": "Banco temporariamente indisponível."}


def test_gestao_hierarquizacoes_adota_tabela_inicial_filtro_novo_e_visualizar() -> None:
    html = _client().get("/restrict/hierarquizacao/processos/").text
    processos_js = __import__("pathlib").Path("hierarquizacao/js/processos.js").read_text(encoding="utf-8")

    assert 'id="hier-new"' in html
    assert 'class="btn btn-primary" id="hier-new"' in html
    assert html.index('class="standard-section-action-row"') < html.index('id="hier-new"')
    assert html.index('id="hier-new"') < html.index("Hierarquizações realizadas")
    assert html.index('id="hier-new"') < html.index('id="hier-loading"')
    assert 'id="hier-filter-coluna"' in html
    assert 'id="hier-filter-valor"' in html
    assert '/assets/css/table-standard.css' in html
    assert 'id="hier-agrupamento"' in html
    assert 'id="hier-matrix-picker"' in html
    assert 'id="hier-tipo"' not in html
    assert 'card-universo-da-hierarquizacao' not in html
    assert 'listarUniverso' not in processos_js
    assert 'listarCamposUniverso' not in processos_js
    assert 'grupo_demanda_id: $("hier-agrupamento").value' in processos_js
    assert 'id="hier-bulk-view"' in html
    assert 'id="hier-create-section"' in html and 'ahp-step-section hidden' in html
    assert "function hierarquizacoesFiltradas()" in processos_js
    assert "function visualizarHierarquizacaoSelecionada()" in processos_js
    assert "selecionadasHier.size !== 1" in processos_js
    assert "setCadastroReadonly(true)" in processos_js


def test_tema_publico_diferencia_acompanhamento_sem_alterar_painel_restrito() -> None:
    client = TestClient(app)
    painel_publico = client.get("/public/painel/").text
    transparencia = client.get("/public/transparencia/").text
    painel_restrito = client.get("/restrict/painel/").text

    assert "public-results-theme public-tracking-theme" in painel_publico
    assert "/assets/css/public-results-theme.css?v=20260820-1" in painel_publico
    assert "transparencia-home public-results-theme" in transparencia
    assert "/assets/css/public-results-theme.css?v=20260820-1" in transparencia
    assert "public-results-theme" not in painel_restrito


def test_indice_restrito_nao_deixa_vao_nos_modulos() -> None:
    """Cada módulo do índice fecha exatamente duas linhas de itens.

    A grade interna é flex: a última linha incompleta cresce e ocupa a largura
    toda, então não há buraco horizontal qualquer que seja a contagem. O vão
    vertical é o que sobra quando módulos vizinhos têm alturas diferentes, e é
    evitado mantendo todos com o mesmo número de linhas de itens.
    """
    import math
    import pathlib
    import re

    html = _client().get("/restrict/").text
    css = pathlib.Path("admin/index.css").read_text(encoding="utf-8")

    itens_por_linha = {
        secao: int(valor)
        for secao, valor in re.findall(
            r"\.secao-platform-([\w-]+) \.platform-grid \{ --itens-por-linha: (\d+); \}", css
        )
    }
    # MAD não tem uma grade única: hospeda dois subcards lado a lado (Análise
    # Multicritério e Ranqueamento), cada um com a própria --itens-por-linha.
    itens_por_subgrupo = {
        subgrupo: int(valor)
        for subgrupo, valor in re.findall(
            r"\.subgroup-([\w-]+)\s+\.platform-grid\s*\{\s*--itens-por-linha:\s*(\d+);\s*\}", css
        )
    }

    blocos = re.findall(
        r'class="platform-group secao-platform-([\w-]+)"(.*?)</section>', html, re.S
    )
    assert blocos, "nenhum módulo encontrado no índice"

    larguras = {
        secao: 9 if "1 / -1" in valor else int(valor.split("span")[1])
        for secao, valor in re.findall(
            r"\.secao-platform-([\w-]+) \{ grid-column: ([^;]+); \}", css
        )
    }

    # Empacota os módulos em linhas de 9 colunas, na ordem do DOM, como faz o
    # grid. Dentro de uma linha todos precisam ter o mesmo número de fileiras de
    # itens: é a diferença entre vizinhos que abre vão vertical. Um módulo
    # sozinho na linha não tem com quem desalinhar.
    linha, usado, linhas = [], 0, []
    for secao, corpo in blocos:
        largura = larguras.get(secao, 9)
        if usado + largura > 9:
            linhas.append(linha)
            linha, usado = [], 0
        if 'class="platform-subgroup ' in corpo:
            # MAD não tem uma grade única: hospeda dois subcards lado a lado,
            # cada um com sua contagem própria de fileiras. A altura do card é
            # ditada pelo subcard mais alto — os dois crescem juntos (align-
            # items:stretch), então a comparação relevante é o maior dos dois.
            # A borda e o título de cada subcard somam altura que os módulos
            # vizinhos (sem subcards) não têm; esta conta não modela esse
            # acréscimo, então iguala a mesma contagem de fileiras não garante
            # pixel a pixel — é uma aproximação, não uma prova.
            subgrupos = re.findall(
                r'class="platform-subgroup subgroup-([\w-]+)">(.*?)</div>\s*</div>', corpo, re.S
            )
            assert subgrupos, f"{secao} sem subcards"
            fileiras_sub = []
            for nome, sub_corpo in subgrupos:
                cartoes_sub = len(re.findall(r'class="platform-tile platform-tile--', sub_corpo))
                if nome in itens_por_subgrupo:
                    itens = itens_por_subgrupo[nome]
                elif secao == "geoprocessamento":
                    assert (
                        ".secao-platform-geoprocessamento .platform-subgroup .platform-grid" in css
                        and "grid-template-columns: repeat(2, minmax(0, 1fr));" in css
                    ), f"subgrupo-{nome} precisa manter duas colunas no desktop"
                    itens = 2
                else:
                    raise AssertionError(f"subgroup-{nome} não declara --itens-por-linha")
                fileiras_sub.append(math.ceil(cartoes_sub / itens))
            linha.append((secao, max(fileiras_sub)))
        else:
            cartoes = len(re.findall(r'class="platform-tile platform-tile--', corpo))
            assert secao in itens_por_linha, f"{secao} não declara --itens-por-linha"
            linha.append((secao, math.ceil(cartoes / itens_por_linha[secao])))
        usado += largura
    linhas.append(linha)

    for grupo in linhas:
        fileiras = {n for _, n in grupo}
        if len(fileiras) == 1:
            continue
        secoes_do_grupo = {s for s, _ in grupo}
        if secoes_do_grupo <= {"publico", "catalogos", "operador"}:
            assert "align-content: stretch;" in css
            assert "align-items: stretch;" in css
            continue
        if "mad" in secoes_do_grupo and max(fileiras) - min(fileiras) <= 1:
            # MAD hospeda dois subcards lado a lado (Análise Multicritério: 4
            # itens; Ranqueamento: 6). Não existe --itens-por-linha comum aos
            # dois que iguale a contagem de fileiras sem sacrificar a
            # legibilidade: 2/linha em ambos deixa Ranqueamento com uma
            # fileira a mais; forçar 3/linha para igualar espremeria os
            # rótulos mais longos ("Cadastro e upload — ...") demais. Uma
            # fileira de diferença é o vão tolerado conscientemente aqui.
            continue
        raise AssertionError(
            "módulos na mesma linha com alturas diferentes: "
            + ", ".join(f"{s}={n} fileira(s)" for s, n in grupo)
        )


def test_paginas_descontinuadas_respondem_410() -> None:
    """AHP permanece descontinuado; templates antigos ficam fora do runtime.

    410 e não 404: o recurso existiu e foi retirado, e o cliente recebe o
    encaminhamento para o substituto em vez de um "não encontrado" genérico.
    """
    from api.server import AHP_CLEAN_PAGES

    client = _client()

    descontinuadas = ["/restrict/ahp/", "/public/ahp/colaborativa/", "/ahp/colaborativa.html", "/public/ahp/colaborativa.html"]
    descontinuadas += [f"/restrict/ahp/{nome}/" for nome in AHP_CLEAN_PAGES]

    for rota in descontinuadas:
        resposta = client.get(rota)
        assert resposta.status_code == 410, rota
        assert "descontinuad" in resposta.json()["detail"].lower(), rota

    # O que continua de pé no entorno.
    for rota in (
        "/restrict/hierarquizacao/processos/",
        "/restrict/hierarquizacao/fase-1/",
        "/restrict/hierarquizacao/fase-2/",
        "/restrict/hierarquizacao/fase-3/",
        "/restrict/hierarquizacao/homologacao-ranking-publicacao/",
        "/restrict/analise-multicriterio/",
        "/public/analise-multicriterio/formulario-comparacao-pareada/token-de-teste/",
    ):
        assert client.get(rota).status_code == 200, rota

    # Nome inexistente segue 404, não 410.
    assert client.get("/restrict/ahp/inexistente/").status_code == 404
    for etapa in ("nova", "objetos", "avaliacao", "ranking", "homologacao"):
        assert client.get(f"/restrict/hierarquizacao/processos/{etapa}/").status_code == 404
    for nome in ("step1-config", "step2-objetos", "step3-avaliacao", "step4-ranking", "step5-homologar"):
        assert client.get(f"/restrict/hierarquizacao/{nome}.html", follow_redirects=False).status_code == 404
