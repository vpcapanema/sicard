"""Regras de negócio — programas (nível 2)."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from api.codigos_demanda import gerar_codigo_programa, gerar_codigo_unico
from api.constants import STATUS_INICIAL_DEMANDA, STATUS_PRE_APROVACAO, STATUS_PRE_REPROVACAO
from api.services.campos_demanda import apenas_alteracoes
from api.services.autoria_demanda import resolver_autor
from api.services.status_transicoes import status_inicial_sei
from api.exceptions import DemandaNotFoundError, DemandaValidationError
from api.repositories import demanda_repository, dominio_repository, programa_repository
from api.services.campos_demanda import (
    extrair_atributos_nativos,
    mesclar_atributos_nativos,
    normalizar_programa,
    resolver_nomes_registros,
)
from api.services.hierarquia_outros import is_programa_outros, resolve_plano_pai_id
from api.services.demanda_service import geometria_desenhada_geojson
from api.services.patch_helpers import apply_instituicao, apply_representante, resolve_representante
from api.services.reprovacao import validar_reprovacao
from api.services.status_transicoes import validar_transicao_status
from api.schemas.demanda import RepresentanteSchema
from api.schemas.programa import ProgramaCreateSchema, ProgramaResponseSchema, ProgramaUpdateSchema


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
) -> ProgramaResponseSchema:
    if incluir_auditoria and not nomes_resolvidos:
        row = resolver_nomes_registros([row])[0]
    valor = row.get("valor_global")
    rep = _representante_from_row(row)
    return ProgramaResponseSchema(
        id=row["codigo"],
        status=row["status"],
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
        plano_id=str(row["plano_id"]) if row.get("plano_id") else None,
        plano_codigo=row.get("plano_codigo"),
        plano_nome=row.get("plano_nome"),
        plano_abrangencia=row.get("plano_abrangencia"),
        plano_geral_codigo=row.get("plano_geral_codigo"),
        diretoria_id=row.get("diretoria_id"),
        nome=row["nome"],
        origem_sei_processo=row.get("origem_sei_processo"),
        descricao=row.get("descricao"),
        objetivo=row.get("objetivo"),
        publico_alvo=row.get("publico_alvo"),
        orgao_responsavel=row.get("orgao_responsavel"),
        justificativa=row.get("justificativa"),
        valor_global=float(valor) if valor is not None else None,
        vinculo_institucional=bool(row.get("vinculo_institucional")),
        vinculo_objeto_id=str(row["vinculo_objeto_id"]) if row.get("vinculo_objeto_id") else None,
        instituicao_id=str(row["sigma_instituicao_id"]) if row.get("sigma_instituicao_id") else None,
        instituicao_label=row.get("instituicao_nome"),
        instituicao_cnpj=row.get("instituicao_cnpj"),
        instituicao_razao_social=row.get("instituicao_razao_social"),
        instituicao_nome_fantasia=row.get("instituicao_nome_fantasia"),
        pessoa_id=str(row["sigma_pessoa_id"]) if row.get("sigma_pessoa_id") else None,
        representante=rep,
        unidades_espaciais=list(row.get("unidades_espaciais") or []),
        dados_origem=row.get("dados_origem"),
        atributos_cadastrais=mesclar_atributos_nativos(row),
    )


def _resolve_instituicao_id(payload: ProgramaCreateSchema) -> str:
    if not payload.instituicao_id:
        raise DemandaValidationError("Instituição interessada é obrigatória.", field="instituicao_id")
    return _parse_uuid(str(payload.instituicao_id), "instituicao_id")


def criar_programa(
    payload: ProgramaCreateSchema,
    *,
    usuario_id: str,
    origem: str = "",
    arquivo_geometria: dict[str, Any] | None = None,
) -> ProgramaResponseSchema:
    """``origem="SEI"`` marca o código gerado (``I-PRO-SEI-XXXXXXXX``) quando a
    criação vem da integração com o SEI-SP. Vazio por padrão."""
    autor_id = resolver_autor(usuario_id, origem)
    status_sei = status_inicial_sei() if origem.upper() == "SEI" else None
    plano_codigo = (payload.plano_codigo or "").strip()
    if payload.vinculo_institucional and not plano_codigo:
        raise DemandaValidationError(
            "Selecione o plano ou indique que não há vínculo institucional.",
            field="plano_codigo",
        )
    plano_id = resolve_plano_pai_id(
        plano_codigo=plano_codigo,
        vinculo_institucional=bool(payload.vinculo_institucional),
    )
    codigo = gerar_codigo_unico(
        lambda: gerar_codigo_programa(origem=origem), programa_repository.get_by_codigo
    )
    pessoa_id, representante_instituicao_id = resolve_representante(payload)
    instituicao_id = _resolve_instituicao_id(payload)
    if not (payload.representante.nome or "").strip():
        raise DemandaValidationError("Nome do representante legal é obrigatório.", field="representante.nome")
    row = {
        "codigo": codigo,
        "plano_id": plano_id,
        "nome": payload.nome.strip(),
        "origem_sei_processo": (payload.origem_sei_processo or "").strip() or None,
        "descricao": payload.descricao.strip(),
        "objetivo": payload.objetivo,
        "publico_alvo": payload.publico_alvo,
        "orgao_responsavel": payload.orgao_responsavel,
        "justificativa": payload.justificativa,
        "valor_global": payload.valor_global,
        "dados_origem": payload.dados_origem,
        "atributos_cadastrais": payload.atributos_cadastrais,
        "vinculo_institucional": bool(payload.vinculo_institucional),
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
        "status": status_sei or STATUS_INICIAL_DEMANDA,
    }
    normalizar_programa(row, pessoa_id=pessoa_id, usuario_id=usuario_id)
    row["criado_por"] = autor_id
    row["atualizado_por"] = autor_id
    inserted = programa_repository.insert(
        row,
        payload.unidades_espaciais,
        geometria_geojson=geometria_desenhada_geojson(payload.geometria),
        arquivo_geometria=arquivo_geometria,
    )
    return _row_to_response(inserted, incluir_auditoria=True)


def listar_programas(*, incluir_auditoria: bool = False) -> list[ProgramaResponseSchema]:
    # «Outros programas» é estrutura do sistema, não programa cadastrado.
    rows = [r for r in programa_repository.list_all() if not r.get("sentinela")]
    if incluir_auditoria:
        rows = resolver_nomes_registros(rows)
    return [
        _row_to_response(row, incluir_auditoria=incluir_auditoria, nomes_resolvidos=incluir_auditoria)
        for row in rows
    ]


def obter_programa(codigo: str, *, incluir_auditoria: bool = False) -> ProgramaResponseSchema:
    row = programa_repository.get_by_codigo(codigo)
    if not row:
        raise DemandaNotFoundError(codigo)
    return _row_to_response(row, incluir_auditoria=incluir_auditoria)


def aprovar_programa(codigo: str, *, motivo: str | None = None,
                     aprovado_por: str | None = None) -> ProgramaResponseSchema:
    row = programa_repository.get_by_codigo(codigo)
    if not row:
        raise DemandaNotFoundError(codigo)
    if row["status"] not in STATUS_PRE_APROVACAO:
        raise DemandaValidationError(
            f"Programa em status '{row['status']}' não pode ser aprovado.",
            field="status",
        )
    updated = programa_repository.aprovar(codigo, aprovado_por=aprovado_por, motivo=motivo)
    if not updated:
        raise DemandaValidationError(
            f"Programa {codigo} não pôde ser aprovado (status alterado).", field="status"
        )
    return _row_to_response(updated, incluir_auditoria=True)


def reprovar_programa(
    codigo: str,
    *,
    justificativa: str,
    reprovado_por: str | None = None,
) -> ProgramaResponseSchema:
    row = programa_repository.get_by_codigo(codigo)
    if not row:
        raise DemandaNotFoundError(codigo)
    if row["status"] not in STATUS_PRE_REPROVACAO:
        raise DemandaValidationError(
            f"Programa em status '{row['status']}' não pode ser reprovado.", field="status"
        )
    motivo, usuario_id = validar_reprovacao(justificativa, reprovado_por)
    updated = programa_repository.reprovar(
        codigo,
        reprovado_por=usuario_id,
        justificativa=motivo,
    )
    if not updated:
        raise DemandaValidationError(
            f"Programa {codigo} não pôde ser reprovado (status alterado).", field="status"
        )
    return _row_to_response(updated, incluir_auditoria=True)


def atualizar_programa(
    codigo: str, payload: ProgramaUpdateSchema, *, usuario_id: str | None, status_livre_gestor: bool = False
) -> ProgramaResponseSchema:
    if not programa_repository.get_by_codigo(codigo):
        raise DemandaNotFoundError(codigo)
    data = payload.model_dump(exclude_unset=True)
    if not data:
        return obter_programa(codigo, incluir_auditoria=True)

    if "status" in data:
        row = programa_repository.get_by_codigo(codigo)
        if not row:
            raise DemandaNotFoundError(codigo)
        valid = {r["codigo"] for r in dominio_repository.list_status_demanda()}
        if data["status"] not in valid:
            raise DemandaValidationError(f"Status inválido: {data['status']}.", field="status")
        from api.services.solicitacao_complementacao_service import validar_mudanca_status
        validar_mudanca_status('programa', codigo, row["status"], data["status"])
        if not status_livre_gestor:
            validar_transicao_status(de=row["status"], para=data["status"])

    existing = programa_repository.get_by_codigo(codigo)
    if not existing:
        raise DemandaNotFoundError(codigo)

    if "plano_codigo" in data:
        plano_id = resolve_plano_pai_id(
            plano_codigo=data.pop("plano_codigo"),
            vinculo_institucional=bool(existing.get("vinculo_institucional")),
        )
        data["plano_id"] = plano_id

    apply_instituicao(data, data)
    apply_representante(data, data)
    for key in ("instituicao_id", "instituicao_label", "pessoa_id", "representante"):
        data.pop(key, None)
    extrair_atributos_nativos(data)
    existing = programa_repository.get_by_codigo(codigo)
    if not existing:
        raise DemandaNotFoundError(codigo)
    data = apenas_alteracoes(data, existing)
    if not data:
        return obter_programa(codigo, incluir_auditoria=True)
    data["atualizado_por"] = usuario_id

    row = programa_repository.update(codigo, data)
    if not row:
        raise DemandaNotFoundError(codigo)
    return _row_to_response(row, incluir_auditoria=True)


def excluir_programa(codigo: str) -> None:
    if is_programa_outros(codigo):
        raise DemandaValidationError(
            f"Não é permitido excluir o registro sentinela «{codigo}».",
            field="codigo",
        )
    row = programa_repository.get_by_codigo(codigo)
    if not row:
        raise DemandaNotFoundError(codigo)

    if demanda_repository.list_codigos_by_programa_id(row["id"]):
        raise DemandaValidationError(
            "Não é possível excluir o programa: existem projetos vinculados. "
            "Remova ou reassocie os projetos antes de excluir o programa.",
            field="codigo",
        )

    if not programa_repository.delete_by_codigo(codigo):
        raise DemandaNotFoundError(codigo)
