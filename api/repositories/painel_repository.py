"""Acesso a dados — itens exibidos nos painéis de acompanhamento (mapa + sidebar)."""
from __future__ import annotations

from typing import Any

from api.db.connection import get_connection

_ABRANGENCIA_GEO = """
    CASE
        WHEN {alias}.geometria IS NOT NULL THEN ST_AsGeoJSON(ST_Transform({alias}.geometria,4326))::jsonb
    END AS geometria_geojson,
    ST_Y(ST_Centroid(ST_Transform({alias}.geometria,4326))) AS latitude,
    ST_X(ST_Centroid(ST_Transform({alias}.geometria,4326))) AS longitude,
    abr.abrangencia_nomes
"""

_PLANOS_SQL = f"""
    SELECT
        p.codigo,
        p.id::text AS demanda_id,
        'plano'::text AS tipo,
        p.status,
        p.criado_em,
        p.nome,
        p.descricao,
        p.dados_origem,
        p.diretoria_id,
        NULL::text AS plano_id,
        NULL::text AS plano_codigo,
        NULL::text AS plano_nome,
        NULL::uuid AS programa_id,
        NULL::text AS programa_nome,
        p.abrangencia::text AS plano_abrangencia,
        plg.codigo::text AS plano_geral_codigo,
        p.objetivo_estrategico,
        p.responsavel,
        p.vigencia_inicio,
        p.vigencia_fim,
        p.valor_global,
        NULL::uuid AS sigma_instituicao_id,
        NULL::text AS instituicao_nome,
        NULL::text AS instituicao_cnpj,
        NULL::uuid AS sigma_pessoa_id,
        NULL::text AS representante_nome,
        NULL::text AS representante_email,
        NULL::text AS representante_telefone,
        NULL::jsonb AS classificacao,
        NULL::jsonb AS complementos,
        NULL::text AS objetivo,
        NULL::text AS publico_alvo,
        NULL::text AS orgao_responsavel,
        NULL::text AS justificativa,
        {_ABRANGENCIA_GEO.format(alias="p")}
    FROM demandas.plano p
    LEFT JOIN demandas.plano plg ON plg.id = p.plano_geral_id
    LEFT JOIN LATERAL (
        SELECT array_agg(ue.nome ORDER BY ue.nome) AS abrangencia_nomes
        FROM demandas.plano_unidade_espacial pu
        JOIN geo.unidade_espacial ue ON ue.id = pu.unidade_espacial_id
        WHERE pu.plano_id = p.id
    ) abr ON true
    WHERE p.ativo
    ORDER BY p.criado_em DESC
"""

_PROGRAMAS_SQL = f"""
    SELECT
        pg.codigo,
        pg.id::text AS demanda_id,
        'programa'::text AS tipo,
        pg.status,
        pg.criado_em,
        pg.nome,
        pg.descricao,
        pg.dados_origem,
        pl.diretoria_id,
        pl.codigo AS plano_id,
        pl.codigo AS plano_codigo,
        pl.nome AS plano_nome,
        pg.id AS programa_id,
        pg.nome AS programa_nome,
        NULL::text AS plano_abrangencia,
        NULL::text AS plano_geral_codigo,
        NULL::text AS objetivo_estrategico,
        NULL::text AS responsavel,
        NULL::date AS vigencia_inicio,
        NULL::date AS vigencia_fim,
        pg.valor_global,
        NULL::uuid AS sigma_instituicao_id,
        NULL::text AS instituicao_nome,
        NULL::text AS instituicao_cnpj,
        NULL::uuid AS sigma_pessoa_id,
        NULL::text AS representante_nome,
        NULL::text AS representante_email,
        NULL::text AS representante_telefone,
        NULL::jsonb AS classificacao,
        NULL::jsonb AS complementos,
        pg.objetivo,
        pg.publico_alvo,
        pg.orgao_responsavel,
        pg.justificativa,
        {_ABRANGENCIA_GEO.format(alias="pg")}
    FROM demandas.programa pg
    LEFT JOIN demandas.plano pl ON pl.id = pg.plano_id
    LEFT JOIN LATERAL (
        SELECT array_agg(ue.nome ORDER BY ue.nome) AS abrangencia_nomes
        FROM demandas.programa_unidade_espacial pgu
        JOIN geo.unidade_espacial ue ON ue.id = pgu.unidade_espacial_id
        WHERE pgu.programa_id = pg.id
    ) abr ON true
    WHERE pl.ativo IS NOT FALSE
    ORDER BY pg.criado_em DESC
"""

