"""Reorganização da hierarquia plano geral > plano setorial > programa > projeto pelo Gestor.

Plano setorial é um plano de abrangência setorial ligado a um plano geral
(multisetorial).

Usada pela tabela de demandas: um ou vários registros mudam de plano (programas)
ou de plano/programa (projetos) numa única transação, depois de o Gestor
confirmar a senha. Os triggers de 198/199 garantem a coerência no banco:
projeto sem programa real vai para o «Outros programas» do seu plano, e
programa que muda de plano leva os seus projetos junto.
"""
from __future__ import annotations

from typing import Any

from api.constants import CODIGO_PLANO_OUTROS, STATUS_INICIAL_DEMANDA
from api.db.connection import atomic_connection
from api.exceptions import DemandaNotFoundError, DemandaValidationError
from api.repositories import auditoria_repository
from api.services.hierarquia_outros import is_programa_outros

TIPOS = ("plano", "programa", "projeto")


def _plano(conn, codigo: str | None) -> dict[str, Any]:
    codigo = (codigo or "").strip() or CODIGO_PLANO_OUTROS
    row = conn.execute("SELECT id, codigo FROM demandas.plano WHERE codigo = %s AND ativo", (codigo,)).fetchone()
    if not row:
        raise DemandaValidationError(f"Plano não encontrado: {codigo}.", field="plano_codigo")
    return row


def _programa(conn, codigo: str) -> dict[str, Any]:
    row = conn.execute(
        """SELECT pg.id, pg.codigo, pg.sentinela, pl.codigo AS plano_codigo
             FROM demandas.programa pg JOIN demandas.plano pl ON pl.id = pg.plano_id
            WHERE pg.codigo = %s""",
        (codigo,),
    ).fetchone()
    if not row:
        raise DemandaValidationError(f"Programa não encontrado: {codigo}.", field="programa_codigo")
    if row["sentinela"]:
        raise DemandaValidationError("«Outros programas» não é escolhido diretamente: selecione só o plano.",
                                     field="programa_codigo")
    return row


def _mover_plano(conn, codigo: str, plano_geral_codigo: str | None, usuario_id: str) -> dict | None:
    """Com plano geral, o plano fica setorial dele; sem, volta a ser multisetorial."""
    if codigo == CODIGO_PLANO_OUTROS:
        raise DemandaValidationError("O plano «Outros planos» do sistema não muda de nível.", field="codigo")
    atual = conn.execute(
        """SELECT p.id, p.abrangencia, g.codigo AS plano_geral_codigo
             FROM demandas.plano p LEFT JOIN demandas.plano g ON g.id = p.plano_geral_id
            WHERE p.codigo = %s""",
        (codigo,),
    ).fetchone()
    if not atual:
        raise DemandaNotFoundError(codigo)
    geral_codigo = (plano_geral_codigo or "").strip() or None
    geral = None
    if geral_codigo:
        if geral_codigo in (codigo, CODIGO_PLANO_OUTROS):
            raise DemandaValidationError("Escolha outro plano como plano geral.", field="plano_geral_codigo")
        geral = conn.execute(
            "SELECT id, codigo, abrangencia FROM demandas.plano WHERE codigo = %s AND ativo", (geral_codigo,)
        ).fetchone()
        if not geral or geral["abrangencia"] != "multisetorial":
            raise DemandaValidationError(f"Plano geral não encontrado ou não multisetorial: {geral_codigo}.",
                                         field="plano_geral_codigo")
    antes = {"abrangencia": atual["abrangencia"], "plano_geral": atual["plano_geral_codigo"]}
    depois = {"abrangencia": "setorial" if geral else "multisetorial", "plano_geral": geral_codigo}
    if antes == depois:
        return None
    conn.execute(
        """UPDATE demandas.plano SET abrangencia = %s, plano_geral_id = %s, atualizado_por = %s
            WHERE codigo = %s""",
        (depois["abrangencia"], geral["id"] if geral else None, usuario_id, codigo),
    )
    return {"antes": antes, "depois": depois}


def _mover_programa(conn, codigo: str, plano_codigo: str | None, usuario_id: str) -> dict | None:
    if is_programa_outros(codigo):
        raise DemandaValidationError("O programa «Outros programas» do sistema não muda de plano.", field="plano_codigo")
    atual = conn.execute(
        """SELECT pg.id, pl.codigo AS plano_codigo FROM demandas.programa pg
             JOIN demandas.plano pl ON pl.id = pg.plano_id WHERE pg.codigo = %s""",
        (codigo,),
    ).fetchone()
    if not atual:
        raise DemandaNotFoundError(codigo)
    plano = _plano(conn, plano_codigo)
    if plano["codigo"] == atual["plano_codigo"]:
        return None
    conn.execute(
        """UPDATE demandas.programa
              SET plano_id = %s, vinculo_institucional = %s, atualizado_por = %s
            WHERE codigo = %s""",
        (plano["id"], plano["codigo"] != CODIGO_PLANO_OUTROS, usuario_id, codigo),
    )
    return {"antes": {"plano": atual["plano_codigo"]}, "depois": {"plano": plano["codigo"]}}


