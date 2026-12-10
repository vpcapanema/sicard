"""Reorganização da hierarquia (só Gestor, com senha) e exclusão (só Administrador)."""
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from api.exceptions import AuthError
from api.server import app
from api.services.session_service import SessionUser, cookie_name, create_token

CORPO = {"tipo": "projeto", "senha": "x", "itens": [{"codigo": "PRJ-1", "plano_codigo": "PLANO-PLI"}]}


def client(perfil):
    c = TestClient(app, raise_server_exceptions=False)
    user = SessionUser(str(uuid4()), "", "teste_" + perfil.lower(), "Teste", perfil)
    c.cookies.set(cookie_name(), create_token(user))
    return c


@pytest.fixture
def servico(monkeypatch):
    from api.services import auth_service, hierarquia_reorganizacao
    chamadas = []

    async def senha_ok(user, senha):
        if senha != "certa":
            raise AuthError("Credenciais inválidas.")

    def reorganizar(tipo, itens, *, usuario_id, usuario_nome):
        chamadas.append((tipo, itens))
        return len(itens)

    monkeypatch.setattr(auth_service, "confirmar_senha", senha_ok)
    monkeypatch.setattr(hierarquia_reorganizacao, "reorganizar", reorganizar)
    return chamadas


@pytest.mark.parametrize("perfil", ["ADMIN", "ANALISTA", "OPERADOR", "VISUALIZADOR"])
def test_so_gestor_reorganiza_hierarquia(perfil, servico):
    r = client(perfil).post("/api/demandas/hierarquia", json=CORPO)
    assert r.status_code == 403
    assert servico == []


def test_gestor_com_senha_errada_nao_altera(servico):
    r = client("GESTOR").post("/api/demandas/hierarquia", json=CORPO)
    assert r.status_code == 401
    assert servico == []


def test_gestor_com_senha_reorganiza_o_lote(servico):
    corpo = {**CORPO, "senha": "certa", "itens": [{"codigo": "PRJ-1", "programa_codigo": "PRG-1"},
                                                   {"codigo": "PRJ-2", "plano_codigo": "PLANO-PEF"}]}
    r = client("GESTOR").post("/api/demandas/hierarquia", json=corpo)
    assert r.status_code == 200
    assert r.json() == {"alterados": 2}
    assert [i["codigo"] for i in servico[0][1]] == ["PRJ-1", "PRJ-2"]


def test_tipo_invalido_nao_e_reorganizado(servico):
    r = client("GESTOR").post("/api/demandas/hierarquia", json={**CORPO, "tipo": "objeto", "senha": "certa"})
    assert r.status_code == 422


def test_gestor_troca_o_plano_geral_de_um_plano(servico):
    corpo = {"tipo": "plano", "senha": "certa", "itens": [{"codigo": "PLA-1", "plano_geral_codigo": "PLANO-PLI"}]}
    r = client("GESTOR").post("/api/demandas/hierarquia", json=corpo)
    assert r.status_code == 200
    assert servico == [("plano", [{"codigo": "PLA-1", "plano_geral_codigo": "PLANO-PLI"}])]


@pytest.fixture
def projeto_atual(monkeypatch):
    from api.repositories import demanda_repository
    from api.services import demanda_service
    monkeypatch.setattr(demanda_repository, "get_by_codigo",
                        lambda codigo: {"plano_id": "PLANO-PLI", "programa_codigo": "PROG-OUTROS-PLANO-PLI"})
    salvos = []
    monkeypatch.setattr(demanda_service, "atualizar_demanda",
                        lambda codigo, payload, **kw: salvos.append(payload.model_dump(exclude_unset=True)) or {})
    return salvos


def test_patch_nao_troca_plano_do_projeto(projeto_atual):
    r = client("ANALISTA").patch("/api/demandas/PRJ-1", json={"plano_id": "PLANO-PEF"})
    assert r.status_code == 403
    assert "Gestor" in r.json()["detail"]
    assert projeto_atual == []


