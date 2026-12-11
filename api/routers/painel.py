"""Rotas HTTP — painéis de acompanhamento."""
from __future__ import annotations

import gzip
from threading import Lock

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from api.repositories import painel_repository

from api.responses import model_json_response
from api.repositories import geometria_listagem_repository
from api.deps.auth import require_authenticated, require_operator
from api.exceptions import DatabaseUnavailableError
from api.schemas.painel import EstatisticasOperadorSchema, PainelDemandaSchema
from api.services import painel_service
from api.services.session_service import SessionUser

router = APIRouter(prefix="/painel", tags=["painel"])


@router.get("/demandas", response_model=list[PainelDemandaSchema])
def listar_demandas_painel(incluir_geometria: bool = True) -> Response:
    """Lista todas as demandas do painel, sem dados pessoais no detalhamento."""
    try:
        items = painel_service.listar_demandas_painel(public_only=True, incluir_geometria=False)
        geometrias = geometria_listagem_repository.por_codigos([item.id for item in items]) if incluir_geometria else None
        return model_json_response(items, list[PainelDemandaSchema], geometrias=geometrias, codigo_field="id")
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/demandas/internas", response_model=list[PainelDemandaSchema])
def listar_demandas_painel_interno(
    incluir_geometria: bool = True,
    _user=Depends(require_authenticated),
) -> Response:
    """Lista interna completa para os operadores autenticados."""
    try:
        items = painel_service.listar_demandas_painel(public_only=False, incluir_geometria=False)
        geometrias = geometria_listagem_repository.por_codigos([item.id for item in items]) if incluir_geometria else None
        return model_json_response(items, list[PainelDemandaSchema], geometrias=geometrias, codigo_field="id")
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


# As geometrias somam dezenas de MB vindos do banco remoto. A resposta fica
# guardada já comprimida e só é refeita quando a versão (hash exato no banco) muda.
_geometrias_cache: dict[str, object] = {"versao": None, "gz": None}
_geometrias_lock = Lock()


@router.get("/geometrias", response_class=Response)
def geometrias_painel(request: Request) -> Response:
    try:
        versao = painel_repository.geometrias_versao()
        etag = f'"geo-{versao}"'
        headers = {"ETag": etag, "Cache-Control": "private, no-cache", "Vary": "Accept-Encoding"}
        if etag in request.headers.get("if-none-match", ""):
            return Response(status_code=304, headers=headers)
        with _geometrias_lock:
            if _geometrias_cache["versao"] != versao:
                dados = painel_repository.geometrias_json().encode("utf-8")
                _geometrias_cache.update(versao=versao, gz=gzip.compress(dados, compresslevel=5))
            comprimido = _geometrias_cache["gz"]
        if "gzip" in request.headers.get("accept-encoding", "").lower():
            return Response(content=comprimido, media_type="application/json",
                            headers={**headers, "Content-Encoding": "gzip"})
        return Response(content=gzip.decompress(comprimido), media_type="application/json", headers=headers)
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/geometrias/{codigo}", response_class=Response)
def geometria_painel(codigo: str) -> Response:
    """Geometria exata de uma única demanda ({tipo, coordinates}), para o mapa da análise."""
    try:
        geojson = geometria_listagem_repository.por_codigos([codigo]).get(codigo)
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if not geojson:
        raise HTTPException(status_code=404, detail="Demanda sem geometria.")
    return Response(content=geojson, media_type="application/json")


@router.get("/operador/estatisticas", response_model=EstatisticasOperadorSchema)
def estatisticas_operador(
    user: SessionUser = Depends(require_operator),
) -> EstatisticasOperadorSchema:
    try:
        return EstatisticasOperadorSchema(**painel_service.estatisticas_operador(user.id))
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
