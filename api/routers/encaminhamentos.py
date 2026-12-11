"""API da caixa de encaminhamentos do SICARD."""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, StringConstraints

from api.deps.auth import require_authenticated
from api.exceptions import DemandaValidationError, HierarquizacaoNotFoundError
from api.services import autorizacao
from api.services import encaminhamento_implementacao as service
from api.services.session_service import SessionUser

router = APIRouter(prefix="/encaminhamentos", tags=["encaminhamentos"])
Codigo = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class Encaminhamento(BaseModel):
    rodada_codigo: Codigo
    demanda_codigo: Codigo
    responsavel_id: UUID
    referencia_aval: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


@router.get("")
def listar(user: SessionUser = Depends(require_authenticated)):
    return service.listar(user)


@router.get("/responsaveis")
def responsaveis(user: SessionUser = Depends(require_authenticated)):
    autorizacao.exigir(user, "mad.operar", acao="consultar responsáveis pelo encaminhamento")
    return service.responsaveis()


@router.post("")
def enviar(body: Encaminhamento, user: SessionUser = Depends(require_authenticated)):
    autorizacao.exigir(user, "mad.operar", acao="encaminhar uma demanda para implementação")
    try:
        return service.enviar(**body.model_dump(), user=user)
    except HierarquizacaoNotFoundError as exc:
        raise HTTPException(404, "Rodada de análise não encontrada.") from exc
    except DemandaValidationError as exc:
        raise HTTPException(422, str(exc)) from exc