def test_patch_que_reenvia_o_plano_atual_continua_aceito(projeto_atual):
    client("ANALISTA").patch("/api/demandas/PRJ-1", json={"plano_id": "PLANO-PLI", "nome": "Novo"})
    assert projeto_atual == [{"plano_id": "PLANO-PLI", "nome": "Novo"}]


@pytest.mark.parametrize("perfil,status", [("ADMIN", 204), ("ANALISTA", 403), ("GESTOR", 403)])
def test_so_administrador_exclui_demanda(perfil, status, monkeypatch):
    from api.services import demanda_service
    excluidos = []
    monkeypatch.setattr(demanda_service, "excluir_demanda", excluidos.append)
    r = client(perfil).delete("/api/demandas/PRJ-1")
    assert r.status_code == status
    assert excluidos == (["PRJ-1"] if status == 204 else [])



class _ConexaoPlano:
    """Responde às consultas de _mover_plano e guarda o UPDATE."""

    def __init__(self, atual, planos):
        self.atual, self.planos, self.updates = atual, planos, []

    def execute(self, query, params=()):
        if "LEFT JOIN demandas.plano g" in query:
            resultado = self.atual
        elif "FROM demandas.plano WHERE codigo" in query:
            resultado = self.planos.get(params[0])
        else:
            self.updates.append(params)
            resultado = None
        return type("R", (), {"fetchone": lambda _s: resultado})()


PLANOS = {"PLANO-PLI": {"id": "uuid-pli", "codigo": "PLANO-PLI", "abrangencia": "multisetorial"},
          "PLA-SET": {"id": "uuid-set", "codigo": "PLA-SET", "abrangencia": "setorial"}}


def test_plano_com_plano_geral_vira_setorial():
    from api.services.hierarquia_reorganizacao import _mover_plano
    conn = _ConexaoPlano({"id": "x", "abrangencia": "multisetorial", "plano_geral_codigo": None}, PLANOS)
    mudanca = _mover_plano(conn, "PLA-1", "PLANO-PLI", "u")
    assert mudanca["depois"] == {"abrangencia": "setorial", "plano_geral": "PLANO-PLI"}
    assert conn.updates[0][:2] == ("setorial", "uuid-pli")


def test_plano_sem_plano_geral_volta_a_multisetorial():
    from api.services.hierarquia_reorganizacao import _mover_plano
    conn = _ConexaoPlano({"id": "x", "abrangencia": "setorial", "plano_geral_codigo": "PLANO-PLI"}, PLANOS)
    assert _mover_plano(conn, "PLA-1", "", "u")["depois"] == {"abrangencia": "multisetorial", "plano_geral": None}


@pytest.mark.parametrize("geral", ["PLA-SET", "PLA-1", "PLANO-OUTROS", "NAO-EXISTE"])
def test_plano_geral_precisa_ser_outro_plano_multisetorial(geral):
    from api.exceptions import DemandaValidationError
    from api.services.hierarquia_reorganizacao import _mover_plano
    conn = _ConexaoPlano({"id": "x", "abrangencia": "multisetorial", "plano_geral_codigo": None}, PLANOS)
    with pytest.raises(DemandaValidationError):
        _mover_plano(conn, "PLA-1", geral, "u")


def test_plano_outros_nao_muda_de_nivel():
    from api.exceptions import DemandaValidationError
    from api.services.hierarquia_reorganizacao import _mover_plano
    with pytest.raises(DemandaValidationError):
        _mover_plano(_ConexaoPlano(None, PLANOS), "PLANO-OUTROS", "PLANO-PLI", "u")


def test_plano_inativo_nao_e_escolhido():
    from api.exceptions import DemandaValidationError
    from api.services.hierarquia_reorganizacao import _plano

    class Inativo:
        def execute(self, query, params=()):
            assert "AND ativo" in query
            return type("R", (), {"fetchone": lambda _s: None})()

    with pytest.raises(DemandaValidationError):
        _plano(Inativo(), "PLANO-PEF")


