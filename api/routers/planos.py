"""Rotas HTTP — planos (nível 1)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import ValidationError

from api.deps.auth import require_demand_analyst, require_authenticated, require_gestor, require_operator
from api.services import autorizacao as authz
from api.services.cadastro_autorizado import atualizar as atualizar_autorizado
from api.exceptions import DatabaseUnavailableError, DemandaNotFoundError, DemandaValidationError
from api.schemas.objeto_ahp import AprovarDemandaSchema, ReprovarDemandaSchema
from api.schemas.plano import PlanoCreateSchema, PlanoResponseSchema, PlanoUpdateSchema
from api.services import plano_service
from api.repositories import plano_repository
from api.services.vinculacao_policy import elegivel
from api.schemas.vinculacao import OpcaoVinculacaoSchema
from api.services.arquivo_geometria import receber_arquivo_geometria
from api.services.session_service import SessionUser

router = APIRouter(prefix="/planos", tags=["planos"])


@router.post("", response_model=PlanoResponseSchema, status_code=201)
def criar_plano(
    body: PlanoCreateSchema,
    user: SessionUser = Depends(require_operator),
) -> PlanoResponseSchema:
    """Cadastra um novo plano (nível 1)."""
    authz.exigir_criacao(user, body)
    try:
        return plano_service.criar_plano(body, usuario_id=user.id)
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/com-arquivo-geometria", response_model=PlanoResponseSchema, status_code=201)
async def criar_plano_com_arquivo_geometria(
    payload: str = Form(...),
    arquivo_geometria: UploadFile = File(...),
    user: SessionUser = Depends(require_operator),
) -> PlanoResponseSchema:
    """Cadastra um plano e preserva o arquivo vetorial original da sua geometria."""
    try:
        body = PlanoCreateSchema.model_validate_json(payload)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc
    authz.exigir_criacao(user, body)
    arquivo = await receber_arquivo_geometria(arquivo_geometria, body.geometria)
    try:
        return plano_service.criar_plano(body, usuario_id=user.id, arquivo_geometria=arquivo)
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("", response_model=list[PlanoResponseSchema])
def listar_planos() -> list[PlanoResponseSchema]:
    """Lista os planos cadastrados."""
    try:
        return [item for item in plano_service.listar_planos() if item.status in {"hierarq_ranqueada", "hierarq_publicada"}]
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/vinculaveis", response_model=list[OpcaoVinculacaoSchema], response_model_exclude_none=True)
def listar_planos_vinculaveis() -> list[OpcaoVinculacaoSchema]:
    """Lista os planos ativos (gerais e setoriais) que podem ser selecionados como pai no cadastro.

    Abrangência e plano geral permitem montar «Plano geral › Plano setorial» no formulário."""
    try:
        return [OpcaoVinculacaoSchema(codigo=r["codigo"], nome=r["nome"],
                                      diretoria_id=r.get("diretoria_id"),
                                      abrangencia=r.get("abrangencia"),
                                      plano_geral_codigo=r.get("plano_geral_codigo"),
                                      plano_geral_nome=r.get("plano_geral_nome"),
                                      unidades_espaciais=r.get("unidades_espaciais") or None)
                for r in plano_repository.list_all() if elegivel(r) and r.get("ativo") is not False]
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/internas", response_model=list[PlanoResponseSchema])
def listar_planos_internos(
    _user: SessionUser = Depends(require_authenticated),
) -> list[PlanoResponseSchema]:
    return authz.filtrar_cadastros(_user, plano_service.listar_planos(incluir_auditoria=True))


@router.get("/internas/{codigo}", response_model=PlanoResponseSchema)
def obter_plano_interno(
    codigo: str,
    _user: SessionUser = Depends(require_authenticated),
) -> PlanoResponseSchema:
    item = plano_service.obter_plano(codigo, incluir_auditoria=True)
    authz.exigir_cadastro(_user, item)
    return item


@router.get("/{codigo}", response_model=PlanoResponseSchema)
def obter_plano(codigo: str) -> PlanoResponseSchema:
    """Obtém os detalhes de um plano pelo código."""
    try:
        item = plano_service.obter_plano(codigo)
        if item.status not in {"hierarq_ranqueada", "hierarq_publicada"}:
            raise DemandaNotFoundError(codigo)
        return item
    except DemandaNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/{codigo}/aprovar", response_model=PlanoResponseSchema)
def aprovar_plano(
    codigo: str,
    body: AprovarDemandaSchema | None = None,
    user: SessionUser = Depends(require_demand_analyst),
) -> PlanoResponseSchema:
    """Promove o plano ao universo AHP (transição de status in-place)."""
    motivo = body.motivo if body else None
    aprovado_por = user.id
    try:
        return plano_service.aprovar_plano(codigo, motivo=motivo, aprovado_por=aprovado_por)
    except DemandaNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/{codigo}/reprovar", response_model=PlanoResponseSchema)
def reprovar_plano(
    codigo: str,
    body: ReprovarDemandaSchema,
    user: SessionUser = Depends(require_demand_analyst),
) -> PlanoResponseSchema:
    """Reprova um plano em análise mediante justificativa obrigatória."""
    try:
        return plano_service.reprovar_plano(
            codigo,
            justificativa=body.justificativa,
            reprovado_por=user.id,
        )
    except DemandaNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.patch("/{codigo}", response_model=PlanoResponseSchema)
def atualizar_plano(
    codigo: str,
    body: PlanoUpdateSchema,
    user: SessionUser = Depends(require_authenticated),
) -> PlanoResponseSchema:
    """Atualiza um plano existente."""
    try:
        return atualizar_autorizado('plano', codigo, body, user)
    except DemandaNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.delete("/{codigo}", status_code=204)
def excluir_plano(
    codigo: str,
    _user: SessionUser = Depends(require_gestor),
) -> None:
    """Exclui um plano (somente o registro do plano)."""
    try:
        plano_service.excluir_plano(codigo)
    except DemandaNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
