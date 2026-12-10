from pydantic import BaseModel


class OpcaoVinculacaoSchema(BaseModel):
    """DTO mínimo das opções públicas de vínculo: identificação e posição na hierarquia."""

    codigo: str
    nome: str
    diretoria_id: str | None = None
    plano_codigo: str | None = None
    abrangencia: str | None = None
    plano_geral_codigo: str | None = None
    plano_geral_nome: str | None = None
    unidades_espaciais: list[str] | None = None
