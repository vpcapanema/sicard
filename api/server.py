"""
Servidor SLT — estáticos + API local.

SIGMA: somente LEITURA. Demandas: banco PostgreSQL SLT (demandas.projeto).
"""
from __future__ import annotations

from api import config as _config  # Carrega o .env antes de validar as montagens.
from api.storage_policy import configurar_temporarios

configurar_temporarios()

from urllib.parse import quote, urlencode
from contextlib import asynccontextmanager
import json
import os

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from api.error_handlers import registrar_tratadores
from api.exceptions import DatabaseUnavailableError, DemandaValidationError
from api.deps.auth import get_optional_session, require_admin, require_geospatial_access, require_operator
from api.deps.access_policy import module_for_path, read_only, page_allowed
from api.services import autorizacao as authz
from api.middleware.subpath_rewrite import SubpathRewriteMiddleware
from api.path_policy import project_path, relative_path
from api.repositories import pesquisa_experiencia_repository
from api.routers import api_router
from api.routers.comparacao_colaborativa import definir_cookie_inscricao
from api.services import email_convites as convites_service, storage_remoto
from api.services import comparacao_colaborativa_service as julgamento_service
from api.services.email_confirmacoes_automaticas import lifespan as email_lifespan
from api.services.lembretes_ahp_automaticos import lifespan as lembretes_lifespan
from api.services.usuarios_sigma_automaticos import lifespan as usuarios_lifespan
from api.services.session_service import SessionUser, cookie_name

@asynccontextmanager
async def lifespan(app: FastAPI):
    async with email_lifespan(app), usuarios_lifespan(app), lembretes_lifespan(app):
        yield


app = FastAPI(title="SLT — Apoio à Tomada de Decisão", version="1.1.0", lifespan=lifespan)
registrar_tratadores(app)
templates = Jinja2Templates(directory=str(project_path("templates")))


def render_page(request: Request, template_name: str, **context: object) -> Response:
    """Renderiza uma página pelo contrato comum de templates da aplicação."""
    user = getattr(request.state, "access_user", None)
    module = module_for_path(request.url.path)
    context["access_read_only"] = read_only(user, module)
    if module == 'mocad' and user and not authz.permite(user, 'mocad.analisar'):
        context['access_read_only'] = not (request.url.path.rstrip('/') == '/restrict/demandas' and any(authz.permite(user, c) for c in ('mocad.reverter_status_inline', 'mocad.reorganizar_hierarquia', 'mocad.excluir')))
    context["access_module"] = module or ""
    context["access_profile"] = user.tipo_usuario.strip().upper() if user else ""
    context['access_policy'] = {'modulo': module or '', 'permissoes': authz.concessoes(user),
                                'perfil_nome': (user.perfil_nome or user.tipo_usuario) if user else ''}
    context['can_page'] = lambda path: page_allowed(user, path)
    return templates.TemplateResponse(
        request=request,
        name=template_name,
        context=context,
        headers={"Cache-Control": "no-store"},
    )


@app.exception_handler(ValueError)
@app.exception_handler(RuntimeError)
@app.exception_handler(NotImplementedError)
async def handle_processing_error(_request: Request, exc: Exception) -> JSONResponse:
    """Converte erros de contrato/processamento em resposta legível para o componente."""
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.exception_handler(DatabaseUnavailableError)
async def handle_database_unavailable(
    _request: Request, exc: DatabaseUnavailableError
) -> JSONResponse:
    """Garante resposta 503 uniforme, inclusive em rotas internas."""
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.exception_handler(storage_remoto.StorageIndisponivel)
async def handle_storage_unavailable(
    _request: Request, exc: storage_remoto.StorageIndisponivel,
) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": str(exc)})

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# Precisa ficar mais à dentro que o GZip (adicionado depois = mais externo),
# para reescrever o corpo antes da compressão.
app.add_middleware(SubpathRewriteMiddleware)

app.include_router(api_router)


@app.middleware("http")
async def protect_restricted_pages(request: Request, call_next):
    path = request.url.path
    # Scripts e folhas de estilo não contêm dados de sessão; HTML legado também
    # passa pela guarda, antes de qualquer montagem estática.
    page = path.startswith("/restrict") and (
        "." not in path.rsplit("/", 1)[-1] or path.lower().endswith((".html", ".htm"))
    )
    if page or path.rstrip("/") == "/public/cadastro/nova-demanda":
        try:
            user = await run_in_threadpool(get_optional_session, request, request.cookies.get(cookie_name()))
        except HTTPException as exc:
            return JSONResponse({"detail": exc.detail}, status_code=exc.status_code,
                                headers={"Cache-Control": "no-store"})
        request.state.access_user = user
        if page and not user:
            prefix = request.headers.get("x-forwarded-prefix", "").rstrip("/")
            return RedirectResponse(
                prefix + "/public/login/?" + urlencode({"next": prefix + path + ("?" + request.url.query if request.url.query else "")}),
                status_code=303, headers={"Cache-Control": "no-store"},
            )
        if page and user:
            if not page_allowed(user, path):
                response = render_page(request, 'paginas/admin/acesso-negado.html',
                    acesso_negado='Seu perfil no SICARD não possui permissão para acessar esta página. Utilize os módulos autorizados no seu menu.')
                response.status_code = 403
                return response
    return await call_next(request)


