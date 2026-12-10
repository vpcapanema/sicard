"""Plano geral (multisetorial) e plano setorial: validação do cadastro, sem banco."""
import pytest
from pydantic import ValidationError

from api.exceptions import DemandaValidationError
from api.routers import planos
from api.schemas.plano import PlanoCreateSchema, ResponsavelPlanoSchema
from api.services import plano_service

GERAL_ID = "11111111-1111-1111-1111-111111111111"
INST_A = "22222222-2222-2222-2222-222222222222"
INST_B = "33333333-3333-3333-3333-333333333333"
PESSOA = "44444444-4444-4444-4444-444444444444"


def payload(**kwargs):
    base = {
        "diretoria_id": "DIR-PLAN", "nome": "Plano X", "descricao": "Descrição",
        "instituicao_id": INST_A, "pessoa_id": PESSOA,
        "representante": {"pessoa_id": PESSOA, "nome": "Fulano"},
    }
    return PlanoCreateSchema(**{**base, **kwargs})


@pytest.fixture
def repo(monkeypatch):
    """Planos gerais conhecidos; qualquer outro código é inexistente, inativo ou setorial."""
    consultados = []

    def plano_geral_id(codigo):
        consultados.append(codigo)
        return GERAL_ID if codigo == "PLANO-PLI" else None

    monkeypatch.setattr(plano_service.plano_repository, "plano_geral_id", plano_geral_id)
    return consultados


def test_plano_multisetorial_nao_tem_plano_geral(repo):
    assert plano_service._resolve_plano_geral(payload()) is None
    assert repo == []


def test_plano_multisetorial_com_plano_geral_e_recusado(repo):
    with pytest.raises(DemandaValidationError) as erro:
        plano_service._resolve_plano_geral(payload(plano_geral_codigo="PLANO-PLI"))
    assert erro.value.field == "plano_geral_codigo"
    assert repo == []


@pytest.mark.parametrize("codigo", [None, "", "   "], ids=["none", "vazio", "espacos"])
def test_plano_setorial_exige_plano_geral(repo, codigo):
    with pytest.raises(DemandaValidationError, match="Selecione o plano geral") as erro:
        plano_service._resolve_plano_geral(payload(abrangencia="setorial", plano_geral_codigo=codigo))
    assert erro.value.field == "plano_geral_codigo"
    assert repo == []


def test_plano_setorial_nao_aceita_outros_planos(repo):
    with pytest.raises(DemandaValidationError, match="Outros planos"):
        plano_service._resolve_plano_geral(payload(abrangencia="setorial", plano_geral_codigo="PLANO-OUTROS"))
    assert repo == []


@pytest.mark.parametrize("codigo", ["PLANO-PEF", "PLANO-INEXISTENTE"], ids=["setorial", "inexistente"])
def test_plano_setorial_recusa_pai_que_nao_e_plano_geral_ativo(repo, codigo):
    with pytest.raises(DemandaValidationError, match="Plano geral não encontrado") as erro:
        plano_service._resolve_plano_geral(payload(abrangencia="setorial", plano_geral_codigo=codigo))
    assert erro.value.field == "plano_geral_codigo"
    assert repo == [codigo]


def test_plano_setorial_resolve_plano_geral_sem_espacos(repo):
    p = payload(abrangencia="setorial", plano_geral_codigo=" PLANO-PLI ")
    assert plano_service._resolve_plano_geral(p) == GERAL_ID
    assert repo == ["PLANO-PLI"]


def test_abrangencia_desconhecida_e_recusada_pelo_schema():
    with pytest.raises(ValidationError):
        payload(abrangencia="regional")


def test_responsaveis_sem_duplicatas_e_com_rotulos_limpos():
    itens = [
        ResponsavelPlanoSchema(instituicao_id=INST_A, instituicao_label=" Instituição A ", instituicao_cnpj=" 00.000.000/0001-00 "),
        ResponsavelPlanoSchema(instituicao_id=INST_B),
        ResponsavelPlanoSchema(instituicao_id=INST_A.upper(), instituicao_label="Repetida"),
    ]
    assert plano_service._responsaveis(itens) == [
        {"instituicao_id": INST_A, "instituicao_label": "Instituição A", "instituicao_cnpj": "00.000.000/0001-00"},
        {"instituicao_id": INST_B, "instituicao_label": "", "instituicao_cnpj": ""},
    ]


@pytest.mark.parametrize("itens", [None, []], ids=["none", "vazio"])
def test_responsaveis_vazios(itens):
    assert plano_service._responsaveis(itens) == []


def test_responsavel_com_id_invalido_e_recusado():
    with pytest.raises(DemandaValidationError) as erro:
        plano_service._responsaveis([ResponsavelPlanoSchema(instituicao_id="nao-e-uuid")])
    assert erro.value.field == "responsaveis"


def test_texto_responsavel_usa_nomes_das_instituicoes():
    responsaveis = [{"instituicao_label": "A"}, {"instituicao_label": ""}, {"instituicao_label": "B"}]
    assert plano_service._texto_responsavel("texto livre", responsaveis) == "A; B"
    assert plano_service._texto_responsavel("texto livre", []) == "texto livre"


