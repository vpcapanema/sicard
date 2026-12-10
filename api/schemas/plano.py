"""Schemas Pydantic — contrato HTTP de planos (nível 1)."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from api.schemas.demanda import GeometriaSchema, RepresentanteSchema, RepresentanteUpdateSchema


class InstituicaoFormSchema(BaseModel):
    """Instituição interessada (origem SIGMA)."""

    instituicao_id: str
    instituicao_label: str | None = None
    instituicao_cnpj: str | None = None
    instituicao_razao_social: str | None = None
    instituicao_nome_fantasia: str | None = None


class ResponsavelPlanoSchema(BaseModel):
    """Instituição (SIGMA) responsável pela execução do plano."""

    instituicao_id: str
    instituicao_label: str | None = None
    instituicao_cnpj: str | None = None


class PlanoCreateSchema(BaseModel):
    """Payload de cadastro de um plano (nível 1 — interno)."""

    codigo: str | None = Field(
        None,
        max_length=64,
        description="Ignorado na criação — o servidor gera I-PLA-XXXXXXXX",
    )
    tipo_demandante: Literal["institucional"] = "institucional"
    diretoria_id: str
    nome: str = Field(..., min_length=1, max_length=200)
    origem_sei_processo: str | None = Field(None, max_length=50)
    descricao: str = Field(..., min_length=1)
    objetivo_estrategico: str | None = None
    responsavel: str | None = None
    abrangencia: Literal["multisetorial", "setorial"] = "multisetorial"
    plano_geral_codigo: str | None = Field(None, description="Plano geral (multisetorial); obrigatório no plano setorial")
    responsaveis: list[ResponsavelPlanoSchema] = Field(default_factory=list)
    instituicao_id: str
    instituicao_label: str | None = None
    instituicao_cnpj: str | None = None
    instituicao_razao_social: str | None = None
    instituicao_nome_fantasia: str | None = None
    pessoa_id: str | None = None
    representante: RepresentanteSchema
    vigencia_inicio: str | None = None
    vigencia_fim: str | None = None
    valor_global: float | None = None
    unidades_espaciais: list[str] = Field(default_factory=list)
    geometria: GeometriaSchema | None = Field(
        None, description="Geometria desenhada em tela; quando ausente, usa-se a união das unidades espaciais"
    )
    dados_origem: dict[str, Any] | None = None
    atributos_cadastrais: dict[str, Any] = Field(default_factory=dict)


class PlanoResponseSchema(BaseModel):
    """Resposta no formato consumido pela área administrativa."""

    id: str
    tipo_demandante: Literal["institucional"] = "institucional"
    status: str
    ativo: bool = True
    abrangencia: str = "multisetorial"
    plano_geral_codigo: str | None = None
    plano_geral_nome: str | None = None
    responsaveis: list[ResponsavelPlanoSchema] = Field(default_factory=list)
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
    diretoria_id: str
    nome: str
    origem_sei_processo: str | None = Field(None, max_length=50)
    descricao: str | None = None
    objetivo_estrategico: str | None = None
    responsavel: str | None = None
    instituicao_id: str | None = None
    instituicao_label: str | None = None
    instituicao_cnpj: str | None = None
    instituicao_razao_social: str | None = None
    instituicao_nome_fantasia: str | None = None
    pessoa_id: str | None = None
    representante: RepresentanteSchema | None = None
    vigencia_inicio: str | None = None
    vigencia_fim: str | None = None
    valor_global: float | None = None
    unidades_espaciais: list[str] = Field(default_factory=list)
    dados_origem: dict[str, Any] | None = None
    atributos_cadastrais: dict[str, Any] = Field(default_factory=dict)


class PlanoUpdateSchema(BaseModel):
    """Campos editáveis pelo administrador."""

    status: str | None = None
    justificativa_status: str | None = Field(None, max_length=2000)
    nome: str | None = Field(None, min_length=1, max_length=200)
    origem_sei_processo: str | None = Field(None, max_length=50)
    descricao: str | None = None
    diretoria_id: str | None = None
    objetivo_estrategico: str | None = None
    responsavel: str | None = None
    responsaveis: list[ResponsavelPlanoSchema] | None = None
    vigencia_inicio: str | None = None
    vigencia_fim: str | None = None
    valor_global: float | None = None
    instituicao_id: str | None = None
    instituicao_label: str | None = None
    instituicao_cnpj: str | None = None
    pessoa_id: str | None = None
    representante: RepresentanteUpdateSchema | None = None
    atributos_cadastrais: dict[str, Any] | None = None
