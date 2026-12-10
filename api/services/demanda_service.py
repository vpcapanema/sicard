"""Regras de negócio — cadastro de demandas."""
from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

from psycopg import errors

from api.codigos_demanda import (
    gerar_codigo_projeto,
    gerar_codigo_unico,
    tipo_demandante_do_codigo,
)
from api.constants import CODIGO_PLANO_OUTROS, STATUS_INICIAL_DEMANDA, STATUS_PRE_REPROVACAO
from api.services.campos_demanda import apenas_alteracoes
from api.services.autoria_demanda import resolver_autor
from api.services.status_transicoes import status_inicial_sei
from api.exceptions import DemandaNotFoundError, DemandaValidationError
from api.repositories import demanda_repository, dominio_repository, plano_repository
from api.services.campos_demanda import (
    extrair_atributos_nativos,
    mesclar_atributos_nativos,
    normalizar_projeto,
    resolver_nomes_registros,
)
from api.services.hierarquia_outros import resolve_plano_pai_id, resolve_programa_pai_id
from api.services.patch_helpers import apply_instituicao, apply_representante, resolve_representante
from api.services.reprovacao import validar_reprovacao
from api.schemas.demanda import DemandaCreateSchema, DemandaResponseSchema, DemandaUpdateSchema, GeometriaSchema, RepresentanteSchema
_ALLOWED_GEOM = frozenset({"Point", "LineString", "Polygon", "MultiPoint", "MultiLineString", "MultiPolygon"})


def _parse_uuid(value: str, field: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError) as exc:
        raise DemandaValidationError(f"{field} inválido (UUID esperado).", field=field) from exc


def _iso_date(value: Any) -> str | None:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _geometria_to_geojson_str(geometria: dict[str, Any] | None) -> tuple[str | None, str | None]:
    if not geometria:
        return None, None
    tipo = geometria.get("tipo") or geometria.get("type")
    coords = geometria.get("coordinates")
    if not tipo or coords is None:
        raise DemandaValidationError("Geometria incompleta.", field="geometria")
    if tipo not in _ALLOWED_GEOM:
        raise DemandaValidationError(f"Tipo de geometria não suportado: {tipo}.", field="geometria")
    from api.services.normalizacao_demanda import normalizar
    geometry = normalizar({"type": tipo, "coordinates": coords}, crs_saida=4326)
    return geometry['type'], json.dumps(geometry)


def geometria_desenhada_geojson(geometria: Any) -> str | None:
    """GeoJSON validado de uma geometria opcional do payload (plano/programa/projeto)."""
    if geometria is None:
        return None
    dados = geometria.model_dump() if hasattr(geometria, "model_dump") else geometria
    return _geometria_to_geojson_str(dados)[1]


def _row_to_response(
    row: dict[str, Any], *, incluir_auditoria: bool = False, nomes_resolvidos: bool = False
) -> DemandaResponseSchema:
    if incluir_auditoria and not nomes_resolvidos:
        row = resolver_nomes_registros([row])[0]
    geometria = None
    raw_geo = row.get("geometria_geojson")
    if raw_geo:
        if isinstance(raw_geo, str):
            raw_geo = json.loads(raw_geo)
        geometria = GeometriaSchema(tipo=raw_geo.get("type"), coordinates=raw_geo.get("coordinates"))

    criado = row["criado_em"]
    if isinstance(criado, datetime):
        criado_em = criado.isoformat()
    else:
        criado_em = str(criado)

    return DemandaResponseSchema(
        id=row["codigo"],
        tipo_demandante=tipo_demandante_do_codigo(row["codigo"]),
        status=row["status"],
        criadoEm=criado_em,
        atualizadoEm=_iso_date(row.get("atualizado_em")),
        criado_por=str(row["criado_por"]) if incluir_auditoria and row.get("criado_por") else None,
        criadoPorNome=row.get("criado_por_nome") if incluir_auditoria else None,
        atualizado_por=str(row["atualizado_por"]) if incluir_auditoria and row.get("atualizado_por") else None,
        atualizadoPorNome=row.get("atualizado_por_nome") if incluir_auditoria else None,
        aprovadoEm=_iso_date(row.get("aprovado_em")),
        aprovado_por=str(row["aprovado_por"]) if incluir_auditoria and row.get("aprovado_por") else None,
        aprovadoPorNome=row.get("aprovado_por_nome") if incluir_auditoria else None,
        reprovadoEm=_iso_date(row.get("reprovado_em")),
        reprovado_por=str(row["reprovado_por"]) if incluir_auditoria and row.get("reprovado_por") else None,
        reprovadoPorNome=row.get("reprovado_por_nome") if incluir_auditoria else None,
        motivo_reprovacao=row.get("motivo_reprovacao"),
        instituicao_id=str(row["sigma_instituicao_id"]),
        instituicao_label=row.get("instituicao_nome"),
        instituicao_cnpj=row.get("instituicao_cnpj"),
        pessoa_id=str(row["sigma_pessoa_id"]) if row.get("sigma_pessoa_id") else None,
        lat=float(row["latitude"]),
        lng=float(row["longitude"]),
        representante=RepresentanteSchema(
            pessoa_id=str(row["sigma_pessoa_id"]) if row.get("sigma_pessoa_id") else None,
            instituicao_id=str(row["representante_instituicao_id"]) if row.get("representante_instituicao_id") else None,
            nome=row.get("representante_nome_completo") or row.get("representante_nome") or "",
            email=row.get("representante_email"),
            telefone=row.get("representante_telefone"),
        ),
        diretoria_id=row["diretoria_id"],
        plano_id=row["plano_id"],
        programa_id=str(row["programa_id"]) if row.get("programa_id") else None,
        programa_codigo=row.get("programa_codigo"),
        programa_nome=row.get("programa_nome"),
        vinculo_institucional=bool(row.get("vinculo_institucional")),
        vinculo_tipo=row.get("vinculo_tipo"),
        vinculo_objeto_id=str(row["vinculo_objeto_id"]) if row.get("vinculo_objeto_id") else None,
        nome=row["nome"],
        origem_sei_processo=row.get("origem_sei_processo"),
        descricao=row.get("descricao"),
        geometria=geometria,
        classificacao=row.get("classificacao"),
        complementos=row.get("complementos"),
        vigencia_inicio=_iso_date(row.get("vigencia_inicio")),
        vigencia_fim=_iso_date(row.get("vigencia_fim")),
        valor_global=float(row["valor_global"]) if row.get("valor_global") is not None else None,
        dados_origem=row.get("dados_origem"),
        atributos_cadastrais=mesclar_atributos_nativos(row),
    )


