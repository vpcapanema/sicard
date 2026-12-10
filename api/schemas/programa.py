"""Schemas Pydantic — contrato HTTP de programas (nível 2)."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from api.schemas.demanda import GeometriaSchema, RepresentanteSchema, RepresentanteUpdateSchema


class ProgramaCreateSchema(BaseModel):
    """Payload de cadastro de um programa (nível 2 — filho de um plano)."""

    codigo: str | None = Field(
        None,
        max_length=64,
        description="Ignorado na criação — o servidor gera I-PRO-XXXXXXXX",
    )
    tipo_demandante: Literal["institucional"] = "institucional"
    plano_codigo: str | None = Field(None, description="Código legível do plano pai, geral ou setorial (opcional sem vínculo institucional)")
    vinculo_institucional: bool = False
    nome: str = Field(..., min_length=1, max_length=200)
    origem_sei_processo: str | None = Field(None, max_length=50)
    descricao: str = Field(..., min_length=1)
    objetivo: str | None = None
    publico_alvo: str | None = None
    orgao_responsavel: str | None = None
    justificativa: str | None = None
    valor_global: float | None = None
    instituicao_id: str
    instituicao_label: str | None = None
    instituicao_cnpj: str | None = None
    instituicao_razao_social: str | None = None
    instituicao_nome_fantasia: str | None = None
    pessoa_id: str | None = None
    representante: RepresentanteSchema
    unidades_espaciais: list[str] = Field(default_factory=list)
    geometria: GeometriaSchema | None = Field(
        None, description="Geometria desenhada em tela; quando ausente, usa-se a união das unidades espaciais"
    )
    dados_origem: dict[str, Any] | None = None
    atributos_cadastrais: dict[str, Any] = Field(default_factory=dict)


class ProgramaResponseSchema(BaseModel):
    """Resposta no formato consumido pela área administrativa."""

    id: str
    tipo_demandante: Literal["institucional"] = "institucional"
    status: str
    criadoEm: str
    atualizadoEm: str | None = None
    criado_por: str | None = None
    criadoPorNome: str | None = None
    atualizado_por: str | None = None
    atualizadoPorNome: str | None = None
    aprovadoEm: str | None = None
    aprovado_por: str | None = None
    aprovadoPorNome: str | None = None
    reprovadoEm: str | None = None
    reprovado_por: str | None = None
    reprovadoPorNome: str | None = None
    motivo_reprovacao: str | None = None
    plano_id: str | None = None
    plano_codigo: str | None = None
    plano_nome: str | None = None
    plano_abrangencia: str | None = None
    plano_geral_codigo: str | None = None
    diretoria_id: str | None = None
    nome: str
    origem_sei_processo: str | None = Field(None, max_length=50)
    descricao: str | None = None
    objetivo: str | None = None
    publico_alvo: str | None = None
    orgao_responsavel: str | None = None
    justificativa: str | None = None
    valor_global: float | None = None
    vinculo_institucional: bool = False
    vinculo_objeto_id: str | None = None
    instituicao_id: str | None = None
    instituicao_label: str | None = None
    instituicao_cnpj: str | None = None
    instituicao_razao_social: str | None = None
    instituicao_nome_fantasia: str | None = None
    pessoa_id: str | None = None
    representante: RepresentanteSchema | None = None
    unidades_espaciais: list[str] = Field(default_factory=list)
    dados_origem: dict[str, Any] | None = None
    atributos_cadastrais: dict[str, Any] = Field(default_factory=dict)


class ProgramaUpdateSchema(BaseModel):
    """Campos editáveis pelo administrador."""

    status: str | None = None
    justificativa_status: str | None = Field(None, max_length=2000)
    nome: str | None = Field(None, min_length=1, max_length=200)
    origem_sei_processo: str | None = Field(None, max_length=50)
    descricao: str | None = None
    objetivo: str | None = None
    publico_alvo: str | None = None
    orgao_responsavel: str | None = None
    justificativa: str | None = None
    valor_global: float | None = None
    plano_codigo: str | None = None
    instituicao_id: str | None = None
    instituicao_label: str | None = None
    instituicao_cnpj: str | None = None
    pessoa_id: str | None = None
    representante: RepresentanteUpdateSchema | None = None
    atributos_cadastrais: dict[str, Any] | None = None