# --- Vínculo alterado pelo Analista durante a análise ---------------------------

VINCULO = {"tipo": "projeto", "codigo": "PRJ-1", "plano_codigo": "PLANO-PLI"}


@pytest.fixture
def servico_analise(monkeypatch):
    from api.services import hierarquia_reorganizacao
    chamadas = []

    def alterar(tipo, codigo, item, *, usuario_id, usuario_nome):
        chamadas.append((tipo, codigo, item))
        return True

    monkeypatch.setattr(hierarquia_reorganizacao, "alterar_vinculo_na_analise", alterar)
    return chamadas


@pytest.mark.parametrize("perfil", ["ADMIN", "GESTOR", "OPERADOR", "VISUALIZADOR"])
def test_so_analista_altera_vinculo_na_analise(perfil, servico_analise):
    r = client(perfil).post("/api/demandas/analise/vinculo", json=VINCULO)
    assert r.status_code == 403
    assert servico_analise == []


def test_analista_altera_vinculo_sem_senha(servico_analise):
    r = client("ANALISTA").post("/api/demandas/analise/vinculo", json={**VINCULO, "programa_codigo": "PRO-1"})
    assert r.status_code == 200, r.text
    assert r.json() == {"alterado": True}
    assert servico_analise == [("projeto", "PRJ-1", {"plano_codigo": "PLANO-PLI", "programa_codigo": "PRO-1"})]


class _ConexaoAnalise:
    def __init__(self, status):
        self.status, self.consultas = status, []

    def execute(self, query, params=()):
        self.consultas.append(query)
        resultado = {"status": self.status} if self.status else None
        return type("R", (), {"fetchone": lambda _s: resultado})()


def _com_conexao(monkeypatch, conn):
    from contextlib import contextmanager
    from api.services import hierarquia_reorganizacao as h

    @contextmanager
    def atomica():
        yield conn

    monkeypatch.setattr(h, "atomic_connection", atomica)
    return h


@pytest.mark.parametrize("status", ["analise_aprovada", "analise_reprovada", "hierarq_em_andamento"])
def test_vinculo_fora_da_analise_e_recusado(monkeypatch, status):
    from api.exceptions import DemandaValidationError
    h = _com_conexao(monkeypatch, _ConexaoAnalise(status))
    monkeypatch.setattr(h, "_mover", lambda *a: pytest.fail("não deve mover fora da análise"))
    with pytest.raises(DemandaValidationError, match="durante a análise"):
        h.alterar_vinculo_na_analise("projeto", "PRJ-1", {"plano_codigo": "PLANO-PLI"}, usuario_id="u", usuario_nome="A")


def test_vinculo_em_analise_e_alterado_e_auditado(monkeypatch):
    conn = _ConexaoAnalise("analise_em_avaliacao")
    h = _com_conexao(monkeypatch, conn)
    auditorias = []
    monkeypatch.setattr(h, "_mover", lambda c, tipo, codigo, item, u: {"antes": {"plano": "A"}, "depois": {"plano": "B"}})
    monkeypatch.setattr(h.auditoria_repository, "registrar", lambda **kw: auditorias.append(kw))
    assert h.alterar_vinculo_na_analise("programa", "PRO-1", {"plano_codigo": "B"}, usuario_id="u", usuario_nome="A")
    assert "FOR UPDATE" in conn.consultas[0] and "demandas.programa" in conn.consultas[0]
    assert auditorias[0]["operacao"] == "UPDATE"


def test_vinculo_de_demanda_inexistente(monkeypatch):
    from api.exceptions import DemandaNotFoundError
    h = _com_conexao(monkeypatch, _ConexaoAnalise(None))
    with pytest.raises(DemandaNotFoundError):
        h.alterar_vinculo_na_analise("plano", "X", {}, usuario_id="u", usuario_nome="A")