def _validate_payload(payload: DemandaCreateSchema) -> None:
    _parse_uuid(payload.instituicao_id, "instituicao_id")
    resolve_representante(payload)
    if not (-90 <= payload.lat <= 90 and -180 <= payload.lng <= 180):
        raise DemandaValidationError("Coordenadas fora do intervalo válido.", field="lat")


def _build_persist_row(
    payload: DemandaCreateSchema, codigo: str, usuario_id: str
) -> dict[str, Any]:
    _validate_payload(payload)
    pessoa_id, representante_instituicao_id = resolve_representante(payload)
    geom_tipo, geom_json = _geometria_to_geojson_str(
        payload.geometria.model_dump() if payload.geometria else None
    )
    vinculo_tipo = payload.vinculo_tipo
    if payload.vinculo_institucional and vinculo_tipo not in {"programa", "plano"}:
        raise DemandaValidationError("Selecione o tipo de vínculo institucional.", field="vinculo_tipo")

    plano_id = (payload.plano_id or "").strip()
    diretoria_id = (payload.diretoria_id or "").strip()
    programa_codigo = (payload.programa_codigo or "").strip() or None

    if payload.vinculo_institucional and vinculo_tipo == "programa":
        if not programa_codigo:
            raise DemandaValidationError(
                "Selecione o programa cadastrado ou indique que não há vínculo institucional.",
                field="programa_codigo",
            )
        from api.repositories import programa_repository
        # Valida existência e elegibilidade antes de herdar plano e diretoria.
        resolve_programa_pai_id(programa_codigo=programa_codigo, vinculo_institucional=True, vinculo_tipo="programa")
        parent = programa_repository.get_by_codigo(programa_codigo)
        plano_id = parent["plano_codigo"]
        diretoria_id = str(parent["diretoria_id"])
    if payload.vinculo_institucional and vinculo_tipo == "plano":
        resolve_plano_pai_id(plano_codigo=plano_id, vinculo_institucional=True)
        diretoria_id = str(plano_repository.get_by_codigo(plano_id)["diretoria_id"])
    classificacao = payload.classificacao
    if not payload.vinculo_institucional:
        plano_outros = plano_repository.get_by_codigo(CODIGO_PLANO_OUTROS)
        if not plano_outros:
            raise DemandaValidationError(
                "Plano técnico «Outros planos» não encontrado.",
                field="plano_id",
            )
        plano_id = CODIGO_PLANO_OUTROS
        diretoria_id = str(plano_outros["diretoria_id"])
        classificacao = None

    # Sem programa, o projeto vai para o «Outros programas» do seu plano.
    programa_id = resolve_programa_pai_id(
        programa_codigo=programa_codigo,
        vinculo_institucional=bool(payload.vinculo_institucional),
        vinculo_tipo=vinculo_tipo,
        plano_codigo=plano_id,
    )

    if not diretoria_id:
        raise DemandaValidationError("Diretoria é obrigatória.", field="diretoria_id")
    if not plano_id:
        raise DemandaValidationError("Plano é obrigatório.", field="plano_id")
    if vinculo_tipo and vinculo_tipo not in {"programa", "plano"}:
        raise DemandaValidationError("Tipo de vínculo inválido.", field="vinculo_tipo")

    if not (payload.representante.nome or "").strip():
        raise DemandaValidationError("Nome do representante legal é obrigatório.", field="representante.nome")

    row = {
        "codigo": codigo,
        "status": payload.status or STATUS_INICIAL_DEMANDA,
        "sigma_instituicao_id": _parse_uuid(payload.instituicao_id, "instituicao_id"),
        "instituicao_nome": payload.instituicao_label,
        "instituicao_cnpj": payload.instituicao_cnpj,
        "instituicao_razao_social": payload.instituicao_razao_social,
        "instituicao_nome_fantasia": payload.instituicao_nome_fantasia,
        "sigma_pessoa_id": pessoa_id,
        "representante_instituicao_id": representante_instituicao_id,
        "representante_nome": (payload.representante.nome or "").strip(),
        "representante_email": payload.representante.email,
        "representante_telefone": payload.representante.telefone,
        "diretoria_id": diretoria_id,
        "plano_id": plano_id,
        "programa_id": programa_id,
        "vinculo_institucional": bool(payload.vinculo_institucional),
        "vinculo_tipo": vinculo_tipo,
        "nome": payload.nome.strip(),
        "origem_sei_processo": (payload.origem_sei_processo or "").strip() or None,
        "descricao": payload.descricao,
        "latitude": payload.lat,
        "longitude": payload.lng,
        "geometria_tipo": geom_tipo,
        "geometria_geojson": geom_json,
        "classificacao": classificacao,
        "complementos": payload.complementos,
        "vigencia_inicio": (payload.vigencia_inicio or None),
        "vigencia_fim": (payload.vigencia_fim or None),
        "valor_global": payload.valor_global,
        "dados_origem": payload.dados_origem,
        "atributos_cadastrais": payload.atributos_cadastrais,
    }
    normalizar_projeto(row, pessoa_id=pessoa_id, usuario_id=usuario_id)
    return demanda_repository.prepare_insert_params(row)


