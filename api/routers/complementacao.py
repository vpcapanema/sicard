"""Complementacao dinamica dos atributos requeridos pela matriz vigente."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal
from math import isfinite
from typing import Any, Literal
from uuid import UUID
from urllib.parse import quote
from api.repositories import solicitacao_complementacao_repository as solicitacoes
from api.services.solicitacao_complementacao_service import (
    ORIGEM_GEOMETRIA_EXTRAORDINARIA, STATUS_GEOMETRIA_EXTRAORDINARIA, bloquear, solicitar,
)

from fastapi import APIRouter, Body, Depends, HTTPException, File, Form, UploadFile
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from psycopg import sql

from api.db.connection import atomic_connection
from api.deps.auth import require_operator, require_analyst
from api.constants import STATUS_EM_HIERARQUIZACAO, STATUS_HIERARQUIZACAO_COMPLEMENTACAO
from api.services.atributos_hierarquizacao import (
    atualizar_cadastrais, colunas_da_hierarquizacao, pendencias, vazio, VINCULOS_CADASTRAIS,
    remover_resultados_fase3, valor_dinamico,
)
from api.services.complementacao_atributos_service import solicitar_hierarquizacao
from api.matriz_colunas import extrair_colunas
from api.repositories import hierarquizacao_repository, sigma_usuario_repository, demanda_repository, plano_repository, programa_repository, dominio_repository, analise_demanda_repository
from api.services.session_service import SessionUser
from api.services import autorizacao as authz
from api.services import demanda_service, plano_service, programa_service
from api.services.campos_demanda import resolver_nomes_registros, mesclar_atributos_nativos
from api.schemas.demanda import DemandaUpdateSchema
from api.schemas.plano import PlanoUpdateSchema
from api.schemas.programa import ProgramaUpdateSchema
from api.exceptions import DemandaValidationError

router = APIRouter(prefix="/complementacao", tags=["complementacao"])
STATUS_COMPLEMENTACAO = "analise_aguardando_complementacao"
CADASTROS = {
    "projeto": (demanda_repository, demanda_service, DemandaUpdateSchema, demanda_service.atualizar_demanda),
    "plano": (plano_repository, plano_service, PlanoUpdateSchema, plano_service.atualizar_plano),
    "programa": (programa_repository, programa_service, ProgramaUpdateSchema, programa_service.atualizar_programa),
}
ATRIBUTOS_CADASTRAIS = {
    "maturidade_objeto", "capex_estimado", "base_estimativa_capex",
    "prazo_referencia_meses", "base_estimativa_prazo",
}


class SolicitacaoConteudo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    descricao: str = Field(min_length=1, max_length=5000)
    categorias: list[str] = Field(min_length=1, max_length=2)
    parecer_tecnico: str = Field(max_length=10000)
    mensagem_gestor: str = Field(max_length=10000)


class SolicitacaoEdicao(SolicitacaoConteudo):
    revisao: int = Field(ge=0)


class SolicitacaoCriacao(SolicitacaoConteudo):
    demanda_tipo: str
    demanda_codigo: str = Field(min_length=1)
    hierarquizacao_codigo: str | None = None
    geometria_extraordinaria: bool = False


class NotificacaoConfirmacao(BaseModel):
    model_config = ConfigDict(extra="forbid")
    assinatura: str = Field(pattern=r"^[a-f0-9]{64}$")


class ParecerRevisao(NotificacaoConfirmacao):
    confirmado: Literal[True]


def _perfil_central(user):
    if not _visao_ampla(user):
        authz.negar(user, 'consultar a central de pendências', ('mocad.visualizar', 'mad.visualizar'))


def _visao_ampla(user):
    return (authz.permite(user, 'area_restrita.visualizar') or
            authz.permite(user, 'mocad.visualizar', escopo='todos') or
            authz.permite(user, 'mad.visualizar', escopo='todos'))


def _permissao_pedido(pedido):
    if 'atributos_objeto' in pedido['categorias'] or pedido.get('origem') == ORIGEM_GEOMETRIA_EXTRAORDINARIA:
        return 'mad.operar'
    return 'mocad.solicitar_complementacao'


def _pode_gerir_pedido(pedido, user):
    return authz.permite(user, _permissao_pedido(pedido))


def _pedido_central(id, user, *, editar=False, lock=False, aceitar_extraordinaria=False):
    _perfil_central(user)
    pedido = solicitacoes.obter(id, interno=True, lock=lock)
    if not pedido:
        raise HTTPException(404, "Solicitação não encontrada.")
    if editar and not _pode_gerir_pedido(pedido, user):
        authz.negar(user, 'gerenciar esta solicitação de complementação', (_permissao_pedido(pedido),))
    if editar and not aceitar_extraordinaria and pedido.get('origem') == ORIGEM_GEOMETRIA_EXTRAORDINARIA:
        raise HTTPException(422, "O pedido extraordinário é atendido pela página de complementação de demandas.")
    if editar and "revisao" not in pedido:
        raise HTTPException(409, "A edição depende da aplicação da migração 153 no banco.")
    return pedido


def _enriquecer_pedido(pedido, user, cadastro=None, parecer=None, status_nomes=None):
    tipo = pedido["demanda_tipo"]
    cadastro = cadastro if cadastro is not None else CADASTROS[tipo][0].get_by_codigo(pedido["demanda_codigo"])
    if parecer is None:
        parecer = analise_demanda_repository.get_by_codigo(pedido["demanda_codigo"]) or {}
    extraordinaria = pedido.get("origem") == ORIGEM_GEOMETRIA_EXTRAORDINARIA
    tem_pdf = bool(not extraordinaria and parecer.get("tem_parecer_pdf") and parecer.get("demanda_tipo") == tipo)
    salvas = set(pedido.get("categorias_salvas") or {}) & set(pedido["categorias"])
    cumprimento = ("cumprida" if pedido["status"] == "atendida" else "em_atendimento" if salvas else "nao_iniciada")
    if status_nomes is None:
        status_nomes = {s["codigo"]: s.get("nome") for s in dominio_repository.list_status_demanda()}
    return {**pedido,
            "demanda_nome": (cadastro or {}).get("nome") or (cadastro or {}).get("titulo"),
            "demanda_status": (cadastro or {}).get("status"),
            "demanda_status_nome": status_nomes.get((cadastro or {}).get("status")),
            "representante_nome": (cadastro or {}).get("representante_nome"),
            "representante_email": (cadastro or {}).get("representante_email"),
            "demanda_solicitante": (cadastro or {}).get("representante_nome"),
            "demanda_solicitado_em": (cadastro or {}).get("criado_em"),
            "tem_parecer_pdf": tem_pdf,
            "parecer_pdf_url": f"/api/analise/{quote(pedido['demanda_codigo'], safe='')}/parecer.pdf" if tem_pdf else None,
            "parecer_pdf_gerado_em": parecer.get("parecer_pdf_gerado_em") if tem_pdf else None,
            "cumprimento_status": cumprimento,
            "categorias_atendidas": len(salvas),
            "pode_consultar_confirmacoes": not extraordinaria and _pode_gerir_pedido(pedido, user),
            "cadastro_disponivel": cadastro is not None,
            "migracao_pendente": "revisao" not in pedido,
            "pode_editar": bool(cadastro and "revisao" in pedido and pedido["status"] == "registrada"
                                and _pode_gerir_pedido(pedido, user))}


def _candidatos_central(cadastros):
    fases = {s["codigo"] for s in dominio_repository.list_status_demanda()
             if s["fase"] == "hierarquizacao"}
    dominios = dominio_repository.list_atributos_objeto()
    candidatos = {}
    vinculados = set()

    def adicionar(tipo, codigo, cadastro, categorias, hierarquia=None, faltantes=None, colunas=None):
        codigo_h = hierarquia["codigo"] if hierarquia else None
        atributos = categorias == ["atributos_objeto"]
        pode_criar = (cadastro.get("status") in {STATUS_EM_HIERARQUIZACAO, STATUS_HIERARQUIZACAO_COMPLEMENTACAO}
                      and hierarquia is not None and hierarquia.get("status") not in {"arquivada", "homologada"}
                      if atributos else cadastro.get("status") in {"analise_em_avaliacao", STATUS_COMPLEMENTACAO})
        chave = (tipo, str(codigo), codigo_h)
        rotulos = {f"cadastro:{d['codigo']}": {
            "nome": d.get("nome"), "descricao": d.get("descricao"), "unidade": d.get("unidade"),
            "grupo": "Dados cadastrais",
        } for d in dominios}
        rotulos.update({c["id"]: {"nome": c.get("alias"), "descricao": c.get("variavel"),
                                  "unidade": c.get("unidade"), "grupo": "Atributos da demanda"}
                        for c in colunas or []})
        candidatos[chave] = {
            "id": None, "demanda_tipo": tipo, "demanda_codigo": str(codigo),
            "hierarquizacao_codigo": codigo_h, "categorias": categorias,
            "status": "nao_solicitada", "descricao": "", "parecer_tecnico": "", "mensagem_gestor": "",
            "revisao": 0, "categorias_salvas": {}, "notificacao": {},
            "pendencias_atributos": faltantes or [], "pode_criar": pode_criar,
            "pendencias_detalhadas": [{"codigo": codigo, **rotulos.get(codigo, {}),
                                      "nome": (rotulos.get(codigo) or {}).get("nome") or "Atributo sem rótulo configurado"}
                                     for codigo in faltantes or []],
            "hierarquizacao_nome": (hierarquia or {}).get("nome"),
            "impedimento": (
                "Vincule a demanda a uma hierarquização aberta antes de solicitar atributos."
                if atributos and hierarquia is None else
                "Retome a demanda e a hierarquização antes de solicitar atributos."
                if atributos and not pode_criar else None
            ),
        }

    for (tipo, codigo), cadastro in cadastros.items():
        if cadastro.get("status") in {"analise_em_avaliacao", STATUS_COMPLEMENTACAO}:
            adicionar(tipo, codigo, cadastro, ["dados_cadastrais", "geometria"])
    for hierarquia in hierarquizacao_repository.list_all():
        if hierarquia.get("status") in {"arquivada", "homologada"}:
            continue
        colunas = None
        for obj in (hierarquia.get("dados_hierarquizacao") or {}).get("objetos", []):
            cab = deepcopy(obj.get("cabecalho_objeto") or {})
            tipo, codigo = cab.get("tipo_demanda"), str(cab.get("codigo"))
            cadastro = cadastros.get((tipo, codigo))
            if not cadastro or cadastro.get("status") not in fases:
                continue
            vinculados.add((tipo, codigo))
            if colunas is None:
                colunas = colunas_da_hierarquizacao(hierarquia)
            atualizar_cadastrais(cab, cadastro)
            faltantes = pendencias(cab, colunas, dominios)
            if faltantes:
                adicionar(tipo, codigo, cadastro, ["atributos_objeto"], hierarquia, faltantes, colunas)
    sem_contexto = [(chave, cadastro) for chave, cadastro in cadastros.items()
                   if cadastro.get("status") in fases and chave not in vinculados]
    if sem_contexto:
        colunas = colunas_da_hierarquizacao({})
        for (tipo, codigo), cadastro in sem_contexto:
            cab = {"tipo_demanda": tipo, "codigo": codigo}
            atualizar_cadastrais(cab, cadastro)
            faltantes = pendencias(cab, colunas, dominios)
            if faltantes:
                adicionar(tipo, codigo, cadastro, ["atributos_objeto"], faltantes=faltantes, colunas=colunas)
    return candidatos


@router.get("/solicitacoes")
def central_solicitacoes(user: SessionUser = Depends(require_analyst)):
    _perfil_central(user)
    cadastros = {(tipo, str(row["codigo"])): row for tipo, cadastro in CADASTROS.items()
                 for row in cadastro[0].list_all()}
    candidatos = _candidatos_central(cadastros)
    status_nomes = {s["codigo"]: s.get("nome") for s in dominio_repository.list_status_demanda()}
    pareceres = {(p["demanda_tipo"], p["demanda_codigo"]): p
                 for p in analise_demanda_repository.listar_pareceres([codigo for _, codigo in cadastros])}
    itens, abertos = [], set()
    for pedido in solicitacoes.listar(abertas=False, interno=True):
        chave = (pedido["demanda_tipo"], str(pedido["demanda_codigo"]), pedido.get("hierarquizacao_codigo"))
        atributos = "atributos_objeto" in pedido["categorias"]
        candidato = candidatos.get(chave)
        if atributos and (not candidato or candidato["categorias"] != ["atributos_objeto"]):
            continue
        item = _enriquecer_pedido(pedido, user, cadastros.get(chave[:2]), pareceres.get(chave[:2], {}), status_nomes)
        if atributos and candidato is not None:
            item["pendencias_atributos"] = candidato["pendencias_atributos"]
            item["pendencias_detalhadas"] = candidato["pendencias_detalhadas"]
            item["hierarquizacao_nome"] = candidato["hierarquizacao_nome"]
        itens.append(item)
        if pedido["status"] == "registrada":
            abertos.add(chave)
    for chave, candidato in candidatos.items():
        if chave in abertos:
            continue
        item = _enriquecer_pedido(candidato, user, cadastros[chave[:2]], pareceres.get(chave[:2], {}), status_nomes)
        item["pode_editar"] = candidato["pode_criar"] and _pode_gerir_pedido(candidato, user)
        itens.append(item)
    return itens


def _contexto_geometria_extraordinaria(tipo, codigo, user, *, cadastro=None):
    authz.exigir(user, 'mad.operar', acao='solicitar alteração extraordinária de geometria')
    if tipo not in CADASTROS:
        raise HTTPException(422, "Tipo de demanda inválido.")
    if cadastro is None:
        cadastro = CADASTROS[tipo][0].get_by_codigo(codigo)
    if not cadastro:
        raise HTTPException(404, "Demanda não encontrada.")
    if cadastro.get("status") not in STATUS_GEOMETRIA_EXTRAORDINARIA:
        raise HTTPException(409, "A demanda precisa estar em análise multicritério para solicitar a alteração extraordinária.")
    for pedido in solicitacoes.listar(tipo=tipo, codigo=codigo, interno=True):
        if pedido.get("hierarquizacao_codigo"):
            continue
        if pedido.get("origem") == ORIGEM_GEOMETRIA_EXTRAORDINARIA:
            return _enriquecer_pedido(pedido, user, cadastro=cadastro)
        raise HTTPException(409, "Já existe uma solicitação de cadastro ou geometria aberta para esta demanda.")
    return _enriquecer_pedido({
        "id": None, "demanda_tipo": tipo, "demanda_codigo": codigo,
        "hierarquizacao_codigo": None, "categorias": ["geometria"],
        "origem": ORIGEM_GEOMETRIA_EXTRAORDINARIA, "status": "nao_solicitada",
        "pode_criar": True,
        "descricao": "", "parecer_tecnico": "", "mensagem_gestor": "",
        "revisao": 0, "categorias_salvas": {}, "notificacao": {},
    }, user, cadastro=cadastro, parecer={}) | {"pode_editar": True}


@router.get("/solicitacoes/contexto")
def preparar_solicitacao(tipo: str, codigo: str, hierarquizacao_codigo: str | None = None,
                         user: SessionUser = Depends(require_analyst), geometria_extraordinaria: bool = False):
    if geometria_extraordinaria:
        if hierarquizacao_codigo:
            raise HTTPException(422, "A alteração extraordinária de geometria é solicitada para a demanda.")
        return _contexto_geometria_extraordinaria(tipo, codigo, user)
    for item in central_solicitacoes(user):
        if (item["demanda_tipo"] == tipo and item["demanda_codigo"] == codigo
                and item.get("hierarquizacao_codigo") == hierarquizacao_codigo
                and item["status"] in {"nao_solicitada", "registrada"}):
            return item
    raise HTTPException(404, "Não há pendência disponível neste contexto. Atualize a central.")


@router.post("/solicitacoes", status_code=201)
def criar_solicitacao(body: SolicitacaoCriacao, user: SessionUser = Depends(require_analyst)):
    _perfil_central(user)
    if body.demanda_tipo not in CADASTROS:
        raise HTTPException(422, "Tipo de demanda inválido.")
    if not body.descricao.strip():
        raise HTTPException(422, "Informe o motivo da solicitação.")
    categorias = list(dict.fromkeys(body.categorias))
    atributos = categorias == ["atributos_objeto"]
    if not set(categorias) <= ({"atributos_objeto"} if atributos else {"dados_cadastrais", "geometria"}):
        raise HTTPException(422, "Solicite atributos separadamente do cadastro e geometria.")
    if atributos != bool(body.hierarquizacao_codigo):
        raise HTTPException(422, "Selecione uma hierarquização somente para atributos.")
    if body.geometria_extraordinaria and categorias != ["geometria"]:
        raise HTTPException(422, "A alteração extraordinária aceita apenas a categoria Geometria.")
    perm = _permissao_pedido({
        "categorias": categorias,
        "origem": ORIGEM_GEOMETRIA_EXTRAORDINARIA if body.geometria_extraordinaria else None,
    })
    authz.exigir(user, perm, acao='criar esta solicitação de complementação')
    with atomic_connection() as conn:
        if body.hierarquizacao_codigo:
            hierarquizacao_repository.get_by_codigo(body.hierarquizacao_codigo, for_update=True)
        cadastro = bloquear(conn, body.demanda_tipo, body.demanda_codigo)
        if not cadastro:
            raise HTTPException(404, "Demanda não encontrada.")
        candidato = (
            _contexto_geometria_extraordinaria(body.demanda_tipo, body.demanda_codigo, user, cadastro=cadastro)
            if body.geometria_extraordinaria else
            preparar_solicitacao(body.demanda_tipo, body.demanda_codigo, body.hierarquizacao_codigo, user)
        )
        if candidato["id"]:
            raise HTTPException(409, "Já existe solicitação aberta. Atualize a central para editá-la.")
        if not candidato["pode_criar"]:
            raise HTTPException(409, candidato["impedimento"])
        pedido = solicitar(body.demanda_codigo, categorias=categorias, descricao=body.descricao,
                           user=user, hierarquizacao_codigo=body.hierarquizacao_codigo,
                           demanda_tipo=body.demanda_tipo, geometria_extraordinaria=body.geometria_extraordinaria)
        campos = body.model_dump(include={"descricao", "categorias", "parecer_tecnico", "mensagem_gestor"})
        campos.update(categorias=categorias, descricao=body.descricao.strip(),
                      parecer_tecnico=body.parecer_tecnico.strip(), mensagem_gestor=body.mensagem_gestor.strip())
        atualizado = solicitacoes.editar(pedido["id"], campos, user)
    return _enriquecer_pedido(atualizado, user, cadastro)


@router.get("/solicitacoes/{solicitacao_id}")
def detalhe_solicitacao(solicitacao_id: UUID, user: SessionUser = Depends(require_analyst)):
    pedido = _pedido_central(solicitacao_id, user)
    if "atributos_objeto" in pedido["categorias"]:
        for item in central_solicitacoes(user):
            if item.get("id") == pedido["id"]:
                return item
    return _enriquecer_pedido(pedido, user)


@router.patch("/solicitacoes/{solicitacao_id}")
def editar_solicitacao(solicitacao_id: UUID, body: SolicitacaoEdicao,
                      user: SessionUser = Depends(require_analyst)):
    with atomic_connection():
        pedido = _pedido_central(solicitacao_id, user, editar=True, lock=True, aceitar_extraordinaria=True)
        if pedido["status"] != "registrada":
            raise HTTPException(409, "Solicitações atendidas são somente leitura.")
        if body.revisao != pedido["revisao"]:
            raise HTTPException(409, "A solicitação foi alterada. Recarregue antes de editar.")
        if (pedido.get("notificacao") or {}).get("status") == "enviando":
            raise HTTPException(409, "Aguarde a conclusão da notificação antes de editar.")
        categorias = list(dict.fromkeys(body.categorias))
        permitidas = {"atributos_objeto"} if pedido.get("hierarquizacao_codigo") else {"dados_cadastrais", "geometria"}
        extraordinaria = pedido.get("origem") == ORIGEM_GEOMETRIA_EXTRAORDINARIA
        if (not set(categorias) <= permitidas or not body.descricao.strip()
                or (extraordinaria and categorias != ["geometria"])):
            raise HTTPException(422, "Informe o motivo e categorias compatíveis com o contexto original.")
        if set(categorias) != set(pedido["categorias"]) and pedido.get("categorias_salvas"):
            raise HTTPException(409, "As categorias já possuem atendimento registrado e não podem ser alteradas.")
        if not CADASTROS[pedido["demanda_tipo"]][0].get_by_codigo(pedido["demanda_codigo"]):
            raise HTTPException(409, "Cadastro de origem indisponível.")
        campos = body.model_dump(exclude={"revisao"})
        campos.update(categorias=categorias, descricao=body.descricao.strip(),
                      parecer_tecnico=body.parecer_tecnico.strip(), mensagem_gestor=body.mensagem_gestor.strip())
        atualizado = solicitacoes.editar(solicitacao_id, campos, user)
    return _enriquecer_pedido(atualizado, user)


@router.get("/solicitacoes/{solicitacao_id}/previsualizacao")
def previsualizar_notificacao(solicitacao_id: UUID, user: SessionUser = Depends(require_analyst)):
    from api.services.complementacao_atributos_service import preparar_notificacao
    pedido = _pedido_central(solicitacao_id, user, editar=True)
    if pedido["status"] != "registrada":
        raise HTTPException(409, "A solicitação já foi atendida.")
    cadastro = CADASTROS[pedido["demanda_tipo"]][0].get_by_codigo(pedido["demanda_codigo"])
    if not cadastro:
        raise HTTPException(409, "Cadastro de origem indisponível.")
    previa, _ = preparar_notificacao(pedido, cadastro.get("representante_email"),
                                      pedido.get("hierarquizacao_codigo") or "", nome_demanda=cadastro.get("nome"))
    if "atributos_objeto" not in pedido["categorias"]:
        from api.services import parecer_complementacao_service
        previa["parecer_revisao"] = parecer_complementacao_service.estado(pedido)
    return previa


@router.post("/solicitacoes/{solicitacao_id}/parecer/atualizar")
def atualizar_parecer_pendencia(solicitacao_id: UUID, user: SessionUser = Depends(require_analyst)):
    from api.services import parecer_complementacao_service
    return parecer_complementacao_service.atualizar(_pedido_central(solicitacao_id, user, editar=True), user)


@router.post("/solicitacoes/{solicitacao_id}/parecer/revisar")
def revisar_parecer_pendencia(solicitacao_id: UUID, body: ParecerRevisao,
                            user: SessionUser = Depends(require_analyst)):
    from api.services import parecer_complementacao_service
    return parecer_complementacao_service.revisar(
        _pedido_central(solicitacao_id, user, editar=True), body.assinatura, user)


@router.post("/solicitacoes/{solicitacao_id}/notificar")
def notificar_solicitacao(solicitacao_id: UUID, user: SessionUser = Depends(require_analyst),
                         body: NotificacaoConfirmacao | None = None):
    from api.services.complementacao_atributos_service import _notificar
    pedido = _pedido_central(solicitacao_id, user, editar=True)
    if pedido["status"] != "registrada":
        raise HTTPException(409, "A solicitação já foi atendida.")
    if "atributos_objeto" in pedido["categorias"] and not pedido.get("mensagem_gestor", "").strip():
        raise HTTPException(422, "Preencha e salve a mensagem ao solicitante antes de notificar.")
    revisao = None
    if "atributos_objeto" not in pedido["categorias"]:
        from api.services import parecer_complementacao_service
        revisao = parecer_complementacao_service.estado(pedido)
        if not revisao["atualizado"] or not revisao["revisado"]:
            raise HTTPException(409, "Atualize e confirme a revisão do parecer vigente antes de enviar.")
    cadastro = CADASTROS[pedido["demanda_tipo"]][0].get_by_codigo(pedido["demanda_codigo"])
    if not cadastro:
        raise HTTPException(409, "Cadastro de origem indisponível.")
    return _notificar(pedido, cadastro.get("representante_email"), pedido.get("hierarquizacao_codigo") or "",
                      user, anexar_parecer=True, assinatura_previa=body.assinatura if body else None,
                      revisao_parecer=revisao,
                      cadastro_snapshot={k: str(cadastro[k]) if cadastro.get(k) is not None else None
                                         for k in ("nome", "representante_nome", "representante_email", "criado_em")})


@router.post("/solicitacoes/{solicitacao_id}/confirmacoes")
def confirmar_notificacao(solicitacao_id: UUID, user: SessionUser = Depends(require_analyst)):
    from api.services import email_confirmacoes
    from api.services.email_service import FalhaEmail
    from api.routers.email import _erro
    pedido = _pedido_central(solicitacao_id, user, editar=True)
    if (pedido.get("notificacao") or {}).get("status") not in {"aceito_smtp", "indeterminado", "enviando"}:
        raise HTTPException(409, "Não há envio registrado para consultar confirmações.")
    try:
        return email_confirmacoes.coletar_pendencia(pedido, usuario_id=str(user.id))
    except FalhaEmail as exc:
        raise _erro(exc) from exc


def _visivel(demanda: dict, user: SessionUser, pessoa_id: str | None, pedidos=()) -> bool:
    status = demanda.get("status")
    if status != STATUS_COMPLEMENTACAO and not (
        status in STATUS_GEOMETRIA_EXTRAORDINARIA
        and any(p.get("origem") == ORIGEM_GEOMETRIA_EXTRAORDINARIA for p in pedidos)
    ):
        return False
    return _visao_ampla(user) or _pode_editar(
        {}, pessoa_id=pessoa_id, usuario_id=str(user.id), demanda=demanda
    )


def _demanda_autorizada(tipo: str, codigo: str, user: SessionUser, categoria: str | None = None) -> dict:
    if tipo not in CADASTROS:
        raise HTTPException(422, "Tipo de demanda inválido.")
    demanda = CADASTROS[tipo][0].get_by_codigo(codigo)
    if not demanda:
        raise HTTPException(403, "Demanda indisponível para complementação por este usuário.")
    pedidos = _exigir_solicitacao(tipo, codigo, categoria)
    if not _visivel(demanda, user, _pessoa_id(user), pedidos):
        raise HTTPException(403, "Demanda indisponível para complementação por este usuário.")
    return demanda


def _exigir_solicitacao(tipo, codigo, categoria=None, hierarquizacao=None):
    pedidos = [p for p in solicitacoes.listar(tipo=tipo, codigo=codigo)
               if p.get('hierarquizacao_codigo') == hierarquizacao
               and (categoria is None or categoria in p['categorias'])]
    if not pedidos:
        raise HTTPException(403, 'Não existe solicitação aberta para esta complementação.')
    return pedidos


@router.post('/solicitacoes/{solicitacao_id}/concluir')
def concluir_solicitacao(solicitacao_id: UUID, user: SessionUser = Depends(require_operator)):
    pedido = solicitacoes.obter(solicitacao_id)
    if not pedido:
        raise HTTPException(404, 'Solicitação não encontrada.')
    if "atributos_objeto" in pedido["categorias"]:
        authz.exigir(user, 'solicitacao.cumprir', acao='cumprir esta solicitação de atributos')
        concluir_atributos(pedido["hierarquizacao_codigo"], pedido["demanda_codigo"], user)
        return solicitacoes.obter(solicitacao_id)
    authz.exigir(user, 'solicitacao.cumprir', acao='cumprir esta solicitação')
    tipo, codigo = pedido['demanda_tipo'], pedido['demanda_codigo']
    cadastro = CADASTROS[tipo][0].get_by_codigo(codigo)
    if not cadastro or not (
        _pode_editar({}, pessoa_id=_pessoa_id(user), usuario_id=str(user.id), demanda=cadastro)):
        raise HTTPException(403, 'Solicitação indisponível para este usuário.')
    with atomic_connection() as conn:
        bloquear(conn, tipo, codigo)
        pedido = solicitacoes.obter(solicitacao_id, lock=True)
        if pedido['status'] != 'registrada':
            return pedido
        faltantes = set(pedido['categorias']) - set(pedido['categorias_salvas'])
        if faltantes:
            raise HTTPException(422, 'Salve as alterações solicitadas antes de concluir: ' + ', '.join(sorted(faltantes)))
        return solicitacoes.atender(solicitacao_id, user.id)


def _pessoa_id(user: SessionUser) -> str | None:
    row = sigma_usuario_repository.find_active_by_id(user.id)
    return str(row["pessoa_id"]) if row and row.get("pessoa_id") else None


def _pode_editar(
    cabecalho: dict[str, Any],
    *,
    pessoa_id: str | None,
    usuario_id: str | None = None,
    demanda: dict[str, Any] | None = None,
) -> bool:
    if demanda is not None:
        return bool(
            (usuario_id and str(demanda.get("criado_por") or "") == usuario_id)
            or (pessoa_id and str(demanda.get("sigma_pessoa_id") or "") == pessoa_id)
        )
    atributos = cabecalho.get("atributos") or {}
    representante = atributos.get("representante") or {}
    responsaveis = [atributos.get("sigma_pessoa_id"), atributos.get("pessoa_id"), representante.get("pessoa_id")]
    return bool((usuario_id and str(atributos.get("criado_por") or "") == usuario_id)
                or (pessoa_id and any(str(p or "") == pessoa_id for p in responsaveis)))


def _cadastros() -> dict[str, dict[str, Any]]:
    return {str(d["codigo"]): d for repo in (plano_repository, programa_repository, demanda_repository)
            for d in (repo.list_all(incluir_geometria=False) if repo is demanda_repository else repo.list_all())}


def _acesso(cab: dict[str, Any], user: SessionUser, pessoa_id: str | None,
            cadastros: dict[str, dict[str, Any]]) -> bool:
    # Não utiliza a cópia histórica do agrupamento como fonte de autorização.
    demanda = cadastros.get(str(cab.get("codigo")))
    return bool(demanda and (
        _visao_ampla(user)
        or _pode_editar({}, pessoa_id=pessoa_id, usuario_id=str(user.id), demanda=demanda)
    ))


def _pode_listar(item: dict[str, Any], user: SessionUser) -> bool:
    return _visao_ampla(user) or item["pode_editar"]


def _matriz(row: dict[str, Any]) -> Any:
    dados = row.get("dados_hierarquizacao") or {}
    matriz = (dados.get("cabecalho_grupo") or {}).get("matriz_premissas_criterios")
    return matriz if extrair_colunas(matriz) else row.get("config_criterios") or matriz


def _item(row: dict[str, Any], obj: dict[str, Any], *, pode_editar: bool,
          dominios: list[dict] | None = None, colunas: list[dict] | None = None) -> dict[str, Any]:
    cab = obj.get("cabecalho_objeto") or {}
    if colunas is None:
        colunas = colunas_da_hierarquizacao(row, estrito=True)
    colunas_dinamicas = [col for col in colunas if col["id"] not in VINCULOS_CADASTRAIS]
    slots = cab.get("atributos_fase3") or {}
    nativos = ATRIBUTOS_CADASTRAIS - (
        {"capex_estimado", "base_estimativa_capex"} if cab.get("tipo_demanda") == "plano" else set()
    ) if dominios is None else {
        d["codigo"] for d in dominios
        if d["codigo"] in ATRIBUTOS_CADASTRAIS and cab.get("tipo_demanda") in d["tipos_objeto"]
    }
    valores_nativos = mesclar_atributos_nativos(cab.get("atributos") or {})
    preenchidos = sum(not vazio(valores_nativos.get(c)) for c in nativos) + sum(
        1 for col in colunas_dinamicas
        if not vazio(valor_dinamico(cab, col["id"]))
    )
    faltantes = pendencias(cab, colunas, dominios)
    return {
        "hierarquizacao_codigo": row["codigo"],
        "hierarquizacao_nome": row.get("nome"),
        "objeto_codigo": cab.get("codigo"),
        "objeto_nome": cab.get("nome"),
        "tipo_demanda": cab.get("tipo_demanda"),
        "total_atributos": len(colunas_dinamicas) + len(nativos),
        "atributos_preenchidos": preenchidos,
        "pode_editar": pode_editar,
        "situacao_complementacao": "em_complementacao" if faltantes else "complementada",
        "pendencias": faltantes,
        "colunas": colunas,
        "valores": slots,
    }


@router.get("/demandas/{tipo}")
def listar_demandas_complementaveis(tipo: str, user: SessionUser = Depends(require_operator)):
    if tipo not in CADASTROS:
        raise HTTPException(422, "Tipo de demanda inválido.")
    repo, service, _, _ = CADASTROS[tipo]
    pessoa_id = _pessoa_id(user)
    pedidos = [p for p in solicitacoes.listar(tipo=tipo) if not p.get('hierarquizacao_codigo')]
    por_codigo = {}
    for pedido in pedidos:
        por_codigo.setdefault(pedido['demanda_codigo'], []).append(pedido)
    rows = [row for codigo in por_codigo if (row := repo.get_by_codigo(codigo))
            and _visivel(row, user, pessoa_id, por_codigo[codigo])]
    rows = resolver_nomes_registros(rows)
    return [{**service._row_to_response(row, incluir_auditoria=True, nomes_resolvidos=True).model_dump(),
             'solicitacoes': por_codigo[row['codigo']]} for row in rows]


@router.get("/demandas/{tipo}/{codigo}")
def obter_demanda_complementavel(tipo: str, codigo: str, user: SessionUser = Depends(require_operator)):
    row = _demanda_autorizada(tipo, codigo, user)
    return CADASTROS[tipo][1]._row_to_response(row, incluir_auditoria=True)


@router.patch("/demandas/{tipo}/{codigo}/cadastro")
def salvar_cadastro(tipo: str, codigo: str, body: dict = Body(...), user: SessionUser = Depends(require_operator)):
    _demanda_autorizada(tipo, codigo, user, "dados_cadastrais")
    _, _, schema, atualizar = CADASTROS[tipo]
    permitidos = set(schema.model_fields) - {"status"}
    if set(body) - permitidos:
        raise HTTPException(422, "Campo não permitido na complementação cadastral.")
    try:
        with atomic_connection() as conn:
            bloquear(conn, tipo, codigo)
            _exigir_solicitacao(tipo, codigo, 'dados_cadastrais')
            resultado = atualizar(codigo, schema.model_validate(body), usuario_id=user.id)
            solicitacoes.registrar_edicao(tipo, codigo, 'dados_cadastrais', user.id)
            return resultado
    except (ValidationError, DemandaValidationError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/demandas/{tipo}/{codigo}/geometria/conferir")
async def conferir_geometria_complementacao(tipo: str, codigo: str, file: UploadFile = File(...),
                                           user: SessionUser = Depends(require_operator)):
    _demanda_autorizada(tipo, codigo, user, "geometria")
    from api.routers.geometria import conferir_geometria
    return await conferir_geometria(tipo, codigo, file, user)


@router.post("/demandas/{tipo}/{codigo}/geometria/substituir")
async def substituir_geometria_complementacao(tipo: str, codigo: str, confirmacao: str = Form(...),
                                             file: UploadFile = File(...), user: SessionUser = Depends(require_operator)):
    _demanda_autorizada(tipo, codigo, user, "geometria")
    from api.routers.geometria import substituir_geometria
    return await substituir_geometria(tipo, codigo, confirmacao, file, user)


@router.get("/objetos")
def listar_objetos(user: SessionUser = Depends(require_operator)) -> list[dict[str, Any]]:
    itens: list[dict[str, Any]] = []
    pessoa_id = _pessoa_id(user)
    cadastros = _cadastros()
    dominios = dominio_repository.list_atributos_objeto()
    pedidos = [p for p in solicitacoes.listar() if 'atributos_objeto' in p['categorias']]
    por_hierarquia = {}
    for pedido in pedidos:
        por_hierarquia.setdefault(pedido['hierarquizacao_codigo'], {}).setdefault(pedido['demanda_codigo'], []).append(pedido)
    for row in hierarquizacao_repository.list_all():
        if row.get("status") in {"arquivada", "homologada"}:
            continue
        colunas = colunas_da_hierarquizacao(row)
        por_objeto = por_hierarquia.get(row["codigo"], {})
        for obj in (row.get('dados_hierarquizacao') or {}).get('objetos', []):
            objeto = deepcopy(obj)
            cab = objeto.get('cabecalho_objeto') or {}
            cadastro = cadastros.get(str(cab.get("codigo")))
            if not cadastro or not _acesso(cab, user, pessoa_id, cadastros):
                continue
            atualizar_cadastrais(cab, cadastro)
            if _disponivel(row, cab, cadastro, por_objeto, dominios, colunas):
                item = _item(row, objeto, pode_editar=True, dominios=dominios, colunas=colunas)
                item['solicitacoes'] = por_objeto.get(cab["codigo"], [])
                itens.append(item)
    return itens


def _disponivel(row: dict, cab: dict, cadastro: dict, solicitados, dominios: list[dict],
                colunas: list[dict] | None = None) -> bool:
    if row.get("status") in {"arquivada", "homologada"}:
        return False
    if cadastro.get("status") not in {STATUS_EM_HIERARQUIZACAO, STATUS_HIERARQUIZACAO_COMPLEMENTACAO}:
        return False
    if cab.get("codigo") in solicitados:
        return True
    estado = cab.get("complementacao_atributos") or {}
    return bool(pendencias(cab, colunas if colunas is not None else colunas_da_hierarquizacao(row), dominios)) or estado.get("concluida") is False


def _tabela(row: dict[str, Any], user: SessionUser, pessoa_id: str | None,
            cadastros: dict[str, dict[str, Any]], dominios: list[dict[str, Any]],
            demanda_codigo: str | None = None, *, incluir_concluidas: bool = False) -> dict[str, Any]:
    objetos = []
    colunas = colunas_da_hierarquizacao(row, estrito=True)
    solicitados = {p['demanda_codigo'] for p in solicitacoes.listar(hierarquizacao=row['codigo'])
                   if 'atributos_objeto' in p['categorias']}
    for original in (row.get("dados_hierarquizacao") or {}).get("objetos", []):
        cab = original.get("cabecalho_objeto") or {}
        if (not _acesso(cab, user, pessoa_id, cadastros)
                or (demanda_codigo is not None and cab.get("codigo") != demanda_codigo)):
            continue
        objeto = deepcopy(original)
        cab = objeto["cabecalho_objeto"]
        cadastro = cadastros[str(cab["codigo"])]
        atualizar_cadastrais(cab, cadastro)
        if not incluir_concluidas and not _disponivel(row, cab, cadastro, solicitados, dominios, colunas):
            continue
        objetos.append(objeto)
    if not objetos:
        raise HTTPException(403, "Nenhuma demanda desta hierarquização está disponível para este usuário.")
    return {
        "codigo": row["codigo"], "nome": row.get("nome"), "criado_em": row.get("criado_em"),
        "tipo_demanda_id": row.get("tipo_demanda_id"), "pode_editar": True,
        "dados_hierarquizacao": {"objetos": objetos},
        "colunas": colunas,
        "dominios": dominios,
    }


def _validar_valor(coluna: dict[str, Any], valor: Any, *, cadastral: bool = False,
                   tipo: str = "") -> Any:
    codigo = coluna.get("codigo") or coluna.get("id")
    if vazio(valor):
        if cadastral and not coluna.get("permite_nao_informado", True):
            raise HTTPException(422, f"O atributo {codigo} não permite valor não informado.")
        return None
    tipo_dado = coluna.get("tipo_dado") if cadastral else coluna.get("tipo")
    if tipo_dado in {"numerico", "inteiro", "monetario"}:
        if (isinstance(valor, bool) or not isinstance(valor, (int, float))
                or (isinstance(valor, float) and not isfinite(valor))):
            raise HTTPException(422, f"Informe um número finito para {codigo}.")
        inteiro = tipo_dado == "inteiro" or coluna.get("formato") == "inteiro"
        if inteiro and valor != int(valor):
            raise HTTPException(422, f"Informe um número inteiro para {codigo}.")
        regras = coluna.get("regras_validacao") or {}
        minimo = regras.get("minimo")
        maximo = regras.get("maximo")
        if cadastral:
            maximo = min(maximo if maximo is not None else float("inf"),
                         2147483647 if inteiro else Decimal("9999999999999999.99"))
        if (minimo is not None and valor < minimo) or (maximo is not None and valor > maximo):
            raise HTTPException(422, f"Valor fora do intervalo permitido para {codigo}.")
        return int(valor) if inteiro else valor
    if tipo_dado == "booleano":
        if not isinstance(valor, bool):
            raise HTTPException(422, f"Informe Sim ou Não para {codigo}.")
        return valor
    if not cadastral and tipo_dado in {"categorico", "ordinal"}:
        mapeamento = coluna.get("mapeamento") or {}
        if not mapeamento:
            raise HTTPException(422, f"A escala de conversão de {codigo} não está configurada na matriz ou no Configurador da Fase 3.")
        if isinstance(valor, bool) or str(valor) not in mapeamento:
            raise HTTPException(422, f"Opção inválida para {codigo}.")
        return valor
    if not isinstance(valor, str):
        raise HTTPException(422, f"Informe um texto ou uma opção válida para {codigo}.")
    opcoes = coluna.get("dominio_valores") or (coluna.get("configuracao_por_tipo") or {}).get(tipo, {}).get("opcoes") or []
    permitidos = {opcao["rotulo"] for opcao in opcoes} if cadastral else set(coluna.get("mapeamento") or {})
    if permitidos and valor not in permitidos:
        raise HTTPException(422, f"Opção inválida para {codigo}.")
    return valor


@router.get("/hierarquizacoes/{codigo}")
def obter_tabela(codigo: str, user: SessionUser = Depends(require_operator),
                 demanda_codigo: str | None = None) -> dict[str, Any]:
    row = hierarquizacao_repository.get_by_codigo(codigo)
    if not row:
        raise HTTPException(404, "Hierarquização não encontrada.")
    return _tabela(row, user, _pessoa_id(user), _cadastros(), dominio_repository.list_atributos_objeto(), demanda_codigo)


@router.patch("/hierarquizacoes/{codigo}")
def salvar_tabela(codigo: str, valores: dict[str, dict[str, Any]] = Body(..., embed=True),
                  user: SessionUser = Depends(require_operator)) -> dict[str, Any]:
    if not valores or not any(valores.values()):
        raise HTTPException(422, "Nenhuma alteração de atributos foi informada.")
    pessoa_id = _pessoa_id(user)
    dominios = dominio_repository.list_atributos_objeto()
    with atomic_connection() as conn:
        row = hierarquizacao_repository.get_by_codigo(codigo, for_update=True)
        if not row:
            raise HTTPException(404, "Hierarquização não encontrada.")
        dados = deepcopy(row.get("dados_hierarquizacao") or {})
        objetos = {obj["cabecalho_objeto"]["codigo"]: obj for obj in dados.get("objetos", [])}
        colunas = {col["id"]: col for col in colunas_da_hierarquizacao(row, estrito=True)}
        cadastros = {}
        alteracoes = []
        for objeto_codigo in sorted(valores):
            if objeto_codigo not in objetos:
                raise HTTPException(403, "Demanda indisponível nesta hierarquização.")
            cab = objetos[objeto_codigo]["cabecalho_objeto"]
            tipo = str(cab.get("tipo_demanda") or "").lower()
            if tipo not in CADASTROS:
                raise HTTPException(422, "Tipo de demanda inválido nesta hierarquização.")
            tabela = "projeto" if tipo == "projeto" else tipo
            conn.execute(sql.SQL("SELECT codigo FROM demandas.{} WHERE codigo = %s FOR UPDATE").format(
                sql.Identifier(tabela)), (objeto_codigo,))
            cadastro = CADASTROS[tipo][0].get_by_codigo(objeto_codigo)
            if not cadastro or not _acesso(cab, user, pessoa_id, {objeto_codigo: cadastro}):
                raise HTTPException(403, "Este objeto não pertence ao usuário conectado.")
            pedidos = solicitacoes.listar(tipo=tipo, codigo=objeto_codigo, hierarquizacao=codigo)
            atual = deepcopy(cab)
            atualizar_cadastrais(atual, cadastro)
            if not _disponivel(row, atual, cadastro, {p["demanda_codigo"] for p in pedidos}, dominios, list(colunas.values())):
                raise HTTPException(403, "Esta demanda não está disponível para complementação de atributos.")
            cadastros[objeto_codigo] = cadastro
            dominios_tipo = {item["codigo"]: item for item in dominios
                             if item["codigo"] in ATRIBUTOS_CADASTRAIS and tipo in item["tipos_objeto"]}
            nativos, dinamicos = {}, {}
            for atributo, valor in valores[objeto_codigo].items():
                if atributo.startswith("cadastro:"):
                    chave = atributo.removeprefix("cadastro:")
                    if chave not in dominios_tipo:
                        raise HTTPException(422, f"Atributo cadastral não permitido: {atributo}")
                    nativos[chave] = _validar_valor(dominios_tipo[chave], valor, cadastral=True, tipo=tipo)
                else:
                    if atributo not in colunas:
                        raise HTTPException(422, f"Atributo não pertence à matriz vigente: {atributo}")
                    if (atributo in VINCULOS_CADASTRAIS or
                            ((cab.get("atributos_fase3") or {}).get(atributo) or {}).get("origem") == "cadastro"):
                        raise HTTPException(422, f"Edite o atributo cadastral correspondente a {atributo}.")
                    dinamicos[atributo] = _validar_valor(colunas[atributo], valor)
            alteracoes.append((objeto_codigo, cab, tipo, nativos, dinamicos))

        for objeto_codigo, cab, tipo, nativos, dinamicos in alteracoes:
            cadastrais = mesclar_atributos_nativos(cadastros[objeto_codigo])
            if nativos:
                _, _, schema, atualizar = CADASTROS[tipo]
                cadastrais.update(nativos)
                try:
                    atualizado = atualizar(objeto_codigo, schema.model_validate(
                        {"atributos_cadastrais": cadastrais}), usuario_id=user.id)
                except (ValidationError, DemandaValidationError) as exc:
                    raise HTTPException(422, str(exc)) from exc
                cadastrais = atualizado.atributos_cadastrais
            atributos = cab.get("atributos") or {}
            cab["atributos"] = atributos
            atributos["atributos_cadastrais"] = cadastrais
            for chave in ATRIBUTOS_CADASTRAIS:
                atributos[chave] = cadastrais.get(chave)
            slots = cab.get("atributos_fase3") or {}
            cab["atributos_fase3"] = slots
            for atributo, valor in dinamicos.items():
                slot = slots.setdefault(atributo, {"peso": None})
                slot.update({"valor_bruto": valor, "valor": valor, "valor_rescalonado": None,
                             "origem": "complementacao", "preenchido_por": user.id})
            atualizar_cadastrais(cab, {"atributos_cadastrais": cadastrais})
            _sincronizar_complementacao(conn, codigo, cab, list(colunas.values()), dominios, user)
        remover_resultados_fase3(dados)
        hierarquizacao_repository.update(codigo, {
            "dados_hierarquizacao": dados,
            "relatorio_fase3": {},
            "relatorio_consolidado": {},
            "ranking": [],
        })
        for objeto_codigo, cab, tipo, nativos, dinamicos in alteracoes:
            solicitacoes.registrar_edicao(tipo, objeto_codigo, 'atributos_objeto', user.id, codigo)
    return _tabela({**row, "dados_hierarquizacao": dados}, user, pessoa_id, _cadastros(),
                   dominios, incluir_concluidas=True)


def _sincronizar_complementacao(conn, codigo: str, cab: dict, colunas: list[dict],
                                dominios: list[dict], user: SessionUser) -> str:
    tipo, demanda_codigo = cab["tipo_demanda"], cab["codigo"]
    faltantes = pendencias(cab, colunas, dominios)
    valores = mesclar_atributos_nativos(cab.get("atributos") or {})
    if not faltantes:
        for dominio in dominios:
            if dominio["codigo"] in ATRIBUTOS_CADASTRAIS and tipo in dominio["tipos_objeto"]:
                _validar_valor(dominio, valores.get(dominio["codigo"]), cadastral=True, tipo=tipo)
        for coluna in colunas:
            if coluna["id"] not in VINCULOS_CADASTRAIS:
                _validar_valor(coluna, valor_dinamico(cab, coluna["id"]))
        for pedido in solicitacoes.listar(tipo=tipo, codigo=demanda_codigo, hierarquizacao=codigo):
            if "atributos_objeto" in pedido["categorias"]:
                solicitacoes.registrar_edicao(tipo, demanda_codigo, "atributos_objeto", user.id, codigo)
                solicitacoes.atender(pedido["id"], user.id)
    outras_pendencias = False
    if not faltantes:
        for outra in hierarquizacao_repository.list_all():
            if outra["codigo"] == codigo or outra.get("status") in {"arquivada", "homologada"}:
                continue
            for objeto in (outra.get("dados_hierarquizacao") or {}).get("objetos", []):
                outro_cab = deepcopy(objeto.get("cabecalho_objeto") or {})
                if outro_cab.get("codigo") == demanda_codigo:
                    atualizar_cadastrais(outro_cab, {"atributos_cadastrais": valores})
                    if pendencias(outro_cab, colunas_da_hierarquizacao(outra), dominios):
                        outras_pendencias = True
        outras_pendencias = outras_pendencias or any(
            p.get("hierarquizacao_codigo") not in {None, codigo} and "atributos_objeto" in p["categorias"]
            for p in solicitacoes.listar(tipo=tipo, codigo=demanda_codigo)
        )
    destino = STATUS_HIERARQUIZACAO_COMPLEMENTACAO if faltantes or outras_pendencias else STATUS_EM_HIERARQUIZACAO
    cab["status"] = destino
    cab["complementacao_atributos"] = {
        "pendencias": faltantes, "concluida": not faltantes, "automatica": True,
        "verificada_em": datetime.now(timezone.utc).isoformat(),
        **({"concluida_por": str(user.id)} if not faltantes else {}),
    }
    conn.execute(sql.SQL("UPDATE demandas.{} SET status=%s, atualizado_por=%s WHERE codigo=%s").format(
        sql.Identifier(tipo)), (destino, user.id, demanda_codigo))
    return destino


@router.post("/hierarquizacoes/{codigo}/solicitar")
def solicitar_atributos(codigo: str, descricao: str = Body(..., embed=True, min_length=1, max_length=5000),
                       user: SessionUser = Depends(require_analyst)) -> dict:
    return solicitar_hierarquizacao(codigo, descricao=descricao, user=user)


@router.post("/hierarquizacoes/{codigo}/demandas/{demanda_codigo}/concluir")
def concluir_atributos(codigo: str, demanda_codigo: str,
                      user: SessionUser = Depends(require_operator)) -> dict:
    pessoa_id = _pessoa_id(user)
    dominios = dominio_repository.list_atributos_objeto()
    with atomic_connection() as conn:
        row = hierarquizacao_repository.get_by_codigo(codigo, for_update=True)
        if not row:
            raise HTTPException(404, "Hierarquização não encontrada.")
        dados = deepcopy(row.get("dados_hierarquizacao") or {})
        cab = next((o["cabecalho_objeto"] for o in dados.get("objetos", [])
                    if o.get("cabecalho_objeto", {}).get("codigo") == demanda_codigo), None)
        if not cab or cab.get("tipo_demanda") not in CADASTROS:
            raise HTTPException(403, "Demanda indisponível nesta hierarquização.")
        tipo = cab["tipo_demanda"]
        bloquear(conn, tipo, demanda_codigo)
        cadastro = CADASTROS[tipo][0].get_by_codigo(demanda_codigo)
        if not cadastro or not _acesso(cab, user, pessoa_id, {demanda_codigo: cadastro}):
            raise HTTPException(403, "Esta demanda não pertence ao usuário conectado.")
        atualizar_cadastrais(cab, cadastro)
        pedidos = [p for p in solicitacoes.listar(tipo=tipo, codigo=demanda_codigo, hierarquizacao=codigo)
                   if "atributos_objeto" in p["categorias"]]
        if not _disponivel(row, cab, cadastro, {p["demanda_codigo"] for p in pedidos}, dominios):
            raise HTTPException(409, "Não há complementação de atributos aberta para esta demanda.")
        colunas = colunas_da_hierarquizacao(row)
        faltantes = pendencias(cab, colunas, dominios)
        if faltantes:
            raise HTTPException(422, "Preencha os atributos obrigatórios antes de concluir: " + ", ".join(faltantes))
        destino = _sincronizar_complementacao(conn, codigo, cab, colunas, dominios, user)
        hierarquizacao_repository.update(codigo, {"dados_hierarquizacao": dados})
    return {
        "demanda_codigo": demanda_codigo, "status": destino,
        "mensagem": (
            "Complementação concluída. A demanda retornou a Em análise multicritério."
            if destino == STATUS_EM_HIERARQUIZACAO else
            "Complementação concluída nesta hierarquização. Ainda há pendências em outra rodada."
        ),
    }


@router.get("/{hierarquizacao_codigo}/{objeto_codigo}")
def obter_complementacao(hierarquizacao_codigo: str, objeto_codigo: str,
                               user: SessionUser = Depends(require_operator)) -> dict[str, Any]:
    row = hierarquizacao_repository.get_by_codigo(hierarquizacao_codigo)
    if not row:
        raise HTTPException(404, "Hierarquizacao nao encontrada.")
    pessoa_id = _pessoa_id(user)
    cadastros = _cadastros()
    for obj in (row.get("dados_hierarquizacao") or {}).get("objetos", []):
        cab = obj.get("cabecalho_objeto") or {}
        if cab.get("codigo") == objeto_codigo:
            if not _acesso(cab, user, pessoa_id, cadastros):
                raise HTTPException(403, "Você não tem acesso a esta complementação.")
            tabela = _tabela(row, user, pessoa_id, cadastros, dominio_repository.list_atributos_objeto(), objeto_codigo)
            item = _item(row, tabela["dados_hierarquizacao"]["objetos"][0], pode_editar=True,
                         dominios=tabela["dominios"])
            if not _pode_listar(item, user):
                raise HTTPException(403, "Você não tem acesso a esta complementação.")
            return item
    raise HTTPException(404, "Objeto nao encontrado nesta hierarquizacao.")


@router.patch("/{hierarquizacao_codigo}/{objeto_codigo}")
def salvar_complementacao(hierarquizacao_codigo: str, objeto_codigo: str,
                                valores: dict[str, Any] = Body(..., embed=True),
                                user: SessionUser = Depends(require_operator)) -> dict[str, Any]:
    tabela = salvar_tabela(hierarquizacao_codigo, {objeto_codigo: valores}, user)
    objeto = next(obj for obj in tabela["dados_hierarquizacao"]["objetos"]
                  if obj["cabecalho_objeto"]["codigo"] == objeto_codigo)
    return _item({"codigo": hierarquizacao_codigo, **tabela}, objeto, pode_editar=True,
                 dominios=tabela["dominios"], colunas=tabela["colunas"])