@pytest.fixture
def criacao(monkeypatch, repo):
    """criar_plano sem banco: o insert só captura a linha."""
    inseridos = []

    def insert(row, unidades=None, geometria_geojson=None, arquivo_geometria=None, responsaveis=None):
        inseridos.append({"row": row, "responsaveis": responsaveis})
        return {**row, "status": row["status"], "criado_em": "2026-12-10T00:00:00",
                "plano_geral_codigo": "PLANO-PLI" if row["plano_geral_id"] else None,
                "responsaveis": responsaveis}

    monkeypatch.setattr(plano_service, "resolver_autor", lambda usuario_id, origem="": usuario_id)
    monkeypatch.setattr(plano_service, "gerar_codigo_unico", lambda gerar, existe: "I-PLA-TESTE")
    monkeypatch.setattr(plano_service, "normalizar_plano", lambda row, **_: row)
    monkeypatch.setattr(plano_service, "resolver_nomes_registros", lambda rows: rows)
    monkeypatch.setattr(plano_service.plano_repository, "insert", insert)
    return inseridos


@pytest.mark.parametrize("kwargs,campo", [
    ({"abrangencia": "setorial"}, "plano_geral_codigo"),
    ({"abrangencia": "setorial", "plano_geral_codigo": "PLANO-OUTROS"}, "plano_geral_codigo"),
    ({"abrangencia": "setorial", "plano_geral_codigo": "PLANO-PEF"}, "plano_geral_codigo"),
    ({"plano_geral_codigo": "PLANO-PLI"}, "plano_geral_codigo"),
    ({"responsaveis": [{"instituicao_id": "invalido"}]}, "responsaveis"),
    ({"instituicao_id": "invalido"}, "instituicao_id"),
    ({"representante": {"pessoa_id": PESSOA, "nome": "  "}}, "representante.nome"),
], ids=["setorial-sem-geral", "setorial-outros", "setorial-pai-setorial", "geral-com-pai",
        "responsavel-invalido", "instituicao-invalida", "representante-sem-nome"])
def test_criar_plano_recusa_sem_gravar(criacao, kwargs, campo):
    with pytest.raises(DemandaValidationError) as erro:
        plano_service.criar_plano(payload(**kwargs), usuario_id="u-1")
    assert erro.value.field == campo
    assert criacao == []


def test_criar_plano_setorial_grava_plano_geral_e_responsaveis(criacao):
    resposta = plano_service.criar_plano(
        payload(abrangencia="setorial", plano_geral_codigo="PLANO-PLI", responsavel="ignorado",
                responsaveis=[{"instituicao_id": INST_B, "instituicao_label": "Executora B"},
                              {"instituicao_id": INST_B, "instituicao_label": "Executora B"}]),
        usuario_id="u-1",
    )
    (gravado,) = criacao
    assert gravado["row"]["abrangencia"] == "setorial"
    assert gravado["row"]["plano_geral_id"] == GERAL_ID
    assert gravado["row"]["responsavel"] == "Executora B"
    assert [r["instituicao_id"] for r in gravado["responsaveis"]] == [INST_B]
    assert resposta.abrangencia == "setorial"
    assert resposta.plano_geral_codigo == "PLANO-PLI"
    assert [r.instituicao_id for r in resposta.responsaveis] == [INST_B]


def test_criar_plano_multisetorial_sem_responsaveis(criacao):
    resposta = plano_service.criar_plano(payload(responsavel="Texto"), usuario_id="u-1")
    (gravado,) = criacao
    assert gravado["row"]["abrangencia"] == "multisetorial"
    assert gravado["row"]["plano_geral_id"] is None
    assert gravado["row"]["responsavel"] == "Texto"
    assert gravado["responsaveis"] == []
    assert resposta.abrangencia == "multisetorial"


def test_vinculaveis_informa_a_hierarquia_do_plano(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    linhas = [
        {"codigo": "PLANO-PLI", "nome": "PLI", "status": "analise_aprovada", "ativo": True,
         "abrangencia": "multisetorial", "unidades_espaciais": ["u1"]},
        {"codigo": "PLANO-PEF", "nome": "PEF", "status": "analise_aprovada", "ativo": True,
         "abrangencia": "setorial", "plano_geral_codigo": "PLANO-PLI", "plano_geral_nome": "PLI"},
        {"codigo": "PLANO-INATIVO", "nome": "Inativo", "status": "analise_aprovada", "ativo": False},
    ]
    monkeypatch.setattr(planos.plano_repository, "list_all", lambda: linhas)
    app = FastAPI()
    app.include_router(planos.router, prefix="/api")
    dados = TestClient(app).get("/api/planos/vinculaveis").json()
    assert dados == [
        {"codigo": "PLANO-PLI", "nome": "PLI", "abrangencia": "multisetorial", "unidades_espaciais": ["u1"]},
        {"codigo": "PLANO-PEF", "nome": "PEF", "abrangencia": "setorial",
         "plano_geral_codigo": "PLANO-PLI", "plano_geral_nome": "PLI"},
    ]