@app.get("/sicard/storage/web/{area}/login", include_in_schema=False)
def pagina_login_storage(area: str, _user: SessionUser = Depends(require_admin)) -> RedirectResponse:
    if area not in ("admin", "client"):
        raise HTTPException(status_code=404)
    storage_api_url = storage_remoto._config()[0]
    storage_web_url = storage_api_url.removesuffix("/storage-api") + f"/storage/web/{area}/login"
    return RedirectResponse(storage_web_url)


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> FileResponse:
    return FileResponse(
        project_path("assets/img/brand/sicard-favicon.ico"),
        media_type="image/x-icon",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.get("/assets/js/navbar.js", include_in_schema=False)
def navbar_javascript() -> FileResponse:
    """Evita que uma versão obsoleta mantenha chamadas ao endpoint protegido."""
    return FileResponse(
        project_path("assets/js/navbar.js"),
        media_type="text/javascript",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/assets/js/admin-api.js", include_in_schema=False)
def admin_api_javascript() -> FileResponse:
    return FileResponse(
        project_path("assets/js/admin-api.js"),
        media_type="text/javascript",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/restrict/login.js", include_in_schema=False)
def admin_login_javascript() -> FileResponse:
    return FileResponse(
        project_path("admin/login.js"),
        media_type="text/javascript",
        headers={"Cache-Control": "no-store"},
    )


PUBLIC_CADASTRO_PAGES = {
    "nova-demanda": "nova-demanda.html",
    "catalogo-diretorias": "catalogo-diretorias.html",
    "catalogo-planos": "catalogo-planos.html",
    "catalogo-frentes-pli": "catalogo-frentes-pli.html",
    "catalogo-eixos-pef": "catalogo-eixos-pef.html",
}

RESTRICTED_PAGES = {
    "painel": "painel.html",
    "demandas": "demandas.html",
    "demanda": "analise_demanda.html",
    "revisao-status": "revisao-status.html",
    "complementacao": "complementacao.html",
    "central-pendencias": "central_pendencias.html",
    "solicitacao-complementacao": "solicitacao_complementacao.html",
    "sei-documentos": "sei_documentos.html",
}


@app.get("/public/", include_in_schema=False)
def pagina_inicial_publica(request: Request) -> Response:
    return render_page(request, "paginas/index.html")


@app.get("/public/cadastro/", include_in_schema=False)
def pagina_indice_cadastro(request: Request) -> Response:
    return render_page(request, "paginas/cadastro/index.html")


@app.get("/public/mapa-do-site/", include_in_schema=False)
def pagina_mapa_site(request: Request) -> Response:
    return render_page(request, "paginas/mapa-site.html")


@app.get("/public/cadastro/{pagina}/", include_in_schema=False)
def pagina_publica_cadastro(
    request: Request,
    pagina: str,
    user: SessionUser | None = Depends(get_optional_session),
) -> Response:
    arquivo = PUBLIC_CADASTRO_PAGES.get(pagina)
    if not arquivo:
        raise HTTPException(status_code=404, detail="Página pública não encontrada")
    if pagina == "nova-demanda":
        if user is None:
            prefix = request.headers.get("x-forwarded-prefix", "").rstrip("/")
            destination = prefix + request.url.path
            if request.url.query:
                destination += "?" + request.url.query
            return RedirectResponse(
                "/public/login/?" + urlencode({"next": destination}),
                status_code=303,
                headers={"Cache-Control": "no-store"},
            )
        try:
            if not page_allowed(user, request.url.path):
                authz.negar(user, 'acessar o formulário de cadastro', ('mocad.cadastrar_demanda',))
        except HTTPException as exc:
            if exc.status_code != 403:
                raise
            response = render_page(request, "paginas/cadastro/index.html", cadastro_acesso_negado=True)
            response.status_code = 403
            return response
    return render_page(request, f"paginas/cadastro/{arquivo}")


@app.get("/public/painel/", include_in_schema=False)
def pagina_painel_publico(request: Request) -> Response:
    return render_page(request, "paginas/painel/index.html")


@app.get("/public/documentacao/", include_in_schema=False)
def pagina_documentacao_publica(request: Request) -> Response:
    return render_page(request, "paginas/documentacao/index.html")


@app.get("/public/documentacao/glossario/", include_in_schema=False)
def pagina_glossario_publico(request: Request) -> Response:
    return render_page(request, "paginas/documentacao/glossario.html")


@app.get("/public/documentacao/visao-geral/", include_in_schema=False)
def pagina_visao_geral_sicard(request: Request) -> Response:
    return render_page(request, "paginas/documentacao/visao-geral.html")


@app.get("/public/documentacao/processo-hierarquizacao/", include_in_schema=False)
def pagina_processo_hierarquizacao(request: Request) -> Response:
    return render_page(request, "paginas/documentacao/processo-hierarquizacao.html")


@app.get("/public/documentacao/tutoriais/", include_in_schema=False)
def pagina_tutoriais_publicos(request: Request) -> Response:
    from api.services.tutoriais_publicos import catalogo

    return render_page(request, "paginas/documentacao/tutoriais.html", **catalogo())


@app.api_route("/public/documentacao/tutoriais/midias/{nome}", methods=["GET", "HEAD"], include_in_schema=False)
def midia_tutorial_publico(request: Request, nome: str) -> Response:
    from api.services.tutoriais_publicos import midia

    return midia(request, nome)


@app.get("/public/documentacao/risco-restricao/", include_in_schema=False)
def pagina_documentacao_risco_restricao(request: Request) -> Response:
    """Arcabouço teórico-conceitual de risco e restrição da Fase 1."""
    return render_page(request, "paginas/documentacao/risco-restricao.html")


@app.get("/public/documentacao/favorabilidade/", include_in_schema=False)
def pagina_documentacao_favorabilidade(request: Request) -> Response:
    """Documentação da favorabilidade: da premissa ao índice, com os mapas gerados."""
    from api.services.documentacao_favorabilidade import montar_contexto

    return render_page(
        request, "paginas/documentacao/favorabilidade.html",
        **montar_contexto(),
    )


@app.get("/documentacao_favorabilidade_v2/", include_in_schema=False)
@app.get("/public/documentacao_favorabilidade_v2/", name="documentacao_favorabilidade_v2", include_in_schema=False)
def pagina_documentacao_favorabilidade_v2(request: Request) -> Response:
    """Relatório existente no padrão público da documentação do sistema."""
    from api.services.documentacao_favorabilidade_v2 import montar_contexto

    response = render_page(request, "paginas/documentacao/favorabilidade-v2.html", **montar_contexto())
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/public/documentacao/limite-maritimo/", include_in_schema=False)
def pagina_documentacao_limite_maritimo(request: Request) -> Response:
    """Fontes, método e resultados do recorte marítimo operacional de São Paulo."""
    from api.services.documentacao_limite_maritimo import montar_contexto
    return render_page(request, "paginas/documentacao/limite-maritimo.html", **montar_contexto())


@app.get("/public/documentacao/priorizacao-atributos/", include_in_schema=False)
def pagina_documentacao_priorizacao(request: Request) -> Response:
    """Fundamentos da Fase 3, baseados no fluxo e no cálculo atuais."""
    from api.services.documentacao_priorizacao import montar_contexto

    return render_page(request, "paginas/documentacao/priorizacao-atributos.html", **montar_contexto())


@app.get("/restrict/encaminhamentos/", include_in_schema=False)
def pagina_encaminhamentos(request: Request) -> Response:
    user = request.state.access_user
    return render_page(request, "paginas/hierarquizacao/encaminhamentos.html",
                       pode_encaminhar=authz.permite(user, "mad.operar"))


@app.get("/public/transparencia/", include_in_schema=False)
def pagina_transparencia_publica(request: Request) -> Response:
    return render_page(request, "paginas/transparencia/index.html")


@app.get("/public/pesquisa-experiencia/", include_in_schema=False)
def pagina_pesquisa_experiencia(request: Request) -> Response:
    try:
        hierarquizacoes = pesquisa_experiencia_repository.listar_hierarquizacoes()
    except DatabaseUnavailableError:
        return render_page(request, "paginas/pesquisa-experiencia.html",
                           hierarquizacoes=[], hierarquizacoes_indisponiveis=True)
    return render_page(request, "paginas/pesquisa-experiencia.html", hierarquizacoes=hierarquizacoes)


@app.get("/public/pesquisa-experiencia-ahp", include_in_schema=False)
@app.get("/public/pesquisa-experiencia-ahp/", include_in_schema=False)
def pagina_pesquisa_experiencia_ahp(
    request: Request, julgamento: str | None = Query(None, pattern=r"^[A-Za-z0-9_-]{43}$"),
) -> Response:
    return render_page(request, "paginas/pesquisa-experiencia.html", pesquisa_ahp=True, julgamento=julgamento)


@app.get("/public/login/", include_in_schema=False)
def pagina_login_publico(request: Request) -> Response:
    return render_page(request, "paginas/admin/login.html")


@app.get("/restrict/", include_in_schema=False)
def pagina_inicial_restrita(
    request: Request,
    user: SessionUser | None = Depends(get_optional_session),
) -> Response:
    if user and authz.permite(user, 'operador.executar_acoes'):
        return render_page(request, "paginas/admin/operador.html")
    return render_page(request, "paginas/admin/index.html")


@app.get("/restrict/operador/", include_in_schema=False)
def pagina_inicial_operador(
    request: Request,
    user: SessionUser | None = Depends(get_optional_session),
) -> Response:
    if user is None:
        prefix = request.headers.get("x-forwarded-prefix", "").rstrip("/")
        destination = prefix + request.url.path
        return RedirectResponse(
            "/public/login/?" + urlencode({"next": destination}),
            status_code=303,
            headers={"Cache-Control": "no-store"},
        )
    return render_page(request, "paginas/admin/operador.html")


@app.get("/restrict/admin/", include_in_schema=False)
def pagina_area_administrador(request: Request) -> Response:
    return render_page(request, "paginas/admin/area-administrador.html")


@app.get("/restrict/hierarquizacao/", include_in_schema=False)
def pagina_indice_hierarquizacao_restrita(request: Request) -> Response:
    return RedirectResponse("/restrict/hierarquizacao/processos/", status_code=308)


@app.get("/restrict/hierarquizacao/processos/", include_in_schema=False)
def pagina_processos_hierarquizacao(request: Request) -> Response:
    return render_page(request, "paginas/hierarquizacao/home.html")


@app.get("/restrict/agrupamento-demandas/", include_in_schema=False)
def pagina_agrupamento_demandas(request: Request) -> Response:
    return render_page(request, "paginas/hierarquizacao/agrupamentos.html")


@app.get("/restrict/hierarquizacao/metodologia/", include_in_schema=False)
def pagina_metodologia_hierarquizacao(request: Request) -> Response:
    return RedirectResponse("/public/documentacao/", status_code=308)


@app.get("/restrict/hierarquizacao/fase-1/", include_in_schema=False)
def pagina_fase_1_hierarquizacao(request: Request) -> Response:
    return render_page(request, "paginas/hierarquizacao/fase1-elegibilidade-v2.html")


@app.get("/restrict/hierarquizacao/fase-2/", include_in_schema=False)
def pagina_fase_2_hierarquizacao(request: Request) -> Response:
    return render_page(request, "paginas/hierarquizacao/fase2-favorabilidade-v2.html")


# Cadastro e upload de camada homologada. Uma página só, parametrizada: o que
# muda entre elegibilidade e favorabilidade é o vocabulário e o tipo de camada,
# não o fluxo — duplicar o template faria as duas divergirem com o tempo.
TIPOS_CAMADA_FAVORABILIDADE = [
    {"valor": "grade", "rotulo": "Índice de favorabilidade — grade"},
    {"valor": "rede", "rotulo": "Índice de favorabilidade — rede"},
    {"valor": "criterio_grade", "rotulo": "Critério componente — grade"},
    {"valor": "criterio_rede", "rotulo": "Critério componente — rede"},
]

TIPOS_CAMADA_ELEGIBILIDADE = [
    {"valor": "restricao", "rotulo": "Restrição"},
    {"valor": "risco", "rotulo": "Risco"},
    {"valor": "area_estudo", "rotulo": "Área de estudo"},
]


@app.get("/restrict/hierarquizacao/cadastro-upload-favorabilidade/", include_in_schema=False)
@app.get("/restrict/hierarquizacao/cadastro-upload-elegibilidade/", include_in_schema=False)
def pagina_cadastro_upload_legada() -> Response:
    raise HTTPException(status_code=410, detail="Esta página de cadastro e upload foi desativada.")


@app.get("/restrict/hierarquizacao/fase-3/", include_in_schema=False)
def pagina_fase_3_hierarquizacao(request: Request) -> Response:
    return render_page(request, "paginas/hierarquizacao/fase3-ajuste-fino.html")


@app.get("/restrict/hierarquizacao/homologacao-ranking-publicacao/", include_in_schema=False)
def pagina_ranking_privado_hierarquizacao(request: Request) -> Response:
    return render_page(request, "paginas/hierarquizacao/ranking-privado.html")


AHP_CLEAN_PAGES = {"configuracao": "step1-configuracao.html", "criterios": "step2-criterios.html", "metodo": "step4-metodo.html", "comparacao": "step5-comparacao.html", "respostas-colaborativas": "respostas-colaborativas.html", "resultados": "step6-resultados.html"}
AHP_CLEAN_PAGES.update(
    {
        "analise": "index.html",
        "nomes": "step3-nomes.html",
        "alternativas": "step7-alternativas.html",
    }
)
app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=5)


DESCONTINUADO_AHP = (
    "O módulo AHP foi descontinuado. A análise multicritério colaborativa está "
    "em /restrict/analise-multicriterio/."
)

@app.get("/restrict/ahp/", include_in_schema=False)
@app.get("/restrict/ahp/{pagina}/", include_in_schema=False)
def pagina_ahp_descontinuada(request: Request, pagina: str = "") -> Response:
    """As páginas do AHP foram desabilitadas; os templates ficam em legado/.

    Responde 410 (e não 404) para distinguir "existiu e foi retirado" de
    "nunca existiu", e para que links antigos deem uma mensagem útil.
    """
    from fastapi import HTTPException

    if pagina and pagina not in AHP_CLEAN_PAGES:
        raise HTTPException(status_code=404, detail="Página AHP não encontrada")
    raise HTTPException(status_code=410, detail=DESCONTINUADO_AHP)


@app.get("/public/ahp/colaborativa/", include_in_schema=False)
@app.get("/ahp/colaborativa.html", include_in_schema=False)
@app.get("/public/ahp/colaborativa.html", include_in_schema=False)
def pagina_ahp_colaborativa_publica() -> Response:
    raise HTTPException(status_code=410, detail="Este formulário AHP foi descontinuado. Use o formulário colaborativo de especialistas da Análise Multicritério.")


@app.get("/restrict/analise-multicriterio/", include_in_schema=False)
def pagina_julgamentos_multicriterio(request: Request) -> Response:
    modo = request.query_params.get("modo", "julgamentos")
    if modo == "formulario":
        return render_page(request, "paginas/analise_multicriterio/central-respostas.html", modo_pagina=modo)
    central = "central-julgamentos" if modo == "espaco" else "central-respostas"
    prefix = request.headers.get("x-forwarded-prefix", "").rstrip("/")
    query = urlencode([
        (key, value) for key, value in request.query_params.multi_items() if key != "modo"
    ])
    destination = f"{prefix}/restrict/analise-multicriterio/{central}"
    return RedirectResponse(f"{destination}?{query}" if query else destination, status_code=308)


@app.get("/restrict/analise-multicriterio/central-julgamentos", include_in_schema=False)
def pagina_central_julgamentos(request: Request) -> Response:
    return render_page(request, "paginas/analise_multicriterio/central-respostas.html", modo_pagina="espaco")


@app.get("/restrict/analise-multicriterio/central-lembretes", include_in_schema=False)
def pagina_central_lembretes(request: Request) -> Response:
    return render_page(request, "paginas/analise_multicriterio/central-lembretes.html")


@app.get("/restrict/analise-multicriterio/central-respostas", include_in_schema=False)
def pagina_central_respostas(request: Request) -> Response:
    return render_page(request, "paginas/analise_multicriterio/central-respostas.html", modo_pagina="julgamentos")


@app.get("/restrict/analise-multicriterio/central-respostas-v2", include_in_schema=False)
def pagina_central_respostas_v2(request: Request) -> Response:
    return render_page(request, "paginas/analise_multicriterio/central-respostas.html", modo_pagina="julgamentos", layout_v2=True)


@app.get("/restrict/analise-multicriterio/mesa-consolidacao", include_in_schema=False)
def pagina_mesa_consolidacao(request: Request) -> Response:
    return render_page(request, "paginas/analise_multicriterio/mesa-consolidacao.html")


@app.get(
    "/restrict/analise-multicriterio/julgamentos/{julgamento_id}/",
    include_in_schema=False,
)
def pagina_julgamento_multicriterio(
    request: Request, julgamento_id: str
) -> Response:
    return render_page(
        request,
        "paginas/analise_multicriterio/espaco-trabalho-julgamento.html",
        julgamento_id=julgamento_id,
    )


@app.get("/public/analise-multicriterio/formulario-comparacao-pareada/", include_in_schema=False)
def pagina_demonstracao_comparacao_pareada(request: Request) -> Response:
    return render_page(request, "paginas/analise_multicriterio/formulario.html", modo_modelo=True)


@app.get("/public/analise-multicriterio/copiar-chave/", include_in_schema=False)
def pagina_copiar_chave_convite(request: Request) -> Response:
    return render_page(request, "paginas/analise_multicriterio/copiar-chave.html")


@app.get("/public/analise-multicriterio/{token}/", include_in_schema=False)
def redirecionar_formulario_multicriterio(request: Request, token: str) -> Response:
    destination = f"/public/analise-multicriterio/formulario-comparacao-pareada/{quote(token, safe='')}/"
    query = request.url.query
    return RedirectResponse(f"{destination}?{query}" if query else destination, status_code=308)


@app.get("/public/analise-multicriterio/formulario-comparacao-pareada/{token}/", include_in_schema=False)
def pagina_formulario_multicriterio(request: Request, token: str) -> Response:
    codigo = request.query_params.get("c")
    if codigo:
        convites_service.registrar_clique_link(token, codigo)
    return render_page(request, "paginas/analise_multicriterio/formulario.html", token=token)


@app.get("/public/analise-multicriterio/participar/{token}/", include_in_schema=False)
def pagina_inscricao_julgamento(request: Request, token: str) -> Response:
    chave = request.cookies.get(julgamento_service.nome_cookie_inscricao(token))
    try:
        ambiente, inscricao = julgamento_service.contexto_inscricao(token, chave)
    except DemandaValidationError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    erro = None
    try:
        julgamento_service._validar_ambiente_ativo(ambiente)
    except DemandaValidationError as exc:
        erro = str(exc)
    caminho = f"/public/analise-multicriterio/participar/{quote(token, safe='')}/"
    formulario_url = caminho + "formulario/"
    if not erro and inscricao is not None:
        return RedirectResponse(formulario_url, status_code=303, headers={"Cache-Control": "no-store"})
    pagina = render_page(
        request, "paginas/analise_multicriterio/inscricao.html",
        token=token, julgamento=ambiente["nome"], prazo=ambiente["valido_ate"].isoformat(),
        erro=erro, formulario_url=formulario_url,
    )
    if not erro and not chave:
        definir_cookie_inscricao(request, pagina, token, julgamento_service.gerar_token_acesso())
    return pagina


@app.get("/public/analise-multicriterio/participar/{token}/formulario/", include_in_schema=False)
def pagina_formulario_inscrito(request: Request, token: str) -> Response:
    try:
        ambiente, inscricao = julgamento_service.contexto_inscricao(
            token, request.cookies.get(julgamento_service.nome_cookie_inscricao(token)),
        )
        fila = julgamento_service.estado_fila_publica(ambiente, inscricao)
    except DemandaValidationError:
        inscricao = None
    if not inscricao:
        return RedirectResponse(
            f"/public/analise-multicriterio/participar/{quote(token, safe='')}/", status_code=303,
            headers={"Cache-Control": "no-store"},
        )
    if fila["situacao"] != "admitida":
        return render_page(
            request, "paginas/analise_multicriterio/fila.html",
            julgamento=ambiente["nome"], token=token, fila=fila, inscricao=inscricao,
        )
    return render_page(
        request, "paginas/analise_multicriterio/formulario.html",
        token=token, modo_inscricao=True, inscricao=inscricao,
    )


@app.get("/restrict/{pagina}/", include_in_schema=False)
def pagina_restrita(request: Request, pagina: str) -> Response:
    # Esta rota genérica é declarada antes do catálogo geoespacial; trate o
    # índice explicitamente para preservar /restrict/geoespacial/ como canônica.
    if pagina == "geoespacial":
        return render_page(request, "paginas/geoespacial/index.html")
    arquivo = RESTRICTED_PAGES.get(pagina)
    if not arquivo:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Página restrita não encontrada")
    return render_page(request, f"paginas/admin/{arquivo}")


LEGACY_PAGE_REDIRECTS = {
    "/restrict/hierarquizacao/ranking/": "/restrict/hierarquizacao/homologacao-ranking-publicacao/",
    "/": "/public/",
    "/index.html": "/public/",
    "/public/index.html": "/public/",
    "/cadastro/": "/public/cadastro/",
    "/public/cadastro/index.html": "/public/cadastro/",
    "/cadastro/nova-demanda.html": "/public/cadastro/nova-demanda/",
    "/cadastro/catalogo-diretorias.html": "/public/cadastro/catalogo-diretorias/",
    "/cadastro/catalogo-planos.html": "/public/cadastro/catalogo-planos/",
    "/cadastro/catalogo-frentes-pli.html": "/public/cadastro/catalogo-frentes-pli/",
    "/cadastro/catalogo-eixos-pef.html": "/public/cadastro/catalogo-eixos-pef/",
    "/painel/": "/public/painel/",
    "/public/painel/index.html": "/public/painel/",
    "/documentacao/": "/public/documentacao/",
    "/public/documentacao/index.html": "/public/documentacao/",
    "/public/transparencia/index.html": "/public/transparencia/",
    "/admin/login.html": "/public/login/",
    "/admin/": "/restrict/",
    "/admin/index.html": "/restrict/",
    "/admin/painel.html": "/restrict/painel/",
    "/admin/demandas.html": "/restrict/demandas/",
    "/admin/demanda.html": "/restrict/demanda/",
    "/admin/revisao-status.html": "/restrict/revisao-status/",
    "/restrict/index.html": "/restrict/",
    "/restrict/painel.html": "/restrict/painel/",
    "/restrict/demandas.html": "/restrict/demandas/",
    "/restrict/demanda.html": "/restrict/demanda/",
    "/restrict/revisao-status.html": "/restrict/revisao-status/",
    "/restrict/ahp/index.html": "/restrict/ahp/analise/",
    "/restrict/ahp/step1-configuracao.html": "/restrict/ahp/configuracao/",
    "/restrict/ahp/step2-criterios.html": "/restrict/ahp/criterios/",
    "/restrict/ahp/step3-nomes.html": "/restrict/ahp/nomes/",
    "/restrict/ahp/step4-metodo.html": "/restrict/ahp/metodo/",
    "/restrict/ahp/step5-comparacao.html": "/restrict/ahp/comparacao/",
    "/restrict/ahp/step6-resultados.html": "/restrict/ahp/resultados/",
    "/restrict/ahp/step7-alternativas.html": "/restrict/ahp/alternativas/",
    # A integração por navegação no portal SEI virou repositório de PDFs.
    "/restrict/sei-integracao/": "/restrict/sei-documentos/",
    "/restrict/hierarquizacao/index.html": "/restrict/hierarquizacao/",
    "/restrict/hierarquizacao/home.html": "/restrict/hierarquizacao/processos/",
    "/restrict/hierarquizacao/apresentacao-processo-hierarquizacao.html": "/restrict/hierarquizacao/metodologia/",
    "/restrict/hierarquizacao/fase1-elegibilidade.html": "/restrict/hierarquizacao/fase-1/",
    "/restrict/hierarquizacao/fase2-favorabilidade.html": "/restrict/hierarquizacao/fase-2/",
    "/restrict/hierarquizacao/fase3-ajuste-fino.html": "/restrict/hierarquizacao/fase-3/",
    "/geoespacial": "/restrict/geoespacial/",
    "/geoespacial/": "/restrict/geoespacial/",
    "/geoespacial/index.html": "/restrict/geoespacial/",
    "/geoespacial/gerador-risco-restricao": "/restrict/geoespacial/gerador-risco-restricao/",
    "/geoespacial/gerador-risco-restricao.html": "/restrict/geoespacial/gerador-risco-restricao/",
    "/geoespacial/configuracao-risco-restricao": "/public/documentacao/risco-restricao/",
    "/geoespacial/configuracao-risco-restricao.html": "/public/documentacao/risco-restricao/",
    "/geoespacial/gerador-favorabilidade": "/restrict/geoespacial/gerador-favorabilidade/",
    "/geoespacial/gerador-favorabilidade.html": "/restrict/geoespacial/gerador-favorabilidade/",
    "/restrict/geoespacial/visualizador-insumos-geoespaciais/": "/restrict/geoespacial/visualizador-bases-geoespaciais/",
    "/restrict/geoespacial/visualizador-insumos-geoespaciais": "/restrict/geoespacial/visualizador-bases-geoespaciais/",
    "/geoespacial/visualizador-inputs": "/restrict/geoespacial/visualizador-bases-geoespaciais/",
    "/geoespacial/visualizador-inputs.html": "/restrict/geoespacial/visualizador-bases-geoespaciais/",
    "/restrict/geoespacial/visualizador-inputs/": "/restrict/geoespacial/visualizador-bases-geoespaciais/",
    "/geoespacial/_geoprocessamento.html": "/restrict/geoespacial/bancada/",
    "/geoespacial/bancada": "/restrict/geoespacial/bancada/",
    "/geoespacial/produtos": "/restrict/geoespacial/produtos/",
    "/geoespacial/produtos.html": "/restrict/geoespacial/produtos/",
    "/geoespacial/configurador-ajuste": "/restrict/geoespacial/configurador-ajuste/",
    "/geoespacial/verificacao-fase3.html": "/restrict/geoespacial/configurador-ajuste/",
    "/restrict/geoespacial/index.html": "/restrict/geoespacial/",
    "/restrict/geoespacial/gerador-risco-restricao.html": "/restrict/geoespacial/gerador-risco-restricao/",
    "/restrict/geoespacial/configuracao-risco-restricao.html": "/public/documentacao/risco-restricao/",
    "/restrict/geoespacial/gerador-favorabilidade.html": "/restrict/geoespacial/gerador-favorabilidade/",
    "/restrict/geoespacial/visualizador-inputs.html": "/restrict/geoespacial/visualizador-bases-geoespaciais/",
    "/restrict/geoespacial/_geoprocessamento.html": "/restrict/geoespacial/bancada/",
    "/restrict/geoespacial/produtos.html": "/restrict/geoespacial/produtos/",
    "/restrict/geoespacial/verificacao-fase3.html": "/restrict/geoespacial/configurador-ajuste/",
}


@app.middleware("http")
async def redirect_legacy_page_routes(request: Request, call_next):
    destination = LEGACY_PAGE_REDIRECTS.get(request.url.path)
    if destination:
        prefix = request.headers.get("x-forwarded-prefix", "").rstrip("/")
        query = request.url.query
        url = f"{prefix}{destination}"
        if query:
            url = f"{url}?{query}"
        return RedirectResponse(url=url, status_code=308)
    return await call_next(request)


GEOSPATIAL_PAGES = {
    "gerador-superficies-favorabilidade": "gerador-superficies-favorabilidade.html",
    "gerador-camadas-territoriais": "gerador-camadas-territoriais.html",
    "extracao-atributos": "extracao-atributos.html",
    "extracoes-atributos": "extracoes-atributos.html",
    "visualizador-camadas": "visualizador-camadas.html",
    "explorador-camadas": "explorador-camadas.html",
    "visualizador-bases-geoespaciais": "visualizador-inputs.html",
    "bancada": "_geoprocessamento.html",
}
GEOSPATIAL_RETIRED_PAGES = frozenset({
    "gerador-risco-restricao",
    "gerador-favorabilidade",
    "configurador-ajuste",
})

HIERARQUIZACAO_DOCUMENTS = {
    "MODELO_HIERARQUIZACAO_ESPACIAL.md",
    "MODULO_FASE1_GERADOR_RESTRICAO_RISCO.md",
    "MODULO_FASE2_GERADOR_FAVORABILIDADE_TERRITORIAL.md",
}


@app.get("/restrict/geoespacial/", include_in_schema=False)
def pagina_indice_geoespacial(request: Request) -> Response:
    return render_page(request, "paginas/geoespacial/index.html")


@app.get("/restrict/geoespacial/documentacao-camadas-territoriais/", include_in_schema=False)
def pagina_documentacao_camadas_territoriais(
    request: Request,
    _user: SessionUser = Depends(require_geospatial_access),
) -> Response:
    with project_path("config/documentacao-camadas-territoriais.json").open(encoding="utf-8-sig") as source:
        matriz = json.load(source)
    with project_path("config/catalogo-setorial-on-demand.json").open(encoding="utf-8") as source:
        catalogo = json.load(source)
    catalogo["situacao"] = (
        "O catálogo contém metadados dos 3.519 atributos originais e 10 combinações. "
        "Os valores originais são consultados na fonte oficial e persistidos quando solicitados."
    )
    catalogo["completude"] = {"metadados_completos": len(catalogo["atributos_setoriais"]) == 3529}
    return render_page(
        request, "paginas/geoespacial/documentacao-camadas-territoriais.html",
        matriz=matriz, catalogo=catalogo,
    )


@app.get("/restrict/geoespacial/documentacao-camadas-territoriais/baixa-renda-2022.csv", include_in_schema=False)
def documentacao_baixa_renda_csv(
    _user: SessionUser = Depends(require_geospatial_access),
) -> FileResponse:
    return FileResponse(
        project_path("config/documentacao-camadas-territoriais/baixa-renda-2022-percentuais-calculados.csv"),
        media_type="text/csv",
        filename="baixa-renda-2022-percentuais-calculados.csv",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/restrict/geoespacial/{pagina}/", include_in_schema=False)
def pagina_geoespacial(request: Request, pagina: str) -> Response:
    if pagina in GEOSPATIAL_RETIRED_PAGES:
        raise HTTPException(status_code=410, detail="Esta página geoespacial foi arquivada.")
    if pagina == "produtos":
        return RedirectResponse("/restrict/geoespacial/visualizador-camadas/", status_code=308)
    arquivo = GEOSPATIAL_PAGES.get(pagina)
    if not arquivo:
        raise HTTPException(status_code=404, detail="Página geoespacial não encontrada")
    if arquivo == "_geoprocessamento.html":
        return render_page(request, "componentes/_geoprocessamento.html")
    return render_page(request, f"paginas/geoespacial/{arquivo}")


@app.get("/documentos/hierarquizacao/{documento}", include_in_schema=False)
@app.get("/public/documentacao/hierarquizacao/{documento}", include_in_schema=False)
def documento_hierarquizacao(documento: str) -> Response:
    """Expõe apenas as especificações metodológicas explicitamente autorizadas."""
    if documento == "ESPINHA_DORSAL_SISTEMA_HIERARQUIZACAO.md":
        return RedirectResponse("/public/documentacao/processo-hierarquizacao/", status_code=308)
    if documento not in HIERARQUIZACAO_DOCUMENTS:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Documento não encontrado")
    return FileResponse(
        project_path(f"documentacao/hierarquizacao/{documento}"),
        media_type="text/markdown; charset=utf-8",
    )


class RevalidateStaticFiles(StaticFiles):
    """StaticFiles que força revalidação (no-cache) — evita servir JS/CSS defasado."""

    async def get_response(self, path: str, scope):  # type: ignore[override]
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


def _mount_static(path: str, directory_name: str, name: str) -> None:
    target_dir = project_path(directory_name)
    target_dir.mkdir(parents=True, exist_ok=True)
    app.mount(path, RevalidateStaticFiles(directory=str(target_dir)), name=name)


class StorageStaticFiles(RevalidateStaticFiles):
    """Resolve dados apenas quando a rota é usada, nunca ao importar o servidor."""

    async def check_config(self) -> None:
        if not os.environ.get("SICARD_STORAGE_WRITE_DIR"):
            return
        try:
            target = project_path("data")
        except RuntimeError as exc:
            raise HTTPException(
                status_code=503,
                detail="Arquivos de dados devem ser acessados pela API do storage ou pela aplicação na VM.",
            ) from exc
        self.directory = str(target)
        self.all_directories = [str(target)]
        await super().check_config()

    async def get_response(self, path: str, scope):
        if os.environ.get("SICARD_STORAGE_WRITE_DIR"):
            return await super().get_response(path, scope)
        from starlette.concurrency import run_in_threadpool
        from api.services.documentacao_favorabilidade import MAPAS_BRUTOS, MAPAS_NORMALIZADOS
        try:
            logical = relative_path(f"data/{path}").as_posix()
        except ValueError as exc:
            raise HTTPException(status_code=404, detail="Arquivo não encontrado.") from exc
        if not any(logical.startswith(f"{folder}/") for folder in (MAPAS_BRUTOS, MAPAS_NORMALIZADOS)):
            raise HTTPException(status_code=503, detail="Este arquivo requer acesso nativo ao storage na VM.")
        if not (logical.endswith(".png") or logical.endswith("/manifesto.json")):
            raise HTTPException(status_code=404, detail="Arquivo não publicado.")
        try:
            content = await run_in_threadpool(storage_remoto.baixar, f"aplicacao/{logical}")
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Arquivo não encontrado no storage.") from exc
        except storage_remoto.StorageIndisponivel as exc:
            raise HTTPException(status_code=503, detail="Storage indisponível para leitura da documentação.") from exc
        return Response(content, media_type="image/png" if logical.endswith(".png") else "application/json",
                        headers={"Cache-Control": "no-cache"})


_mount_static("/assets", "assets", "assets")
# `config/` guarda definições versionadas do sistema; `data/` guarda o que o
# sistema recebe e produz. A separação é a razão de existirem dois mounts.
_mount_static("/config", "config", "config")
app.mount("/data", StorageStaticFiles(check_dir=False), name="data")
_mount_static("/public/assets", "assets", "public-assets")
_mount_static("/public/cadastro", "cadastro", "public-cadastro-assets")
_mount_static("/public/painel", "painel", "public-painel-assets")
_mount_static("/public/documentacao", "documentacao", "public-documentacao-assets")
_mount_static("/public/transparencia", "transparencia", "public-transparencia-assets")
_mount_static("/restrict/assets", "assets", "restricted-assets-shared")
_mount_static("/restrict/hierarquizacao", "hierarquizacao", "restricted-hierarquizacao-assets")
_mount_static("/restrict/ahp", "ahp", "restricted-ahp-assets")
_mount_static("/restrict/geoespacial", "geoespacial", "restricted-geospatial-assets")
_mount_static("/restrict", "admin", "restricted-assets")


if __name__ == "__main__":
    import uvicorn

    from api.config import get_settings

    port = get_settings().port
    uvicorn.run("api.server:app", host="127.0.0.1", port=port, reload=False)