def _mover_projeto(conn, codigo: str, plano_codigo: str | None, programa_codigo: str | None,
                   usuario_id: str) -> dict | None:
    atual = conn.execute(
        """SELECT pj.plano_id, pg.codigo AS programa_codigo, pg.sentinela
             FROM demandas.projeto pj JOIN demandas.programa pg ON pg.id = pj.programa_id
            WHERE pj.codigo = %s""",
        (codigo,),
    ).fetchone()
    if not atual:
        raise DemandaNotFoundError(codigo)
    programa_codigo = (programa_codigo or "").strip()
    if programa_codigo:
        programa = _programa(conn, programa_codigo)
        if plano_codigo and plano_codigo.strip() and plano_codigo.strip() != programa["plano_codigo"]:
            raise DemandaValidationError(
                f"O programa {programa_codigo} pertence ao plano {programa['plano_codigo']}, não a {plano_codigo}.",
                field="plano_codigo")
        novo = {"plano_id": programa["plano_codigo"], "programa_id": programa["id"],
                "vinculo_institucional": True, "vinculo_tipo": "programa"}
        depois = {"plano": programa["plano_codigo"], "programa": programa_codigo}
    else:
        plano = _plano(conn, plano_codigo)
        com_plano = plano["codigo"] != CODIGO_PLANO_OUTROS
        # programa_id: o trigger fn_projeto_hierarquia põe o «Outros programas» do plano.
        novo = {"plano_id": plano["codigo"], "programa_id": None,
                "vinculo_institucional": com_plano, "vinculo_tipo": "plano" if com_plano else ""}
        depois = {"plano": plano["codigo"], "programa": None}
    antes = {"plano": atual["plano_id"], "programa": None if atual["sentinela"] else atual["programa_codigo"]}
    if antes == depois:
        return None
    conn.execute(
        """UPDATE demandas.projeto
              SET plano_id = %(plano_id)s,
                  programa_id = COALESCE(%(programa_id)s, programa_id),
                  vinculo_institucional = %(vinculo_institucional)s,
                  vinculo_tipo = %(vinculo_tipo)s,
                  atualizado_por = %(usuario_id)s
            WHERE codigo = %(codigo)s""",
        {**novo, "usuario_id": usuario_id, "codigo": codigo},
    )
    return {"antes": antes, "depois": depois}


def _mover(conn, tipo: str, codigo: str, item: dict[str, Any], usuario_id: str) -> dict | None:
    if tipo == "plano":
        return _mover_plano(conn, codigo, item.get("plano_geral_codigo"), usuario_id)
    if tipo == "programa":
        return _mover_programa(conn, codigo, item.get("plano_codigo"), usuario_id)
    return _mover_projeto(conn, codigo, item.get("plano_codigo"), item.get("programa_codigo"), usuario_id)


def alterar_vinculo_na_analise(tipo: str, codigo: str, item: dict[str, Any], *,
                               usuario_id: str, usuario_nome: str) -> bool:
    """O Analista troca o vínculo de uma demanda só enquanto ela está em análise.

    Fora da análise, o vínculo muda apenas pela tabela de demandas, pelo Gestor.
    Devolve se houve mudança."""
    if tipo not in TIPOS:
        raise DemandaValidationError("Tipo de demanda inválido.", field="tipo")
    codigo = (codigo or "").strip()
    with atomic_connection() as conn:
        row = conn.execute(f"SELECT status FROM demandas.{tipo} WHERE codigo = %s FOR UPDATE", (codigo,)).fetchone()
        if not row:
            raise DemandaNotFoundError(codigo)
        if row["status"] != STATUS_INICIAL_DEMANDA:
            raise DemandaValidationError(
                "O vínculo só pode ser alterado pelo Analista durante a análise da demanda; "
                "depois disso, apenas o Gestor altera pela tabela de demandas.", field="status")
        mudanca = _mover(conn, tipo, codigo, item, usuario_id)
        if not mudanca:
            return False
        auditoria_repository.registrar(
            categoria="hierarquia", operacao="UPDATE", schema_nome="demandas",
            tabela=tipo, usuario_id=usuario_id, usuario_nome=usuario_nome,
            mensagem=f"Vínculo de {tipo} {codigo} alterado pelo Analista durante a análise",
            dados_anteriores=mudanca["antes"], dados_novos=mudanca["depois"],
            contexto={"codigo": codigo}, origem="web",
        )
    return True


def reorganizar(tipo: str, itens: list[dict[str, Any]], *, usuario_id: str, usuario_nome: str) -> int:
    """Aplica todas as mudanças ou nenhuma. Devolve quantos registros mudaram."""
    if tipo not in TIPOS:
        raise DemandaValidationError("Tipo de demanda inválido.", field="tipo")
    if not itens:
        raise DemandaValidationError("Selecione ao menos um registro.", field="itens")
    alterados = 0
    with atomic_connection() as conn:
        for item in itens:
            codigo = str(item.get("codigo") or "").strip()
            if not codigo:
                raise DemandaValidationError("Registro sem código.", field="codigo")
            mudanca = _mover(conn, tipo, codigo, item, usuario_id)
            if not mudanca:
                continue
            alterados += 1
            auditoria_repository.registrar(
                categoria="hierarquia", operacao="UPDATE", schema_nome="demandas",
                tabela=tipo, usuario_id=usuario_id, usuario_nome=usuario_nome,
                mensagem=f"Hierarquia de {tipo} {codigo} reorganizada pelo Gestor",
                dados_anteriores=mudanca["antes"], dados_novos=mudanca["depois"],
                contexto={"codigo": codigo}, origem="web",
            )
    return alterados
