"""Rotas HTTP — programas (nível 2)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import ValidationError

from api.deps.auth import require_demand_analyst, require_authenticated, require_gestor, require_operator
from api.services import autorizacao as authz
from api.services.cadastro_autorizado import atualizar as atualizar_autorizado
from api.exceptions import DatabaseUnavailableError, DemandaNotFoundError, DemandaValidationError
from api.schemas.objeto_ahp import AprovarDemandaSchema, ReprovarDemandaSchema
from api.schemas.programa import ProgramaCreateSchema, ProgramaResponseSchema, ProgramaUpdateSchema
from api.services import programa_service
from api.repositories import programa_repository
from api.services.vinculacao_policy import elegivel
from api.schemas.vinculacao import OpcaoVinculacaoSchema
from api.services.arquivo_geometria import receber_arquivo_geometria
from api.services.session_service import SessionUser

router = APIRouter(prefix="/programas", tags=["programas"])


@router.post("", response_model=ProgramaResponseSchema, status_code=201)
def criar_programa(
    body: ProgramaCreateSchema,
    user: SessionUser = Depends(require_operator),
) -> ProgramaResponseSchema:
    """Cadastra um novo programa (nível 2)."""
    authz.exigir_criacao(user, body)
    try:
        return programa_service.criar_programa(body, usuario_id=user.id)
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/com-arquivo-geometria", response_model=ProgramaResponseSchema, status_code=201)
async def criar_programa_com_arquivo_geometria(
    payload: str = Form(...),
    arquivo_geometria: UploadFile = File(...),
    user: SessionUser = Depends(require_operator),
) -> ProgramaResponseSchema:
    """Cadastra um programa e preserva o arquivo vetorial original da sua geometria."""
    try:
        body = ProgramaCreateSchema.model_validate_json(payload)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc
    authz.exigir_criacao(user, body)
    arquivo = await receber_arquivo_geometria(arquivo_geometria, body.geometria)
    try:
        return programa_service.criar_programa(body, usuario_id=user.id, arquivo_geometria=arquivo)
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("", response_model=list[ProgramaResponseSchema])
def listar_programas() -> list[ProgramaResponseSchema]:
    """Lista os programas cadastrados."""
    try:
        return [item for item in programa_service.listar_programas() if item.status in {"hierarq_ranqueada", "hierarq_publicada"}]
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/vinculaveis", response_model=list[OpcaoVinculacaoSchema], response_model_exclude_none=True)
def listar_programas_vinculaveis() -> list[OpcaoVinculacaoSchema]:
    """Lista os programas que podem ser selecionados como pai no cadastro.

    O plano (geral ou setorial) permite filtrar e preencher a hierarquia no formulário."""
    try:
        return [OpcaoVinculacaoSchema(codigo=r["codigo"], nome=r["nome"],
                                      diretoria_id=r.get("diretoria_id"),
                                      plano_codigo=r.get("plano_codigo"),
                                      unidades_espaciais=r.get("unidades_espaciais") or None)
                for r in programa_repository.list_all() if elegivel(r) and not r.get("sentinela")]
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/internas", response_model=list[ProgramaResponseSchema])
def listar_programas_internos(
    _user: SessionUser = Depends(require_authenticated),
) -> list[ProgramaResponseSchema]:
    return authz.filtrar_cadastros(_user, programa_service.listar_programas(incluir_auditoria=True))


@router.get("/internas/{codigo}", response_model=ProgramaResponseSchema)
def obter_programa_interno(
    codigo: str,
    _user: SessionUser = Depends(require_authenticated),
) -> ProgramaResponseSchema:
    item = programa_service.obter_programa(codigo, incluir_auditoria=True)
    authz.exigir_cadastro(_user, item)
    return item


@router.get("/{codigo}", response_model=ProgramaResponseSchema)
def obter_programa(codigo: str) -> ProgramaResponseSchema:
    """Obtém os detalhes de um programa pelo código."""
    try:
        item = programa_service.obter_programa(codigo)
        if item.status not in {"hierarq_ranqueada", "hierarq_publicada"}:
            raise DemandaNotFoundError(codigo)
        return item
    except DemandaNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/{codigo}/aprovar", response_model=ProgramaResponseSchema)
def aprovar_programa(
    codigo: str,
    body: AprovarDemandaSchema | None = None,
    user: SessionUser = Depends(require_demand_analyst),
) -> ProgramaResponseSchema:
    """Promove o programa ao universo AHP (transição de status in-place)."""
    motivo = body.motivo if body else None
    aprovado_por = user.id
    try:
        return programa_service.aprovar_programa(codigo, motivo=motivo, aprovado_por=aprovado_por)
    except DemandaNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/{codigo}/reprovar", response_model=ProgramaResponseSchema)
def reprovar_programa(
    codigo: str,
    body: ReprovarDemandaSchema,
    user: SessionUser = Depends(require_demand_analyst),
) -> ProgramaResponseSchema:
    """Reprova um programa em análise mediante justificativa obrigatória."""
    try:
        return programa_service.reprovar_programa(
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


@router.patch("/{codigo}", response_model=ProgramaResponseSchema)
def atualizar_programa(
    codigo: str,
    body: ProgramaUpdateSchema,
    user: SessionUser = Depends(require_authenticated),
) -> ProgramaResponseSchema:
    """Atualiza um programa existente."""
    try:
        return atualizar_autorizado('programa', codigo, body, user)
    except DemandaNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.delete("/{codigo}", status_code=204)
def excluir_programa(
    codigo: str,
    _user: SessionUser = Depends(require_gestor),
) -> None:
    """Exclui um programa (somente o registro do programa)."""
    try:
        programa_service.excluir_programa(codigo)
    except DemandaNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
