"""Regras de negócio — planos (nível 1)."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from api.codigos_demanda import gerar_codigo_plano, gerar_codigo_unico
from api.constants import CODIGOS_SENTINELA_HIERARQUIA
from api.constants import STATUS_INICIAL_DEMANDA, STATUS_PRE_APROVACAO, STATUS_PRE_REPROVACAO
from api.services.campos_demanda import apenas_alteracoes
from api.services.autoria_demanda import resolver_autor
from api.services.status_transicoes import status_inicial_sei
from api.exceptions import DemandaNotFoundError, DemandaValidationError
from api.repositories import demanda_repository, dominio_repository, plano_repository, programa_repository
from api.schemas.demanda import RepresentanteSchema
from api.schemas.plano import PlanoCreateSchema, PlanoResponseSchema, PlanoUpdateSchema
from api.services.campos_demanda import (
    extrair_atributos_nativos,
    mesclar_atributos_nativos,
    normalizar_plano,
    resolver_nomes_registros,
)
from api.services.demanda_service import geometria_desenhada_geojson
from api.services.patch_helpers import apply_instituicao, apply_representante, resolve_representante
from api.services.reprovacao import validar_reprovacao
from api.services.status_transicoes import validar_transicao_status


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value)


def _parse_uuid(value: str, field: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError) as exc:
        raise DemandaValidationError(f"{field} inválido (UUID esperado).", field=field) from exc


def _representante_from_row(row: dict[str, Any]) -> RepresentanteSchema | None:
    if not row.get("sigma_pessoa_id") and not row.get("representante_nome"):
        return None
    return RepresentanteSchema(
        pessoa_id=str(row["sigma_pessoa_id"]) if row.get("sigma_pessoa_id") else None,
        instituicao_id=str(row["representante_instituicao_id"]) if row.get("representante_instituicao_id") else None,
        nome=row.get("representante_nome_completo") or row.get("representante_nome") or "",
        email=row.get("representante_email"),
        telefone=row.get("representante_telefone"),
    )


def _row_to_response(
    row: dict[str, Any], *, incluir_auditoria: bool = False, nomes_resolvidos: bool = False
) -> PlanoResponseSchema:
    if incluir_auditoria and not nomes_resolvidos:
        row = resolver_nomes_registros([row])[0]
    valor = row.get("valor_global")
    rep = _representante_from_row(row)
    return PlanoResponseSchema(
        id=row["codigo"],
        status=row["status"],
        ativo=row.get("ativo", True),
        abrangencia=row.get("abrangencia") or "multisetorial",
        plano_geral_codigo=row.get("plano_geral_codigo"),
        plano_geral_nome=row.get("plano_geral_nome"),
        responsaveis=list(row.get("responsaveis") or []),
        criadoEm=_iso(row.get("criado_em")) or "",
        atualizadoEm=_iso(row.get("atualizado_em")),
        criado_por=str(row["criado_por"]) if incluir_auditoria and row.get("criado_por") else None,
        criadoPorNome=row.get("criado_por_nome") if incluir_auditoria else None,
        atualizado_por=str(row["atualizado_por"]) if incluir_auditoria and row.get("atualizado_por") else None,
        atualizadoPorNome=row.get("atualizado_por_nome") if incluir_auditoria else None,
        aprovadoEm=_iso(row.get("aprovado_em")),
        aprovado_por=str(row["aprovado_por"]) if incluir_auditoria and row.get("aprovado_por") else None,
        aprovadoPorNome=row.get("aprovado_por_nome") if incluir_auditoria else None,
        reprovadoEm=_iso(row.get("reprovado_em")),
        reprovado_por=str(row["reprovado_por"]) if incluir_auditoria and row.get("reprovado_por") else None,
        reprovadoPorNome=row.get("reprovado_por_nome") if incluir_auditoria else None,
        motivo_reprovacao=row.get("motivo_reprovacao"),
        diretoria_id=row["diretoria_id"],
        nome=row["nome"],
        origem_sei_processo=row.get("origem_sei_processo"),
        descricao=row.get("descricao"),
        objetivo_estrategico=row.get("objetivo_estrategico"),
        responsavel=row.get("responsavel"),
        instituicao_id=str(row["sigma_instituicao_id"]) if row.get("sigma_instituicao_id") else None,
        instituicao_label=row.get("instituicao_nome"),
        instituicao_cnpj=row.get("instituicao_cnpj"),
        instituicao_razao_social=row.get("instituicao_razao_social"),
        instituicao_nome_fantasia=row.get("instituicao_nome_fantasia"),
        pessoa_id=str(row["sigma_pessoa_id"]) if row.get("sigma_pessoa_id") else None,
        representante=rep,
        vigencia_inicio=_iso(row.get("vigencia_inicio")),
        vigencia_fim=_iso(row.get("vigencia_fim")),
        valor_global=float(valor) if valor is not None else None,
        unidades_espaciais=list(row.get("unidades_espaciais") or []),
        dados_origem=row.get("dados_origem"),
        atributos_cadastrais=mesclar_atributos_nativos(row),
    )


def _resolve_instituicao_id(payload: PlanoCreateSchema) -> str:
    if not payload.instituicao_id:
        raise DemandaValidationError("Instituição interessada é obrigatória.", field="instituicao_id")
    return _parse_uuid(str(payload.instituicao_id), "instituicao_id")


def criar_plano(
    payload: PlanoCreateSchema,
    *,
    usuario_id: str,
    origem: str = "",
    arquivo_geometria: dict[str, Any] | None = None,
) -> PlanoResponseSchema:
    """``origem="SEI"`` marca o código gerado (``I-PLA-SEI-XXXXXXXX``) quando a
    criação vem da integração com o SEI-SP. Vazio por padrão.

    ``arquivo_geometria`` é o arquivo vetorial original quando a geometria veio
    de upload; vai para o histórico de geometrias na mesma transação."""
    autor_id = resolver_autor(usuario_id, origem)
    status_sei = status_inicial_sei() if origem.upper() == "SEI" else None
    codigo = gerar_codigo_unico(
        lambda: gerar_codigo_plano(origem=origem), plano_repository.get_by_codigo
    )
    pessoa_id, representante_instituicao_id = resolve_representante(payload)
    instituicao_id = _resolve_instituicao_id(payload)
    if not (payload.representante.nome or "").strip():
        raise DemandaValidationError("Nome do representante legal é obrigatório.", field="representante.nome")
    plano_geral_id = _resolve_plano_geral(payload)
    responsaveis = _responsaveis(payload.responsaveis)
    row = {
        "codigo": codigo,
        "abrangencia": payload.abrangencia,
        "plano_geral_id": plano_geral_id,
        "diretoria_id": payload.diretoria_id,
        "nome": payload.nome.strip(),
        "origem_sei_processo": (payload.origem_sei_processo or "").strip() or None,
        "descricao": payload.descricao.strip(),
        "objetivo_estrategico": payload.objetivo_estrategico,
        "responsavel": _texto_responsavel(payload.responsavel, responsaveis),
        "sigma_instituicao_id": instituicao_id,
        "instituicao_nome": payload.instituicao_label,
        "instituicao_razao_social": payload.instituicao_razao_social,
        "instituicao_nome_fantasia": payload.instituicao_nome_fantasia,
        "instituicao_cnpj": payload.instituicao_cnpj,
        "sigma_pessoa_id": pessoa_id,
        "representante_instituicao_id": representante_instituicao_id,
        "representante_nome": (payload.representante.nome or "").strip(),
        "representante_email": payload.representante.email,
        "representante_telefone": payload.representante.telefone,
        "vigencia_inicio": payload.vigencia_inicio or None,
        "vigencia_fim": payload.vigencia_fim or None,
        "valor_global": payload.valor_global,
        "dados_origem": payload.dados_origem,
        "atributos_cadastrais": payload.atributos_cadastrais,
        "status": status_sei or STATUS_INICIAL_DEMANDA,
    }
    normalizar_plano(row, pessoa_id=pessoa_id, usuario_id=usuario_id)
    row["criado_por"] = autor_id
    row["atualizado_por"] = autor_id
    inserted = plano_repository.insert(
        row,
        payload.unidades_espaciais,
        geometria_geojson=geometria_desenhada_geojson(payload.geometria),
        arquivo_geometria=arquivo_geometria,
        responsaveis=responsaveis,
    )
    return _row_to_response(inserted, incluir_auditoria=True)


def _resolve_plano_geral(payload: PlanoCreateSchema) -> str | None:
    """Plano setorial exige um plano geral multisetorial ativo; o geral não tem."""
    geral = (payload.plano_geral_codigo or "").strip()
    if payload.abrangencia == "multisetorial":
        if geral:
            raise DemandaValidationError("Plano multisetorial não tem plano geral.", field="plano_geral_codigo")
        return None
    if not geral:
        raise DemandaValidationError("Selecione o plano geral do plano setorial.", field="plano_geral_codigo")
    if geral in CODIGOS_SENTINELA_HIERARQUIA:
        raise DemandaValidationError("«Outros planos» não é plano geral.", field="plano_geral_codigo")
    plano_geral_id = plano_repository.plano_geral_id(geral)
    if not plano_geral_id:
        raise DemandaValidationError(f"Plano geral não encontrado, inativo ou setorial: {geral}.",
                                     field="plano_geral_codigo")
    return str(plano_geral_id)


def _responsaveis(itens) -> list[dict[str, Any]]:
    vistos, saida = set(), []
    for item in itens or []:
        inst = _parse_uuid(str(item.instituicao_id), "responsaveis")
        if inst in vistos:
            continue
        vistos.add(inst)
        saida.append({"instituicao_id": inst, "instituicao_label": (item.instituicao_label or "").strip(),
                      "instituicao_cnpj": (item.instituicao_cnpj or "").strip()})
    return saida


def _texto_responsavel(texto: str | None, responsaveis: list[dict[str, Any]]) -> str | None:
    """plano.responsavel guarda os nomes das instituições responsáveis, quando informadas."""
    nomes = [r["instituicao_label"] for r in responsaveis if r["instituicao_label"]]
    return "; ".join(nomes) if nomes else texto


def listar_planos(*, incluir_auditoria: bool = False) -> list[PlanoResponseSchema]:
    rows = plano_repository.list_all()
    if incluir_auditoria:
        rows = resolver_nomes_registros(rows)
    return [
        _row_to_response(row, incluir_auditoria=incluir_auditoria, nomes_resolvidos=incluir_auditoria)
        for row in rows
    ]


def obter_plano(codigo: str, *, incluir_auditoria: bool = False) -> PlanoResponseSchema:
    row = plano_repository.get_by_codigo(codigo)
    if not row:
        raise DemandaNotFoundError(codigo)
    return _row_to_response(row, incluir_auditoria=incluir_auditoria)


def aprovar_plano(codigo: str, *, motivo: str | None = None,
                  aprovado_por: str | None = None) -> PlanoResponseSchema:
    row = plano_repository.get_by_codigo(codigo)
    if not row:
        raise DemandaNotFoundError(codigo)
    if row["status"] not in STATUS_PRE_APROVACAO:
        raise DemandaValidationError(
            f"Plano em status '{row['status']}' não pode ser aprovado.",
            field="status",
        )
    updated = plano_repository.aprovar(codigo, aprovado_por=aprovado_por, motivo=motivo)
    if not updated:
        raise DemandaValidationError(
            f"Plano {codigo} não pôde ser aprovado (status alterado).", field="status"
        )
    return _row_to_response(updated, incluir_auditoria=True)


def reprovar_plano(
    codigo: str,
    *,
    justificativa: str,
    reprovado_por: str | None = None,
) -> PlanoResponseSchema:
    row = plano_repository.get_by_codigo(codigo)
    if not row:
        raise DemandaNotFoundError(codigo)
    if row["status"] not in STATUS_PRE_REPROVACAO:
        raise DemandaValidationError(
            f"Plano em status '{row['status']}' não pode ser reprovado.", field="status"
        )
    motivo, usuario_id = validar_reprovacao(justificativa, reprovado_por)
    updated = plano_repository.reprovar(
        codigo,
        reprovado_por=usuario_id,
        justificativa=motivo,
    )
    if not updated:
        raise DemandaValidationError(
            f"Plano {codigo} não pôde ser reprovado (status alterado).", field="status"
        )
    return _row_to_response(updated, incluir_auditoria=True)


def atualizar_plano(
    codigo: str, payload: PlanoUpdateSchema, *, usuario_id: str | None, status_livre_gestor: bool = False
) -> PlanoResponseSchema:
    if not plano_repository.get_by_codigo(codigo):
        raise DemandaNotFoundError(codigo)
    data = payload.model_dump(exclude_unset=True)
    if not data:
        return obter_plano(codigo, incluir_auditoria=True)

    if "status" in data:
        row = plano_repository.get_by_codigo(codigo)
        if not row:
            raise DemandaNotFoundError(codigo)
        valid = {r["codigo"] for r in dominio_repository.list_status_demanda()}
        if data["status"] not in valid:
            raise DemandaValidationError(f"Status inválido: {data['status']}.", field="status")
        from api.services.solicitacao_complementacao_service import validar_mudanca_status
        validar_mudanca_status('plano', codigo, row["status"], data["status"])
        if not status_livre_gestor:
            validar_transicao_status(de=row["status"], para=data["status"])

    apply_instituicao(data, data)
    apply_representante(data, data)
    for key in ("instituicao_id", "instituicao_label", "pessoa_id", "representante"):
        data.pop(key, None)
    extrair_atributos_nativos(data)
    existing = plano_repository.get_by_codigo(codigo)
    if not existing:
        raise DemandaNotFoundError(codigo)
    if "responsaveis" in data:
        responsaveis = _responsaveis(payload.responsaveis)
        data.pop("responsaveis")
        if [r["instituicao_id"] for r in responsaveis] != [r["instituicao_id"] for r in existing.get("responsaveis") or []]:
            plano_repository.substituir_responsaveis(codigo, responsaveis)
            data["responsavel"] = _texto_responsavel(existing.get("responsavel"), responsaveis)
            if not responsaveis:
                data.pop("responsavel")
    data = apenas_alteracoes(data, existing)
    if not data:
        return obter_plano(codigo, incluir_auditoria=True)
    data["atualizado_por"] = usuario_id

    row = plano_repository.update(codigo, data)
    if not row:
        raise DemandaNotFoundError(codigo)
    return _row_to_response(row, incluir_auditoria=True)


def excluir_plano(codigo: str) -> None:
    if codigo in CODIGOS_SENTINELA_HIERARQUIA:
        raise DemandaValidationError(
            f"Não é permitido excluir o registro sentinela «{codigo}».",
            field="codigo",
        )
    row = plano_repository.get_by_codigo(codigo)
    if not row:
        raise DemandaNotFoundError(codigo)

    if programa_repository.list_by_plano_id(row["id"]):
        raise DemandaValidationError(
            "Não é possível excluir o plano: existem programas vinculados. "
            "Remova ou reassocie os programas antes de excluir o plano.",
            field="codigo",
        )
    outros_id = programa_repository.outros_id_do_plano_id(row["id"])
    if outros_id and demanda_repository.list_codigos_by_programa_id(outros_id):
        raise DemandaValidationError(
            "Não é possível excluir o plano: existem projetos vinculados a ele. "
            "Remova ou reassocie os projetos antes de excluir o plano.",
            field="codigo",
        )

    if not plano_repository.delete_by_codigo(codigo):
        raise DemandaNotFoundError(codigo)
