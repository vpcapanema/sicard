"""Rotas HTTP — Hierarquização de Projetos (portfólio).

CRUD e cálculo usam sessão opcional (registra o autor se logado); a homologação
exige gestor autenticado.
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse, Response

from api.deps.auth import require_authenticated, require_gestor, require_operator
from api.nome_arquivo import anexo
from api.exceptions import (
    ConfigMulticriterioNotFoundError,
    DatabaseUnavailableError,
    DemandaValidationError,
    HierarquizacaoNotFoundError,
)
from api.schemas.hierarquizacao import (
    ConfiguracaoFatiamentoFase1Schema,
    HierarquizacaoCreateSchema,
    HierarquizacaoFase1UpdateSchema,
    HierarquizacaoFase1ExecutarSchema,
    HierarquizacaoFase2ExecutarSchema,
    HierarquizacaoFase3AtributosSchema,
    HierarquizacaoFase3RiscosSchema,
    HierarquizacaoFase3PesosSchema,
    HierarquizacaoFase3ExecutarSchema,
    HierarquizacaoSinteseSchema,
    HierarquizacaoResponseSchema,
    HierarquizacaoUpdateSchema,
)
from api.services import hierarquizacao_service as service
from api.services.session_service import SessionUser

router = APIRouter(prefix="/ahp/hierarquizacoes", tags=["ahp-hierarquizacoes"])


@router.get("/{codigo}/fases/3/relatorio.pdf")
def baixar_relatorio_fase3(codigo: str, _user: SessionUser = Depends(require_authenticated)):
    try:
        nome, dados = service.relatorio_pdf_fase3(codigo, com_nome=True)
        return Response(dados, media_type="application/pdf", headers={
            "Content-Disposition": anexo(nome),
            "Cache-Control": "no-store",
        })
    except HierarquizacaoNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except (ValueError, DemandaValidationError) as exc:
        raise HTTPException(422, str(exc)) from exc
    except (DatabaseUnavailableError, RuntimeError) as exc:
        raise HTTPException(503, str(exc)) from exc


@router.get("/{codigo}/relatorios/{tipo}/arquivo")
def baixar_arquivo_relatorio(codigo: str, tipo: str, arquivo: str,
                            _user: SessionUser = Depends(require_authenticated)):
    from urllib.parse import quote

    try:
        dados, nome = service.arquivo_relatorio(codigo, tipo, arquivo)
        nome_baixado = nome.lower()
        media = ('application/pdf' if nome_baixado.endswith('.pdf')
                 else 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' if nome_baixado.endswith('.xlsx')
                 else 'application/geopackage+sqlite3')
        return Response(dados, media_type=media, headers={
            'Content-Disposition': "attachment; filename*=UTF-8''" + quote(nome), 'Cache-Control': 'no-store',
        })
    except (HierarquizacaoNotFoundError, FileNotFoundError) as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (DatabaseUnavailableError, RuntimeError) as exc:
        raise HTTPException(503, str(exc)) from exc


@router.get("/fatiamentos/fase1", response_model=list[dict])
def listar_fatiamentos_fase1(_user: SessionUser = Depends(require_authenticated)) -> list[dict]:
    return service.listar_fatiamentos_fase1()


@router.post("/fatiamentos/fase1", response_model=dict)
def salvar_fatiamento_fase1(body: ConfiguracaoFatiamentoFase1Schema, _user: SessionUser = Depends(require_operator)) -> dict:
    return service.salvar_fatiamento_fase1(body)


@router.get("/pacotes/{modulo}", response_model=list[dict])
def listar_pacotes_fase(modulo: str, _user: SessionUser = Depends(require_authenticated)) -> list[dict]:
    if modulo not in {"fase1", "fase2"}:
        raise HTTPException(status_code=422, detail="Módulo inválido")
    return service.listar_pacotes_fase(modulo)


@router.post("/{codigo}/fases/2/executar", response_model=HierarquizacaoResponseSchema)
def executar_fase_2(codigo: str, body: HierarquizacaoFase2ExecutarSchema, _user: SessionUser = Depends(require_operator)) -> HierarquizacaoResponseSchema:
    try:
        return service.executar_fase_2(codigo, body)
    except HierarquizacaoNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/{codigo}/fases/3/executar", response_model=HierarquizacaoResponseSchema)
def executar_fase_3(
    codigo: str,
    body: HierarquizacaoFase3ExecutarSchema,
    versao_esperada: datetime | None = Query(None),
    _user: SessionUser = Depends(require_operator),
) -> HierarquizacaoResponseSchema:
    try:
        return service.executar_fase_3(codigo, body, versao_esperada=versao_esperada)
    except HierarquizacaoNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/{codigo}/fases/3/calcular", response_model=HierarquizacaoResponseSchema)
def calcular_fase_3(codigo: str, body: HierarquizacaoFase3ExecutarSchema, _user: SessionUser = Depends(require_operator)) -> HierarquizacaoResponseSchema:
    try:
        return service.executar_fase_3(codigo, body, persistir=False)
    except HierarquizacaoNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.patch("/{codigo}/fases/3/atributos", response_model=HierarquizacaoResponseSchema)
def salvar_atributos_fase_3(codigo: str, body: HierarquizacaoFase3AtributosSchema, _user: SessionUser = Depends(require_operator)) -> HierarquizacaoResponseSchema:
    try:
        return service.salvar_atributos_fase3(codigo, body)
    except HierarquizacaoNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.patch("/{codigo}/fases/3/pesos", response_model=HierarquizacaoResponseSchema)
def salvar_pesos_fase_3(codigo: str, body: HierarquizacaoFase3PesosSchema, _user: SessionUser = Depends(require_operator)) -> HierarquizacaoResponseSchema:
    try:
        return service.salvar_pesos_fase3(codigo, body)
    except HierarquizacaoNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.patch("/{codigo}/fases/3/riscos", response_model=HierarquizacaoResponseSchema)
def salvar_tratamentos_riscos_fase_3(
    codigo: str,
    body: HierarquizacaoFase3RiscosSchema,
    _user: SessionUser = Depends(require_gestor),
) -> HierarquizacaoResponseSchema:
    try:
        return service.salvar_tratamentos_riscos_fase3(codigo, body)
    except HierarquizacaoNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/{codigo}/sintetizar", response_model=HierarquizacaoResponseSchema)
def sintetizar(
    codigo: str,
    body: HierarquizacaoSinteseSchema,
    versao_esperada: datetime | None = Query(None),
    _user: SessionUser = Depends(require_operator),
) -> HierarquizacaoResponseSchema:
    try:
        return service.sintetizar(codigo, body, versao_esperada=versao_esperada)
    except HierarquizacaoNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/{codigo}/sintese/calcular", response_model=HierarquizacaoResponseSchema)
def calcular_sintese(codigo: str, body: HierarquizacaoSinteseSchema, _user: SessionUser = Depends(require_operator)) -> HierarquizacaoResponseSchema:
    try:
        return service.sintetizar(codigo, body, persistir=False)
    except HierarquizacaoNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/{codigo}/fases/1/executar", response_model=HierarquizacaoResponseSchema)
def executar_fase_1(
    codigo: str,
    body: HierarquizacaoFase1ExecutarSchema,
    _user: SessionUser = Depends(require_operator),
) -> HierarquizacaoResponseSchema:
    try:
        return service.executar_fase_1(codigo, body)
    except HierarquizacaoNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (DemandaValidationError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/{codigo}/fases/1/mapa-sobreposicao", response_model=dict)
def mapa_sobreposicao_fase_1(
    codigo: str,
    _user: SessionUser = Depends(require_authenticated),
) -> dict:
    try:
        return service.mapa_sobreposicao_fase1(codigo)
    except HierarquizacaoNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.patch("/{codigo}/fases/1", response_model=HierarquizacaoResponseSchema)
def salvar_fase_1(
    codigo: str,
    body: HierarquizacaoFase1UpdateSchema,
    _user: SessionUser = Depends(require_operator),
) -> HierarquizacaoResponseSchema:
    try:
        return service.salvar_fase_1(codigo, body)
    except HierarquizacaoNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("", response_model=HierarquizacaoResponseSchema, status_code=201)
def criar_hierarquizacao(
    body: HierarquizacaoCreateSchema,
    user: SessionUser = Depends(require_operator),
) -> HierarquizacaoResponseSchema:
    try:
        return service.criar_hierarquizacao(body, criado_por=user.id)
    except ConfigMulticriterioNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("", response_model=list[HierarquizacaoResponseSchema])
def listar_hierarquizacoes(
    status: str | None = Query(None),
    grupo: str | None = Query(None),
    _user: SessionUser = Depends(require_authenticated),
) -> list[HierarquizacaoResponseSchema]:
    try:
        return service.listar_hierarquizacoes(status=status, grupo=grupo)
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/portfolio", response_model=list[HierarquizacaoResponseSchema])
def listar_hierarquizacoes_portfolio(
    _user: SessionUser = Depends(require_authenticated),
) -> list[HierarquizacaoResponseSchema]:
    """Lista exclusivamente ``hierarquizacao_demandas.hierarquizacao_portfolio``.

    Esta rota é a fonte do seletor “Carregar de uma rodada de análise”
    na configuração AHP de portfólio.
    """
    try:
        return service.listar_hierarquizacoes()
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/{codigo}", response_model=HierarquizacaoResponseSchema)
def obter_hierarquizacao(
    codigo: str,
    _user: SessionUser = Depends(require_authenticated),
) -> HierarquizacaoResponseSchema:
    try:
        return service.obter_hierarquizacao(codigo)
    except HierarquizacaoNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.patch("/{codigo}", response_model=HierarquizacaoResponseSchema)
def atualizar_hierarquizacao(
    codigo: str,
    body: HierarquizacaoUpdateSchema,
    _user: SessionUser = Depends(require_operator),
) -> HierarquizacaoResponseSchema:
    try:
        return service.atualizar_hierarquizacao(codigo, body)
    except HierarquizacaoNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.delete("/{codigo}", status_code=204)
def excluir_hierarquizacao(
    codigo: str,
    _user: SessionUser = Depends(require_gestor),
) -> None:
    try:
        service.excluir_hierarquizacao(codigo)
    except HierarquizacaoNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/{codigo}/matriz")
def baixar_matriz(
    codigo: str,
    _user: SessionUser = Depends(require_authenticated),
) -> JSONResponse:
    try:
        nome, matriz = service.matriz_da_hierarquizacao(codigo, com_nome=True)
    except HierarquizacaoNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return JSONResponse(
        content=matriz,
        headers={"Content-Disposition": anexo(nome)},
    )


@router.post("/{codigo}/calcular", response_model=HierarquizacaoResponseSchema)
def calcular_hierarquizacao(
    codigo: str,
    _user: SessionUser = Depends(require_operator),
) -> HierarquizacaoResponseSchema:
    try:
        return service.calcular_hierarquizacao(codigo)
    except (HierarquizacaoNotFoundError, ConfigMulticriterioNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/{codigo}/homologar", response_model=HierarquizacaoResponseSchema)
def homologar_hierarquizacao(
    codigo: str,
    user: SessionUser = Depends(require_gestor),
) -> HierarquizacaoResponseSchema:
    try:
        return service.homologar_hierarquizacao(codigo, homologado_por=user.id)
    except HierarquizacaoNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/{codigo}/publicar", response_model=HierarquizacaoResponseSchema)
def publicar_hierarquizacao(
    codigo: str,
    user: SessionUser = Depends(require_gestor),
) -> HierarquizacaoResponseSchema:
    try:
        return service.publicar_hierarquizacao(codigo, publicado_por=user.id)
    except HierarquizacaoNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/{codigo}/despublicar", response_model=HierarquizacaoResponseSchema)
def despublicar_hierarquizacao(
    codigo: str,
    user: SessionUser = Depends(require_gestor),
) -> HierarquizacaoResponseSchema:
    try:
        return service.despublicar_hierarquizacao(codigo, despublicado_por=user.id)
    except HierarquizacaoNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/{codigo}/sincronizar-composicao", response_model=HierarquizacaoResponseSchema)
def sincronizar_composicao(
    codigo: str,
    user: SessionUser = Depends(require_gestor),
) -> HierarquizacaoResponseSchema:
    try:
        return service.sincronizar_composicao(codigo)
    except HierarquizacaoNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/{codigo}/reverter-homologacao", response_model=HierarquizacaoResponseSchema)
def reverter_homologacao(
    codigo: str,
    user: SessionUser = Depends(require_gestor),
) -> HierarquizacaoResponseSchema:
    try:
        return service.reverter_homologacao(codigo, user)
    except HierarquizacaoNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except DemandaValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
