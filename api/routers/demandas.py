"""Rotas HTTP — demandas."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field, ValidationError

from api.responses import model_json_response
from api.services import autorizacao as authz
from api.services.cadastro_autorizado import atualizar as atualizar_autorizado
from api.repositories import geometria_listagem_repository
from api.deps.auth import require_demand_analyst, require_authenticated, require_gestor, require_operator
from api.exceptions import DatabaseUnavailableError, DemandaNotFoundError, DemandaValidationError
from api.schemas.demanda import DemandaCreateSchema, DemandaResponseSchema, DemandaUpdateSchema
from api.schemas.objeto_ahp import AprovarDemandaSchema, ObjetoAhpResponseSchema, ReprovarDemandaSchema
from api.services import demanda_service, objeto_ahp_service
from api.services.arquivo_geometria import receber_arquivo_geometria
from api.services.session_service import SessionUser

router = APIRouter(prefix="/demandas", tags=["demandas"])


@router.post("", response_model=DemandaResponseSchema, status_code=201)
def criar_demanda(
    body: DemandaCreateSchema,
    user: SessionUser = Depends(require_operator),
) -> DemandaResponseSchema:
    """Cria uma nova demanda de projeto."""
    authz.exigir_criacao(user, body)
    try:
        return demanda_service.criar_demanda(body, usuario_id=user.id)
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/com-arquivo-geometria", response_model=DemandaResponseSchema, status_code=201)
async def criar_demanda_com_arquivo_geometria(
    payload: str = Form(...),
    arquivo_geometria: UploadFile = File(...),
    user: SessionUser = Depends(require_operator),
) -> DemandaResponseSchema:
    """Cria um projeto e preserva seu arquivo vetorial original na mesma transação."""
    try:
        body = DemandaCreateSchema.model_validate_json(payload)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc
    authz.exigir_criacao(user, body)
    arquivo = await receber_arquivo_geometria(arquivo_geometria, body.geometria)
    try:
        return demanda_service.criar_demanda(
            body, usuario_id=user.id, arquivo_geometria=arquivo
        )
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("", response_model=list[DemandaResponseSchema])
def listar_demandas() -> Response:
    """Lista somente demandas cuja publicação foi autorizada pelo status."""
    try:
        items = [item for item in demanda_service.listar_demandas(incluir_geometria=False) if item.status in {"hierarq_ranqueada", "hierarq_publicada"}]
        geometrias = geometria_listagem_repository.por_codigos([item.id for item in items])
        return model_json_response(items, list[DemandaResponseSchema], geometrias=geometrias, codigo_field="id")
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/internas", response_model=list[DemandaResponseSchema])
def listar_demandas_internas(
    incluir_geometria: bool = True,
    _user: SessionUser = Depends(require_authenticated),
) -> Response:
    items = authz.filtrar_cadastros(_user, demanda_service.listar_demandas(incluir_auditoria=True, incluir_geometria=False))
    geometrias = geometria_listagem_repository.por_codigos([item.id for item in items]) if incluir_geometria else None
    return model_json_response(items, list[DemandaResponseSchema], geometrias=geometrias, codigo_field="id")


@router.get("/internas/{codigo}", response_model=DemandaResponseSchema)
def obter_demanda_interna(
    codigo: str,
    _user: SessionUser = Depends(require_authenticated),
) -> DemandaResponseSchema:
    item = demanda_service.obter_demanda(codigo, incluir_auditoria=True)
    authz.exigir_cadastro(_user, item)
    return item


@router.get("/{codigo}", response_model=DemandaResponseSchema)
def obter_demanda(codigo: str) -> DemandaResponseSchema:
    """Obtém os detalhes de uma demanda pelo código."""
    try:
        item = demanda_service.obter_demanda(codigo)
        if item.status not in {"hierarq_ranqueada", "hierarq_publicada"}:
            raise DemandaNotFoundError(codigo)
        return item
    except DemandaNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/{codigo}/aprovar", response_model=ObjetoAhpResponseSchema, status_code=201)
def aprovar_demanda(
    codigo: str,
    body: AprovarDemandaSchema | None = None,
    user: SessionUser = Depends(require_demand_analyst),
) -> ObjetoAhpResponseSchema:
    """Aprova demanda e insere objeto em ahp.objeto_ahp (única fonte do módulo AHP)."""
    motivo = body.motivo if body else None
    aprovado_por = user.id
    try:
        return objeto_ahp_service.aprovar_demanda(
            codigo,
            motivo=motivo,
            aprovado_por=aprovado_por,
        )
    except DemandaNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/{codigo}/reprovar", response_model=DemandaResponseSchema)
def reprovar_demanda(
    codigo: str,
    body: ReprovarDemandaSchema,
    user: SessionUser = Depends(require_demand_analyst),
) -> DemandaResponseSchema:
    """Reprova uma demanda em análise mediante justificativa obrigatória."""
    try:
        return demanda_service.reprovar_demanda(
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


class _ItemHierarquia(BaseModel):
    codigo: str = Field(min_length=1, max_length=80)
    plano_codigo: str | None = Field(default=None, max_length=80)
    programa_codigo: str | None = Field(default=None, max_length=80)
    plano_geral_codigo: str | None = Field(default=None, max_length=80)


class ReorganizarHierarquiaSchema(BaseModel):
    tipo: str = Field(pattern="^(plano|programa|projeto)$")
    senha: str = Field(min_length=1, max_length=200)
    itens: list[_ItemHierarquia] = Field(min_length=1, max_length=1000)


@router.post("/hierarquia")
async def reorganizar_hierarquia(
    body: ReorganizarHierarquiaSchema,
    user: SessionUser = Depends(require_gestor),
) -> dict[str, int]:
    """Gestor troca o plano geral de planos, o plano de programas ou o plano/programa de projetos (com senha)."""
    from api.exceptions import AuthError
    from api.services.auth_service import confirmar_senha
    from api.services.hierarquia_reorganizacao import reorganizar
    try:
        await confirmar_senha(user, body.senha)
    except AuthError as exc:
        raise HTTPException(status_code=401, detail="Senha incorreta.") from exc
    try:
        alterados = reorganizar(body.tipo, [i.model_dump(exclude_unset=True) for i in body.itens],
                                usuario_id=user.id, usuario_nome=user.nome)
    except DemandaNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"alterados": alterados}


class AlterarVinculoAnaliseSchema(_ItemHierarquia):
    tipo: str = Field(pattern="^(plano|programa|projeto)$")


@router.post("/analise/vinculo")
def alterar_vinculo_na_analise(
    body: AlterarVinculoAnaliseSchema,
    user: SessionUser = Depends(require_demand_analyst),
) -> dict[str, bool]:
    """Analista troca o vínculo (plano geral, plano ou programa) da demanda em análise."""
    from api.services.hierarquia_reorganizacao import alterar_vinculo_na_analise as alterar
    item = body.model_dump(exclude_unset=True, exclude={"tipo", "codigo"})
    try:
        alterado = alterar(body.tipo, body.codigo, item, usuario_id=user.id, usuario_nome=user.nome)
    except DemandaNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"alterado": alterado}


@router.patch("/{codigo}", response_model=DemandaResponseSchema)
def atualizar_demanda(
    codigo: str,
    body: DemandaUpdateSchema,
    user: SessionUser = Depends(require_authenticated),
) -> DemandaResponseSchema:
    """Atualiza uma demanda existente."""
    try:
        return atualizar_autorizado('projeto', codigo, body, user)
    except DemandaNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.delete("/{codigo}", status_code=204)
def excluir_demanda(
    codigo: str,
    _user: SessionUser = Depends(require_gestor),
) -> None:
    """Exclui um projeto (demanda nível 3)."""
    try:
        demanda_service.excluir_demanda(codigo)
    except DemandaNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