_PROJETOS_SQL = """
    SELECT
        d.codigo,
        d.id::text AS demanda_id,
        'projeto'::text AS tipo,
        d.status,
        d.criado_em,
        d.nome,
        d.descricao,
        d.dados_origem,
        d.diretoria_id,
        d.plano_id,
        NULL::text AS plano_codigo,
        NULL::text AS plano_nome,
        d.programa_id,
        NULL::text AS programa_nome,
        NULL::text AS plano_abrangencia,
        NULL::text AS plano_geral_codigo,
        NULL::text AS objetivo_estrategico,
        NULL::text AS responsavel,
        d.vigencia_inicio,
        d.vigencia_fim,
        d.valor_global,
        d.sigma_instituicao_id,
        d.instituicao_nome,
        d.instituicao_cnpj,
        d.sigma_pessoa_id,
        d.representante_nome,
        d.representante_email,
        d.representante_telefone,
        d.classificacao,
        d.complementos,
        NULL::text AS objetivo,
        NULL::text AS publico_alvo,
        NULL::text AS orgao_responsavel,
        NULL::text AS justificativa,
        CASE
            WHEN d.geometria IS NULL THEN NULL
            ELSE ST_AsGeoJSON(ST_Transform(d.geometria,4326))::jsonb
        END AS geometria_geojson,
        d.latitude,
        d.longitude,
        NULL::text[] AS abrangencia_nomes
    FROM demandas.projeto d
    ORDER BY d.criado_em DESC
"""


def _sem_coordenadas(query: str, alias: str) -> str:
    return query.replace(
        f"ST_AsGeoJSON(ST_Transform({alias}.geometria,4326))::jsonb",
        f"jsonb_build_object('type', replace(ST_GeometryType({alias}.geometria), 'ST_', ''), 'coordinates', NULL)",
    )


def geometrias_json() -> str:
    """GeoJSON exato, serializado no banco sem reconstruir coordenadas em Python.

    Mesma abrangencia do painel publico existente; nenhum atributo cadastral.
    """
    query = """
        SELECT COALESCE(json_object_agg(codigo, ST_AsGeoJSON(ST_Transform(geometria,4326))::json), '{}'::json)::text AS dados
        FROM (
            SELECT codigo, geometria FROM demandas.plano
            UNION ALL SELECT codigo, geometria FROM demandas.programa
            UNION ALL SELECT codigo, geometria FROM demandas.projeto
        ) s WHERE geometria IS NOT NULL
    """
    with get_connection() as conn:
        return conn.execute(query).fetchone()["dados"]


def geometrias_versao() -> str:
    """Impressão digital exata das geometrias do painel, calculada no banco.

    Custa uma fração da serialização completa e muda com qualquer vértice,
    inclusão ou remoção; serve de chave de cache e de ETag.
    """
    query = """
        SELECT md5(COALESCE(string_agg(codigo || ':' || md5(ST_AsEWKB(geometria)), ',' ORDER BY codigo), '')) AS versao
        FROM (
            SELECT codigo, geometria FROM demandas.plano
            UNION ALL SELECT codigo, geometria FROM demandas.programa
            UNION ALL SELECT codigo, geometria FROM demandas.projeto
        ) s WHERE geometria IS NOT NULL
    """
    with get_connection() as conn:
        return conn.execute(query).fetchone()["versao"]


