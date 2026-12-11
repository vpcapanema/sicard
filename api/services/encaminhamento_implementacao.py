"""Encaminhamento individual de uma demanda com aval para implementação."""
from datetime import datetime, timezone

from psycopg import sql

from api.constants import TIPO_DEMANDA_ID_TO_COD
from api.db.connection import atomic_connection, get_connection
from api.exceptions import DemandaValidationError, HierarquizacaoNotFoundError
from api.repositories import hierarquizacao_repository, sigma_usuario_repository
from api.services import autorizacao
from api.services.hierarquizacao_service import resultados_desatualizados
from api.services.publicacao_hierarquizacao import assinatura_resultados


def _pode_receber(usuario_id):
    with get_connection() as conn:
        return bool(conn.execute(
            """SELECT 1 FROM usuarios.usuario_perfil u
               JOIN usuarios.perfil p ON p.codigo = u.perfil_codigo
               WHERE u.sigma_usuario_id = %s AND u.ativo AND u.sigma_ativo
                 AND p.ativo AND p.sigma_ativo""",
            (usuario_id,),
        ).fetchone())


def responsaveis():
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT u.sigma_usuario_id FROM usuarios.usuario_perfil u
               JOIN usuarios.perfil p ON p.codigo = u.perfil_codigo
               WHERE u.ativo AND u.sigma_ativo AND p.ativo AND p.sigma_ativo"""
        ).fetchall()
    nomes = sigma_usuario_repository.nomes_por_ids([str(r["sigma_usuario_id"]) for r in rows])
    return [{"id": usuario_id, "nome": nome}
            for usuario_id, nome in sorted(nomes.items(), key=lambda item: item[1].casefold())]


def listar(user):
    com_gestao = autorizacao.permite(user, "mad.operar")
    with get_connection() as conn:
        return conn.execute(
            """SELECT id, demanda_codigo, demanda_nome, rodada_codigo, rodada_nome,
                      referencia_aval, responsavel_nome, remetente_nome, enviado_em,
                      responsavel_id = %s AS recebido
               FROM demandas.encaminhamento_implementacao
               WHERE %s OR responsavel_id = %s
               ORDER BY enviado_em DESC, demanda_codigo""",
            (user.id, com_gestao, user.id),
        ).fetchall()


def enviar(rodada_codigo, demanda_codigo, responsavel_id, referencia_aval, user):
    responsavel = sigma_usuario_repository.find_active_by_id(str(responsavel_id))
    bloqueado_ate = responsavel.get("bloqueado_ate") if responsavel else None
    bloqueado = bloqueado_ate and bloqueado_ate.replace(
        tzinfo=bloqueado_ate.tzinfo or timezone.utc
    ) > datetime.now(timezone.utc)
    if not responsavel or bloqueado or not _pode_receber(responsavel_id):
        raise DemandaValidationError("Selecione um responsável com acesso ativo ao SICARD.", field="responsavel_id")
    nome_responsavel = responsavel.get("nome_pessoa") or responsavel["username"]
    with atomic_connection() as conn:
        rodada = hierarquizacao_repository.get_by_codigo(rodada_codigo, for_update=True)
        if not rodada:
            raise HierarquizacaoNotFoundError(rodada_codigo)
        if rodada["status"] != "homologada" or resultados_desatualizados(rodada):
            raise DemandaValidationError(
                "Selecione uma rodada com resultados vigentes e homologados.", field="rodada_codigo",
            )
        resultados = rodada.get("ranking") or []
        demanda = next((item for item in resultados if item.get("codigo") == demanda_codigo), None)
        if demanda is None or not demanda.get("demanda_id"):
            raise DemandaValidationError(
                "A demanda selecionada precisa ter resultado consolidado na rodada.", field="demanda_codigo",
            )
        tipo = TIPO_DEMANDA_ID_TO_COD[rodada["tipo_demanda_id"]]
        atual = conn.execute(
            sql.SQL("SELECT codigo, nome FROM {} WHERE id = %s AND codigo = %s FOR UPDATE")
               .format(sql.Identifier("demandas", tipo)),
            (demanda["demanda_id"], demanda_codigo),
        ).fetchone()
        if not atual:
            raise DemandaValidationError("A demanda da rodada não foi localizada.", field="demanda_codigo")
        params = (demanda_codigo, atual["nome"], rodada_codigo, rodada["nome"], assinatura_resultados(rodada),
                  referencia_aval, responsavel_id, nome_responsavel, user.id, user.nome)
        novo = conn.execute(
            """INSERT INTO demandas.encaminhamento_implementacao
                   (demanda_codigo, demanda_nome, rodada_codigo, rodada_nome, assinatura_resultados,
                    referencia_aval, responsavel_id, responsavel_nome, remetente_id, remetente_nome)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (demanda_codigo) DO NOTHING
               RETURNING id, demanda_codigo, responsavel_nome, enviado_em""",
            params,
        ).fetchone()
        if novo:
            return novo
        anterior = conn.execute(
            """SELECT id, demanda_codigo, responsavel_nome, enviado_em
               FROM demandas.encaminhamento_implementacao
               WHERE demanda_codigo = %s AND rodada_codigo = %s AND responsavel_id = %s
                 AND referencia_aval = %s AND remetente_id = %s""",
            (demanda_codigo, rodada_codigo, responsavel_id, referencia_aval, user.id),
        ).fetchone()
        if anterior:
            return anterior
        raise DemandaValidationError(
            "Esta demanda já foi encaminhada para implementação. Consulte o encaminhamento registrado.",
            field="demanda_codigo",
        )
