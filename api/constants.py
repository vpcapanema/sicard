"""Constantes de domínio compartilhadas pela API SLT."""
from __future__ import annotations

# Níveis de demanda (demandas.dom_tipo_demanda). Espelha a seed da migração 015.
TIPO_DEMANDA_COD_TO_ID: dict[str, int] = {"plano": 1, "programa": 2, "projeto": 3}
TIPO_DEMANDA_ID_TO_COD: dict[int, str] = {v: k for k, v in TIPO_DEMANDA_COD_TO_ID.items()}

TIPOS_DEMANDA = tuple(TIPO_DEMANDA_COD_TO_ID)

# Prefixos de código legível gerados automaticamente. Plano e programa são
# necessariamente institucionais; projeto também pode ser demanda privada.
CODIGO_PREFIX_PLANO = "I-PLA"
CODIGO_PREFIX_PROGRAMA = "I-PRO"
CODIGO_PREFIX_PROJETO_INSTITUCIONAL = "I-PRJ"
CODIGO_PREFIX_PROJETO_PRIVADA = "P-PRJ"

# Registros sentinela do banco — pais fictícios quando não há vínculo institucional
CODIGO_PLANO_OUTROS = "PLANO-OUTROS"
CODIGO_PROGRAMA_OUTROS = "PROG-OUTROS"
NOME_PLANO_OUTROS = "Outros planos"
NOME_PROGRAMA_OUTROS = "Outros programas"
CODIGOS_SENTINELA_HIERARQUIA = frozenset({CODIGO_PLANO_OUTROS, CODIGO_PROGRAMA_OUTROS})

# Representante fictício do sistema (registros sentinela PLANO-OUTROS / PROG-OUTROS)
SISTEMA_SIGMA_PESSOA_ID = "00000000-0000-0000-0000-000000000001"
SISTEMA_REPRESENTANTE_NOME = "Sistema SLT"
SISTEMA_REPRESENTANTE_EMAIL = "sistema@slt.local"

# Status — fases do ciclo de vida (demandas.dom_status_demanda.fase)
STATUS_FASE_CADASTRO_ANALISE = "cadastro_analise"
STATUS_FASE_HIERARQUIZACAO = "hierarquizacao"
STATUS_FASE_EXECUCAO = "execucao"

STATUS_INICIAL_DEMANDA = "analise_em_avaliacao"
STATUS_POS_APROVACAO = "analise_aprovada"
STATUS_REPROVACAO = "analise_reprovada"
# Confirmação do universo da análise (módulo de configuração) move a demanda
# de "aprovada" para "em análise multicritério" — todo o Bloco 2 vive neste status.
STATUS_EM_HIERARQUIZACAO = "hierarq_em_andamento"
STATUS_HIERARQUIZACAO_COMPLEMENTACAO = "hierarq_aguardando_complementacao"

# Origens permitidas para POST /aprovar (handoff → aprovada)
STATUS_PRE_APROVACAO = frozenset({"analise_em_avaliacao"})
STATUS_PRE_REPROVACAO = frozenset({"analise_em_avaliacao"})

# Universo AHP comparável (aprovada, em análise multicritério ou já hierarquizada/salva)
STATUS_UNIVERSO_AHP = frozenset(
    {"analise_aprovada", "hierarq_em_andamento", "hierarq_aguardando_complementacao", "hierarq_finalizada",
     "hierarq_homologada", "hierarq_publicada"}
)

# Rótulos de exibição por tipo (plano / programa / projeto) — Camada 2 e pós-hierarquizado
_STATUS_T = ("plano", "programa", "projeto")


def _rotulos_tipo(*, plano: str, programa: str, projeto: str) -> dict[str, str]:
    return {"plano": plano, "programa": programa, "projeto": projeto}


STATUS_ROTULOS_POR_TIPO: dict[str, dict[str, str]] = {
    "hierarq_aguardando_complementacao": _rotulos_tipo(
        plano="Plano em análise multicritério: aguardando complementação de atributos",
        programa="Programa em análise multicritério: aguardando complementação de atributos",
        projeto="Projeto em análise multicritério: aguardando complementação de atributos",
    ),
    "hierarq_em_andamento": _rotulos_tipo(
        plano="Plano em análise multicritério",
        programa="Programa em análise multicritério",
        projeto="Projeto em análise multicritério",
    ),
    "hierarq_finalizada": _rotulos_tipo(
        plano="Plano com análise multicritério concluída",
        programa="Programa com análise multicritério concluída",
        projeto="Projeto com análise multicritério concluída",
    ),
    "hierarq_ranqueada": _rotulos_tipo(
        plano="Plano com resultados publicados",
        programa="Programa com resultados publicados",
        projeto="Projeto com resultados publicados",
    ),
    "hierarq_homologada": _rotulos_tipo(
        plano="Plano homologado", programa="Programa homologado", projeto="Projeto homologado",
    ),
    "hierarq_publicada": _rotulos_tipo(
        plano="Plano publicado", programa="Programa publicado", projeto="Projeto publicado",
    ),
    "hierarq_suspensa": _rotulos_tipo(
        plano="Plano suspenso na análise multicritério",
        programa="Programa suspenso na análise multicritério",
        projeto="Projeto suspenso na análise multicritério",
    ),
    "hierarq_retirada": _rotulos_tipo(
        plano="Plano retirado do ranking",
        programa="Programa retirado do ranking",
        projeto="Projeto retirado do ranking",
    ),
    "exec_em_execucao": _rotulos_tipo(
        plano="Plano em execução",
        programa="Programa em execução",
        projeto="Projeto em execução",
    ),
    "exec_suspensa": _rotulos_tipo(
        plano="Plano com execução suspensa",
        programa="Programa com execução suspensa",
        projeto="Projeto com execução suspensa",
    ),
    "exec_finalizada": _rotulos_tipo(
        plano="Plano finalizado",
        programa="Programa finalizado",
        projeto="Projeto finalizado",
    ),
    "exec_cancelada": _rotulos_tipo(
        plano="Plano cancelado",
        programa="Programa cancelado",
        projeto="Projeto cancelado",
    ),
}

STATUS_ROTULOS = {
    "hierarq_em_andamento": "Em análise multicritério",
    "hierarq_aguardando_complementacao": "Em análise multicritério — aguardando complementação",
    "hierarq_finalizada": "Análise multicritério concluída",
    "hierarq_homologada": "Resultados homologados",
    "hierarq_publicada": "Resultados publicados",
    "hierarq_ranqueada": "Resultados publicados",
    "hierarq_suspensa": "Análise multicritério suspensa",
    "hierarq_retirada": "Retirada da análise multicritério",
}


def rotulo_status_demanda(
    *,
    codigo: str,
    nome: str,
    tipo: str | None = None,
) -> str:
    """Rótulo amigável: Fase 1 usa ``nome`` do banco; demais fases usam prefixo por tipo."""
    if tipo and tipo in _STATUS_T:
        tipado = STATUS_ROTULOS_POR_TIPO.get(codigo, {}).get(tipo)
        if tipado:
            return tipado
    return STATUS_ROTULOS.get(codigo, nome)