def list_all(*, incluir_geometria: bool = True) -> list[dict[str, Any]]:
    """Lista planos, programas e projetos com geometria para o mapa."""
    with get_connection() as conn:
        planos = list(conn.execute(_PLANOS_SQL if incluir_geometria else _sem_coordenadas(_PLANOS_SQL, "p")).fetchall())
        programas = list(conn.execute(_PROGRAMAS_SQL if incluir_geometria else _sem_coordenadas(_PROGRAMAS_SQL, "pg")).fetchall())
        projetos = list(conn.execute(_PROJETOS_SQL if incluir_geometria else _sem_coordenadas(_PROJETOS_SQL, "d")).fetchall())
        resultados = conn.execute("""
            SELECT h.codigo, h.nome, h.status, h.tipo_demanda_id, h.atualizado_em,
                   h.matriz_id, h.ranking, h.dados_hierarquizacao,
                   h.relatorio_fase1, h.relatorio_fase2, h.relatorio_fase3, h.relatorio_consolidado,
                   g.nome AS grupo_nome, g.codigo AS grupo_codigo, g.objetos AS grupo_objetos,
                   h.dados_hierarquizacao->'cabecalho_grupo'->'sintese' AS sintese,
                   h.dados_hierarquizacao->'cabecalho_grupo'->'relatorios' AS relatorios
            FROM hierarquizacao_demandas.hierarquizacao_portfolio h
            JOIN demandas.grupos_demandas g ON g.id = h.grupo_demanda_id
            ORDER BY h.criado_em DESC, h.codigo
        """).fetchall()
    demandas = planos + programas + projetos
    codigos_atuais = {demanda["demanda_id"]: demanda["codigo"] for demanda in demandas}
    por_demanda: dict[tuple[int, str], list[dict[str, Any]]] = {}
    for resultado in resultados:
        dados = resultado["dados_hierarquizacao"] or {}
        # Compartilha o documento da rodada em memória, preservando o resultado individual.
        for objeto in dados.get("objetos") or []:
            cab = objeto.get("cabecalho_objeto") or {}
            codigo_atual = codigos_atuais.get(str(cab.get("demanda_id")))
            codigo = codigo_atual if codigo_atual is not None else cab.get("codigo")
            if codigo is not None:
                chave = (resultado["tipo_demanda_id"], codigo)
                por_demanda.setdefault(chave, []).append({
                    **resultado,
                    "objeto": {"cabecalho_objeto": {"codigo": codigo}, "hierarquizacao": objeto.get("hierarquizacao")},
                })
    tipos = {"plano": 1, "programa": 2, "projeto": 3}
    return [
        {**row, "hierarquizacoes": por_demanda.get((tipos[row["tipo"]], row["codigo"]), [])}
        for row in demandas
    ]


def list_filter_metadata() -> list[dict[str, Any]]:
    """Campos dos seis filtros, sem geometria, descrições ou dados pessoais.

    A projeção externa deixa o PostgreSQL eliminar os cálculos espaciais das
    consultas compartilhadas, mantendo as mesmas relações e valores do painel.
    """
    projection = """codigo AS id, tipo, status, nome, plano_id, plano_codigo,
        plano_nome, programa_id::text AS programa_id, programa_nome,
        plano_abrangencia, plano_geral_codigo,
        COALESCE(abrangencia_nomes, ARRAY[]::text[]) AS abrangencia,
        sigma_instituicao_id::text AS instituicao_id, instituicao_nome AS instituicao_label"""
    query = " UNION ALL ".join(
        f"SELECT {projection} FROM ({sql}) AS dados"
        for sql in (_PLANOS_SQL, _PROGRAMAS_SQL, _PROJETOS_SQL)
    )
    with get_connection() as conn:
        return list(conn.execute(query).fetchall())


def estatisticas_operador(usuario_id: str) -> dict[str, int]:
    """Agrega registros protocolados pela conta SIGMA autenticada."""
    query = """
        WITH registros AS (
            SELECT codigo, status, aprovado_em
            FROM demandas.plano
            WHERE criado_por = %(usuario_id)s
            UNION ALL
            SELECT codigo, status, aprovado_em
            FROM demandas.programa
            WHERE criado_por = %(usuario_id)s
            UNION ALL
            SELECT codigo, status, aprovado_em
            FROM demandas.projeto
            WHERE criado_por = %(usuario_id)s
        )
        SELECT
            count(*)::int AS protocoladas,
            count(*) FILTER (WHERE aprovado_em IS NOT NULL)::int AS aprovadas,
            count(*) FILTER (WHERE status = 'analise_em_avaliacao')::int AS em_analise,
            count(*) FILTER (WHERE aprovado_em IS NOT NULL OR status IN ('analise_aprovada', 'analise_reprovada') OR a.decisao IS NOT NULL)::int AS analises_concluidas,
            count(*) FILTER (WHERE aprovado_em IS NOT NULL OR status NOT IN ('analise_rascunho', 'rascunho') OR a.id IS NOT NULL)::int AS analises_total
        FROM registros r
        LEFT JOIN demandas.analise_demanda a ON a.demanda_codigo = r.codigo
    """
    with get_connection() as conn:
        row = conn.execute(query, {"usuario_id": usuario_id}).fetchone()
    return {
        "aprovadas": int(row["aprovadas"]),
        "protocoladas": int(row["protocoladas"]),
        "em_analise": int(row["em_analise"]),
        "analises_concluidas": int(row["analises_concluidas"]),
        "analises_total": int(row["analises_total"]),
    }
