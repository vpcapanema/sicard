"""Rotas HTTP — domínios de referência."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from api.constants import STATUS_ROTULOS_POR_TIPO, rotulo_status_demanda
from api.deps.auth import require_authenticated
from api.exceptions import DatabaseUnavailableError
from api.repositories import dominio_repository
from api.schemas.dominio import (
    CamadaAdversidadeResolvidaSchema,
    AtributoObjetoDominioSchema,
    FamiliaAdversidadeSchema,
    MatrizTransicaoStatusSchema,
    ResolverAdversidadesSchema,
    StatusDominioSchema,
    TipoDemandaSchema,
)
from api.services.session_service import SessionUser
from api.services import status_transicoes
from api.services import adversidades_camadas

router = APIRouter(prefix="/dominios", tags=["dominios"])


@router.get("/atributos-objeto", response_model=list[AtributoObjetoDominioSchema])
def listar_atributos_objeto() -> list[AtributoObjetoDominioSchema]:
    """Lista publica usada pelos formularios de cadastro."""
    try:
        return [AtributoObjetoDominioSchema(**row) for row in dominio_repository.list_atributos_objeto()]
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/adversidades", response_model=list[FamiliaAdversidadeSchema])
def listar_adversidades() -> list[FamiliaAdversidadeSchema]:
    """Famílias e tipos ativos, independentes do tratamento dado às camadas."""
    try:
        return [
            FamiliaAdversidadeSchema(**row)
            for row in dominio_repository.list_adversidades()
        ]
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/adversidades/camadas/resolver", response_model=list[CamadaAdversidadeResolvidaSchema])
def resolver_adversidades(payload: ResolverAdversidadesSchema) -> list[dict]:
    """Resolve a taxonomia das referências sem determinar seu papel na análise."""
    try:
        return [
            {"id": ident, "adversidade": adversidade}
            for ident, adversidade in adversidades_camadas.resolver(payload.camadas).items()
        ]
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def _map_status(rows: list[dict]) -> list[StatusDominioSchema]:
    return [
        StatusDominioSchema(
            codigo=row["codigo"],
            nome=rotulo_status_demanda(codigo=row["codigo"], nome=row["nome"]),
            descricao=row.get("descricao"),
            ordem=int(row["ordem"]),
            fase=row.get("fase"),
            rotulos_por_tipo=STATUS_ROTULOS_POR_TIPO.get(row["codigo"]),
        )
        for row in rows
    ]


@router.get("/status-demanda", response_model=list[StatusDominioSchema])
def listar_status_demanda(
    _user: SessionUser = Depends(require_authenticated),
) -> list[StatusDominioSchema]:
    """Lista domínio de status do ciclo de vida (cadastro/análise → hierarquização → execução)."""
    try:
        return _map_status(dominio_repository.list_status_demanda())
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/transicoes-status-demanda", response_model=MatrizTransicaoStatusSchema)
def listar_transicoes_status_demanda(
    _user: SessionUser = Depends(require_authenticated),
) -> MatrizTransicaoStatusSchema:
    """Matriz origem → destinos permitidos no PATCH (dom_status_demanda_transicao)."""
    try:
        return MatrizTransicaoStatusSchema(transicoes=status_transicoes.matriz_transicao_status())
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/status-objeto-ahp", response_model=list[StatusDominioSchema])
def listar_status_objeto_ahp(
    _user: SessionUser = Depends(require_authenticated),
) -> list[StatusDominioSchema]:
    """Status da fase de hierarquização (fase hierarquizacao)."""
    try:
        return _map_status(dominio_repository.list_status_objeto_ahp())
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/tipo-demanda", response_model=list[TipoDemandaSchema])
def listar_tipo_demanda(
    _user: SessionUser = Depends(require_authenticated),
) -> list[TipoDemandaSchema]:
    """Domínio plano / programa / projeto."""
    try:
        return [
            TipoDemandaSchema(
                id=int(row["id"]),
                codigo=row["codigo"],
                nome=row["nome"],
                descricao=row.get("descricao"),
                ordem=int(row["ordem"]),
            )
            for row in dominio_repository.list_tipo_demanda()
        ]
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