def criar_demanda(
    payload: DemandaCreateSchema,
    *,
    usuario_id: str,
    origem: str = "",
    arquivo_geometria: dict[str, Any] | None = None,
) -> DemandaResponseSchema:
    """``origem`` marca o código gerado (ex.: ``origem="SEI"`` -> ``I-PRJ-SEI-XXXXXXXX``)

    quando a criação vem de um fluxo externo, como a integração com o SEI-SP.
    Vazio por padrão — não altera o comportamento do cadastro normal.
    """
    autor_id = resolver_autor(usuario_id, origem)
    status_sei = status_inicial_sei() if origem.upper() == "SEI" else None
    codigo = gerar_codigo_unico(
        lambda: gerar_codigo_projeto(payload.tipo_demandante, origem=origem),
        demanda_repository.get_by_codigo,
    )
    try:
        persist_row = _build_persist_row(payload, codigo, usuario_id)
        if status_sei is not None:
            persist_row["status"] = status_sei
        persist_row["criado_por"] = autor_id
        persist_row["atualizado_por"] = autor_id
        row = (
            demanda_repository.insert(persist_row, arquivo_geometria=arquivo_geometria)
            if arquivo_geometria is not None
            else demanda_repository.insert(persist_row)
        )
    except errors.UniqueViolation as exc:
        raise DemandaValidationError("Não foi possível gerar código único para o projeto.", field="id") from exc
    return _row_to_response(row, incluir_auditoria=True)


def listar_demandas(*, incluir_auditoria: bool = False, incluir_geometria: bool = True) -> list[DemandaResponseSchema]:
    rows = demanda_repository.list_all() if incluir_geometria else demanda_repository.list_all(incluir_geometria=False)
    if incluir_auditoria:
        rows = resolver_nomes_registros(rows)
    return [
        _row_to_response(row, incluir_auditoria=incluir_auditoria, nomes_resolvidos=incluir_auditoria)
        for row in rows
    ]


def obter_demanda(codigo: str, *, incluir_auditoria: bool = False) -> DemandaResponseSchema:
    row = demanda_repository.get_by_codigo(codigo)
    if not row:
        raise DemandaNotFoundError(codigo)
    return _row_to_response(row, incluir_auditoria=incluir_auditoria)


def reprovar_demanda(
    codigo: str,
    *,
    justificativa: str,
    reprovado_por: str | None = None,
) -> DemandaResponseSchema:
    row = demanda_repository.get_by_codigo(codigo)
    if not row:
        raise DemandaNotFoundError(codigo)
    if row["status"] not in STATUS_PRE_REPROVACAO:
        raise DemandaValidationError(
            f"Demanda em status '{row['status']}' não pode ser reprovada.", field="status"
        )
    motivo, usuario_id = validar_reprovacao(justificativa, reprovado_por)
    updated = demanda_repository.reprovar(
        codigo,
        reprovado_por=usuario_id,
        justificativa=motivo,
    )
    if not updated:
        raise DemandaValidationError(
            f"Demanda {codigo} não pôde ser reprovada (status alterado).", field="status"
        )
    return _row_to_response(updated, incluir_auditoria=True)


def _status_demanda_validos() -> set[str]:
    return {row["codigo"] for row in dominio_repository.list_status_demanda()}


def atualizar_demanda(
    codigo: str, payload: DemandaUpdateSchema, *, usuario_id: str | None, status_livre_gestor: bool = False
) -> DemandaResponseSchema:
    if not demanda_repository.get_by_codigo(codigo):
        raise DemandaNotFoundError(codigo)

    data = payload.model_dump(exclude_unset=True)
    if not data:
        return obter_demanda(codigo, incluir_auditoria=True)

    if "status" in data and data["status"] not in _status_demanda_validos():
        raise DemandaValidationError(f"Status inválido: {data['status']}.", field="status")

    existing = demanda_repository.get_by_codigo(codigo)
    if not existing:
        raise DemandaNotFoundError(codigo)

    if "status" in data:
        from api.services.status_transicoes import validar_transicao_status

        from api.services.solicitacao_complementacao_service import validar_mudanca_status
        validar_mudanca_status('projeto', codigo, existing["status"], data["status"])
        if not status_livre_gestor:
            validar_transicao_status(de=existing["status"], para=data["status"])

    if {"programa_codigo", "plano_id", "diretoria_id"} & data.keys():
        if existing.get("vinculo_institucional") and existing.get("vinculo_tipo") == "programa":
            from api.repositories import programa_repository
            parent_code = data.pop("programa_codigo", existing.get("programa_codigo"))
            data["programa_id"] = resolve_programa_pai_id(
                programa_codigo=parent_code, vinculo_institucional=True, vinculo_tipo="programa")
            parent = programa_repository.get_by_codigo(parent_code)
            data["plano_id"] = parent["plano_codigo"]
            data["diretoria_id"] = parent["diretoria_id"]
        elif existing.get("vinculo_institucional"):
            from api.services.hierarquia_outros import resolve_plano_pai_id
            parent_code = data.get("plano_id", existing.get("plano_id"))
            resolve_plano_pai_id(plano_codigo=parent_code, vinculo_institucional=True)
            data.pop("programa_codigo", None)
            data["diretoria_id"] = plano_repository.get_by_codigo(parent_code)["diretoria_id"]
            data["programa_id"] = resolve_programa_pai_id(
                programa_codigo=None, vinculo_institucional=True, vinculo_tipo="plano",
                plano_codigo=parent_code)
        else:
            data.pop("programa_codigo", None)
            data["plano_id"] = CODIGO_PLANO_OUTROS
            data["diretoria_id"] = plano_repository.get_by_codigo(CODIGO_PLANO_OUTROS)["diretoria_id"]
            data["programa_id"] = resolve_programa_pai_id(
                programa_codigo=None, vinculo_institucional=False, vinculo_tipo=None)

    apply_instituicao(data, data)
    apply_representante(data, data)

    if "lat" in data:
        data["latitude"] = data.pop("lat")
    if "lng" in data:
        data["longitude"] = data.pop("lng")

    for key in ("instituicao_id", "instituicao_label", "pessoa_id", "representante"):
        data.pop(key, None)
    extrair_atributos_nativos(data)

    lat = data.get("latitude")
    lng = data.get("longitude")
    if lat is not None and not (-90 <= lat <= 90):
        raise DemandaValidationError("Latitude fora do intervalo válido.", field="lat")
    if lng is not None and not (-180 <= lng <= 180):
        raise DemandaValidationError("Longitude fora do intervalo válido.", field="lng")

    existing = demanda_repository.get_by_codigo(codigo)
    if not existing:
        raise DemandaNotFoundError(codigo)
    data = apenas_alteracoes(data, existing)
    if not data:
        return obter_demanda(codigo, incluir_auditoria=True)
    data["atualizado_por"] = usuario_id
    row = demanda_repository.update(codigo, data)
    if not row:
        raise DemandaNotFoundError(codigo)
    return _row_to_response(row, incluir_auditoria=True)


def excluir_demanda(codigo: str) -> None:
    if not demanda_repository.get_by_codigo(codigo):
        raise DemandaNotFoundError(codigo)
    if not demanda_repository.delete_by_codigo(codigo):
        raise DemandaNotFoundError(codigo)
