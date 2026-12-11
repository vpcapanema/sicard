"""Motor da espinha dorsal de hierarquização.

Fase 1 filtra elegibilidade territorial; Fase 2 extrai favorabilidade; Fase 3
normaliza atributos do objeto; a síntese preserva todas as saídas e combina apenas
as fases quantitativas. Os produtores geoespaciais permanecem independentes.
"""

from __future__ import annotations

import secrets
import unicodedata
import uuid
import math
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

from api.constants import (
    TIPO_DEMANDA_COD_TO_ID,
    TIPO_DEMANDA_ID_TO_COD,
    STATUS_EM_HIERARQUIZACAO,
    STATUS_HIERARQUIZACAO_COMPLEMENTACAO,
    STATUS_POS_APROVACAO,
)
from api.exceptions import (
    ConfigMulticriterioNotFoundError,
    DemandaValidationError,
    HierarquizacaoNotFoundError,
)
from api.matriz_colunas import extrair_colunas
from api.services.pesos_homologados import mapa_pesos
from api.services import matrizes_criterios
from api.services.elegibilidade_sintese import indice_risco_ambiental
from api.services.atributos_hierarquizacao import (
    VINCULOS_CADASTRAIS, remover_resultados_fase3, vazio,
    colunas_da_hierarquizacao, pendencias, configuracao_fase3_desatualizada,
)
from api.services.campos_demanda import mesclar_atributos_nativos
from api.repositories import camada_geoespacial_repository as camada_repo
from api.repositories import agrupamento_demanda_repository
from api.repositories import config_multicriterio_repository as config_repo
from api.repositories import hierarquizacao_repository as repo
from api.repositories import sigma_usuario_repository
from api.repositories import dominio_repository
from api.schemas.hierarquizacao import (
    HierarquizacaoCreateSchema,
    HierarquizacaoFase1ExecutarSchema,
    HierarquizacaoFase1UpdateSchema,
    HierarquizacaoFase2ExecutarSchema,
    HierarquizacaoFase3AtributosSchema,
    HierarquizacaoFase3ExecutarSchema,
    HierarquizacaoResponseSchema,
    HierarquizacaoSinteseSchema,
    HierarquizacaoUpdateSchema,
)

_STATUS = {"em_julgamento", "calculada", "homologada", "arquivada"}


def _iso(v: Any) -> str | None:
    return (
        v.isoformat()
        if isinstance(v, datetime)
        else (str(v) if v is not None else None)
    )


def _uuid(v: str | None) -> str | None:
    try:
        return str(uuid.UUID(v)) if v else None
    except (ValueError, TypeError):
        return None


_nomes_cache: dict[str, str] = {}


def _nomes_usuarios(ids: list[str | None]) -> dict[str, str]:
    """Resolve UUIDs de usuário para nomes (via SIGMA), com cache em memória."""
    pendentes = [i for i in {x for x in ids if x} if i not in _nomes_cache]
    if pendentes:
        try:
            _nomes_cache.update(sigma_usuario_repository.nomes_por_ids(pendentes))
        except Exception:
            pass
    return {i: _nomes_cache[i] for i in ids if i and i in _nomes_cache}


def _codigo() -> str:
    return f"HIER-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}-{secrets.token_hex(2).upper()}"


def _response(row: dict[str, Any]) -> HierarquizacaoResponseSchema:
    tid = row.get("tipo_demanda_id")
    tipo_demanda = TIPO_DEMANDA_ID_TO_COD.get(tid) if isinstance(tid, int) else None
    dados_hierarquizacao = deepcopy(row.get("dados_hierarquizacao") or {})
    if (dados_hierarquizacao.get("comparacao_colaborativa") or {}).get("analise_homologada_id"):
        try:
            dados_hierarquizacao["comparacao_colaborativa"]["pesos_por_atributo"] = mapa_pesos(dados_hierarquizacao)
        except DemandaValidationError as exc:
            dados_hierarquizacao["comparacao_colaborativa"]["erro_vinculo_pesos"] = str(exc)
    homologado_por = str(row["homologado_por"]) if row.get("homologado_por") else None
    criado_por = str(row["criado_por"]) if row.get("criado_por") else None
    nomes = _nomes_usuarios([homologado_por, criado_por])
    return HierarquizacaoResponseSchema(
        matriz_id=str(row["matriz_id"]) if row.get("matriz_id") else None,
        id=str(row["id"]),
        codigo=row["codigo"],
        config_id=str(row["config_id"]) if row.get("config_id") else None,
        config_codigo=row.get("config_codigo"),
        julgamento_id=str(row["julgamento_id"]) if row.get("julgamento_id") else None,
        nome=row["nome"],
        descricao=row.get("descricao"),
        tipo_demanda=tipo_demanda,
        tipo_demanda_id=tid,
        grupo_id=row.get("grupo_id"),
        grupo_demanda_id=str(row["grupo_demanda_id"]) if row.get("grupo_demanda_id") else None,
        grupo_demanda_codigo=row.get("grupo_demanda_codigo"),
        status=row["status"],
        objetos=[dict(o.get("cabecalho_objeto") or o) for o in dados_hierarquizacao["objetos"]]
        if isinstance(dados_hierarquizacao.get("objetos"), list) else row.get("objetos") or [],
        julgamento_projetos=row.get("julgamento_projetos"),
        pesos_projetos=row.get("pesos_projetos"),
        ranking=row.get("ranking"),
        dados_hierarquizacao=dados_hierarquizacao,
        relatorio_fase1=row.get("relatorio_fase1") or {},
        relatorio_fase2=row.get("relatorio_fase2") or {},
        relatorio_fase3=row.get("relatorio_fase3") or {},
        relatorio_consolidado=row.get("relatorio_consolidado") or {},
        criadoEm=_iso(row.get("criado_em")) or "",
        atualizadoEm=_iso(row.get("atualizado_em")) or "",
        homologadoEm=_iso(row.get("homologado_em")),
        homologadoPor=homologado_por,
        criadoPor=criado_por,
        homologadoPorNome=nomes.get(homologado_por) if homologado_por else None,
        criadoPorNome=nomes.get(criado_por) if criado_por else None,
    )


def relatorio_pdf_fase3(codigo: str, *, com_nome: bool = False) -> bytes | tuple[str, bytes]:
    from api.nome_arquivo import nome_arquivo
    from api.services.relatorio_fase3_pdf import documento
    row = _carregar(codigo)
    if configuracao_fase3_desatualizada(row):
        raise ValueError('Os critérios da Fase 3 mudaram. Recalcule antes de emitir o relatório.')
    dados = documento(row)
    if com_nome:
        return nome_arquivo(row.get('nome'), 'relatorio fase 3', 'pdf', referencia=codigo), dados
    return dados


def _carregar(codigo: str) -> dict[str, Any]:
    row = repo.get_by_codigo(codigo)
    if not row:
        raise HierarquizacaoNotFoundError(codigo)
    return row


def nome_registro(codigo: str) -> str:
    row = repo.get_by_codigo(codigo)
    return (row or {}).get('nome') or codigo


_ANALISE_DA_FASE = {1: ('elegibilidade', 'elegibilidade_territorial'), 2: ('favorabilidade', 'favorabilidade_territorial')}
GRUPO_RISCO = 'risco_ambiental_territorial'
INDICE_RISCO = 'indice_de_risco_ambiental_e_territorial'
STATUS_SEM_ALTERACAO = {'homologada', 'arquivada'}


def registrar_saida_geoespacial(codigo: str, fase: int, resultado: dict, dono, relatorio: dict | None = None) -> None:
    """Registra, em relatorio_fase{N}, a execução geoespacial (e o PDF, quando houver). Acumula o histórico."""
    from api.db.connection import atomic_connection

    chave, camada = _ANALISE_DA_FASE[fase]
    coluna = f'relatorio_fase{fase}'
    with atomic_connection():
        row = repo.get_by_codigo(codigo, for_update=True)
        if not row:
            raise ValueError(f'A hierarquização {codigo} não foi encontrada para registrar a saída {resultado["arquivo"]}.')
        registro = deepcopy(row.get(coluna) or {})
        analises = registro.setdefault('analises_geoespaciais', [])
        if not isinstance(analises, list) or any(not isinstance(a, dict) or 'arquivo' not in a or 'sha256' not in a for a in analises):
            raise ValueError('O registro de análises geoespaciais desta hierarquização possui estrutura inválida.')
        analise = next((a for a in analises if a['arquivo'] == resultado['arquivo']
                        and a['sha256'] == resultado['sha256']), None)
        if analise is None:
            analise = {
                'arquivo': resultado['arquivo'], 'sha256': resultado['sha256'],
                'camada': camada, 'lote_id': resultado.get('lote_id'),
                'concluido_em': resultado.get('concluido_em'),
                'registrado_em': datetime.now(timezone.utc).isoformat(), 'registrado_por': str(dono),
                'entrada': resultado[chave]['entrada'],
                'bases': resultado[chave]['campos'],
            }
            analises.append(analise)
        if relatorio is not None:
            analise['relatorio'] = relatorio
        repo.update(codigo, {coluna: registro})


def registrar_saida_geoespacial_fase1(codigo: str, resultado: dict, dono, relatorio: dict | None = None) -> None:
    registrar_saida_geoespacial(codigo, 1, resultado, dono, relatorio)


def _atributo_risco(base_id: str, camada: str) -> dict[str, Any]:
    """Critério da Fase 3 gerado por uma camada de risco sobreposta na Fase 1: área sobreposta, em hectares."""
    ident = f'risco_area:{base_id}'
    return {
        'atributo_id': ident, 'nome_coluna': ident, 'criterio': f'Sobreposição com {camada}',
        'tipo_dado': 'numerico', 'unidade': 'ha', 'direcao': 'menor_melhor', 'origem': 'fase1_risco_area',
        'grupo_atributo': GRUPO_RISCO, 'valor_minimo': 0, 'escala_absoluta': True,
    }


def _atributo_indice_risco() -> dict[str, Any]:
    return {
        'atributo_id': INDICE_RISCO, 'nome_coluna': INDICE_RISCO,
        'criterio': 'Índice de risco ambiental e territorial',
        'tipo_dado': 'numerico', 'unidade': '0–1', 'direcao': 'maior_melhor',
        'origem': 'fase1_resumo_elegibilidade', 'grupo_atributo': GRUPO_RISCO,
        'valor_minimo': 0, 'valor_maximo': 1,
    }


def _por_camada(itens: list[dict[str, Any]], bases: list[dict[str, Any]], total: float, camadas: dict[str, str]) -> dict[str, Any]:
    resumo = {base['id']: {'camada': camadas[base['id']], 'area_m2': 0.0, 'area_ha': 0.0, 'percentual': 0.0, 'feicoes': 0}
              for base in bases}
    for item in itens:
        r = resumo[item['criterio_id']]
        r['area_m2'] += item['area_m2']
        r['feicoes'] += 1
    for r in resumo.values():
        r['area_ha'] = r['area_m2'] / 1e4
        r['percentual'] = r['area_m2'] / total * 100 if total else 0.0
    return resumo


def _fase1_da_demanda(linha: dict[str, Any], bases: list[dict[str, Any]], camadas: dict[str, str],
                      execucao: dict[str, Any], anterior: dict[str, Any]) -> dict[str, Any]:
    papel = {base['id']: base['papel'] for base in bases}
    itens = {'restricao': [], 'risco': []}
    for s in linha['sobreposicoes']:
        itens[s['papel']].append({
            'criterio_id': s['base_id'], 'criterio_nome': camadas[s['base_id']], 'camada_origem': camadas[s['base_id']],
            'nome': s['nome'], 'feicao_id': s['id'], 'identificador': s['identificador'], 'tipo': s['papel'],
            'area_m2': s['area_m2'], 'area_ha': s['area_m2'] / 1e4, 'percentual': s['percentual'],
        })
    restricoes, riscos = itens['restricao'], itens['risco']
    f1 = _fase1_vazia()
    f1.update({
        'executada': True,
        'status_fase1': 'restrito' if restricoes else 'apto_com_ressalva' if riscos else 'apto',
        'alertas_fase1': ([f'{len(restricoes)} restrição(ões) territorial(is) identificada(s). Objeto segregado do ranking ordinário.']
                          if restricoes else []) + ([f'{len(riscos)} risco(s) territorial(is) identificado(s).'] if riscos else []),
        'restricao': {'encontrada': bool(restricoes), 'resultado': 'Com restrição' if restricoes else 'Sem restrição',
                      'intersecoes': restricoes},
        'risco': {'avaliado': True, 'encontrado': bool(riscos), 'resultado': 'Com risco' if riscos else 'Sem risco',
                  'intersecoes': riscos},
        'restricoes_intersectadas': restricoes, 'riscos_intersectados': riscos,
        'geometria_ou_area_afetada': {'tipo': 'Polygon', 'area_total_m2': linha['area_total_m2'],
                                      'quantidade_intersecoes': len(restricoes) + len(riscos)},
        'sobreposicoes_restricao': _por_camada(restricoes, [b for b in bases if papel[b['id']] == 'restricao'],
                                               linha['area_total_m2'], camadas),
        'sobreposicoes_risco': _por_camada(riscos, [b for b in bases if papel[b['id']] == 'risco'],
                                           linha['area_total_m2'], camadas),
        'execucao': execucao,
    })
    # Demandas com restrição não entram no Resumo da Elegibilidade (índice de risco ambiental e territorial).
    risco_m2 = min(linha['area_total_m2'], linha.get('risco_area_m2', sum(i['area_m2'] for i in riscos)))
    f1['resumo_elegibilidade'] = None if restricoes else {
        'camadas_de_risco': [r['camada'] for r in f1['sobreposicoes_risco'].values() if r['feicoes']],
        'area_de_sobreposicao_ha': risco_m2 / 1e4,
        'porcentagem_sobreposta': risco_m2 / linha['area_total_m2'] * 100 if linha['area_total_m2'] else 0.0,
        'indice_de_risco_ambiental_e_territorial': indice_risco_ambiental(risco_m2, linha['area_total_m2']),
    }
    f1['criterios_fase3_sugeridos'] = [_atributo_indice_risco()] if not restricoes else []
    if anterior.get('tratamentos_riscos_fase3'):
        f1['tratamentos_riscos_fase3'] = anterior['tratamentos_riscos_fase3']
    return f1


def _estatisticas(valores: list[tuple[float, float]]) -> dict[str, Any]:
    """Estatísticas descritivas dos índices válidos (índice, área). Consulta; não substitui o índice registrado."""
    if not valores:
        return {'validos': 0}
    indices = sorted(v for v, _ in valores)
    meio = len(indices) // 2
    peso = sum(a for _, a in valores)
    return {'validos': len(indices), 'minimo': indices[0], 'maximo': indices[-1],
            'media': sum(indices) / len(indices),
            'mediana': indices[meio] if len(indices) % 2 else (indices[meio - 1] + indices[meio]) / 2,
            'media_ponderada_area': sum(v * a for v, a in valores) / peso if peso > 0 else None}


def _fase2_da_demanda(linha: dict[str, Any], camadas: dict[str, str], execucao: dict[str, Any],
                      anterior: dict[str, Any], *, agregacao: dict | None = None) -> dict[str, Any]:
    extracao: dict[str, list] = {'grade': [], 'rede': []}
    for s in linha['sobreposicoes']:
        fav = s['favorabilidade']
        extracao[s['papel']].append({
            'base_id': s['base_id'], 'camada': camadas[s['base_id']], 'feicao_id': s['id'], 'feicao': s['nome'],
            'identificador': s['identificador'], 'area_m2': s['area_m2'], 'percentual': s['percentual'],
            'campo_indice': fav['campo_indice'], 'indice': fav['indice'], 'estado_indice': fav['estado_indice'],
            'indice_original': fav['indice_original'], 'campo_classe': fav['campo_classe'],
            'classe': fav['classe'], 'estado_classe': fav['estado_classe'],
        })
    estatisticas = {dim: _estatisticas([(e['indice'], e['area_m2']) for e in itens if e['estado_indice'] == 'valido'])
                    for dim, itens in extracao.items()}
    f2 = {**anterior, 'executada': True, 'metodo_extracao': 'interseção poligonal por área (GDAL/OGR, EPSG:5880)',
          'extracao_por_feicao': extracao, 'estatisticas_por_dimensao': estatisticas, 'execucao': execucao}
    # O índice por dimensão só é registrado quando há um único valor válido; não se agrega sem regra metodológica.
    unicos = {dim: next((e['indice'] for e in itens if e['estado_indice'] == 'valido'), None)
              if sum(e['estado_indice'] == 'valido' for e in itens) == 1 else None for dim, itens in extracao.items()}
    if agregacao is not None:
        from api.services.agregacao_favorabilidade import valores_linha
        unicos = valores_linha(linha, agregacao)
        f2['agregacao'] = {**agregacao, 'unidade': '%' if agregacao['medida'] == 'cv' else 'índice',
                           'ponderacao': 'sem ponderação por área'}
        if linha.get('rasters'):
            f2['extracao_raster'] = linha['rasters']
            f2['agregacao']['regra_raster'] = 'Média ponderada pela área efetiva de interseção das células válidas; NoData excluído.'
            f2['agregacao']['ponderacao'] = 'Por área para raster; medida selecionada sem ponderação para vetor.'
            papeis_raster = {r['papel'] for r in linha['rasters']}
            f2['agregacao']['unidade_por_dimensao'] = {
                papel: 'índice' if papel in papeis_raster else f2['agregacao']['unidade'] for papel in ('grade', 'rede')}
            f2['metodo_extracao'] = 'Recorte de células raster e interseção vetorial (GDAL/OGR, EPSG:5880)'
    else:
        f2.pop('agregacao', None)
    f2['valor_por_dimensao'] = dict(unicos)
    f2['indice_favorabilidade_grade'], f2['indice_favorabilidade_rede'] = unicos['grade'], unicos['rede']
    f2['score_fase2'] = ((unicos['grade'] + unicos['rede']) / 2
                         if unicos['grade'] is not None and unicos['rede'] is not None else None)
    return f2


def registrar_resultado_por_demanda(codigo: str, fase: int, resultado: dict, dono, *, agregacao: dict | None = None) -> dict[str, Any]:
    """Grava o resultado de cada demanda (Fases 1 e 2) em dados_hierarquizacao, no contrato lido pela Fase 3 e pela síntese."""
    from api.services import elegibilidade_relatorio, extracao_atributos_aliases as aliases
    from api.db.connection import atomic_connection

    chave, _ = _ANALISE_DA_FASE[fase]
    auditoria = resultado[chave]
    linhas = elegibilidade_relatorio.resumo_por_demanda(resultado, dono, analise=chave)
    camadas = {c['id']: aliases.camada(c['id'], c['nome'])['nome'] for c in auditoria['campos']}
    execucao = {'arquivo': resultado['arquivo'], 'sha256': resultado['sha256'], 'lote_id': resultado.get('lote_id'),
                'concluido_em': resultado.get('concluido_em'), 'registrado_em': datetime.now(timezone.utc).isoformat()}
    with atomic_connection():
        row = repo.get_by_codigo(codigo, for_update=True)
        if not row:
            raise ValueError(f'A hierarquização {codigo} não foi encontrada para registrar o resultado por demanda.')
        if row.get('status') in STATUS_SEM_ALTERACAO:
            return {'registrado': False, 'motivo': f'Hierarquização {row["status"]}: o resultado por demanda não foi alterado.'}
        dados = deepcopy(row.get('dados_hierarquizacao') or {})
        if fase not in _fases_configuradas(dados):
            return {'registrado': False, 'motivo': f'A Fase {fase} não faz parte desta rodada.'}
        objetos = {str((o.get('cabecalho_objeto') or {}).get('codigo')): o for o in dados.get('objetos', [])}
        sem_vinculo = [str(l.get('codigo_demanda')) for l in linhas if l.get('codigo_demanda') not in objetos]
        if sem_vinculo:
            raise ValueError('Demandas da saída sem correspondência na hierarquização: ' + ', '.join(sem_vinculo) + '.')
        sugeridos: dict[str, dict] = {}
        for linha in linhas:
            h = objetos[linha['codigo_demanda']].setdefault('hierarquizacao', {})
            if fase == 1:
                h['fase_1'] = _fase1_da_demanda(linha, auditoria['campos'], camadas, execucao, h.get('fase_1') or {})
                for sugestao in h['fase_1']['criterios_fase3_sugeridos']:
                    sugeridos[sugestao['atributo_id']] = sugestao
            else:
                h['fase_2'] = _fase2_da_demanda(linha, camadas, execucao, h.get('fase_2') or {}, agregacao=agregacao)
        if fase == 1:
            dados.setdefault('cabecalho_grupo', {})['criterios_fase3_sugeridos'] = list(sugeridos.values())
        remover_resultados_fase3(dados, incluir_fase3=fase == 1)
        alteracoes: dict[str, Any] = {
            'dados_hierarquizacao': dados,
            'relatorio_consolidado': {},
            'ranking': [],
        }
        if fase == 1:
            alteracoes['relatorio_fase3'] = {}
        repo.update(codigo, alteracoes)
    return {'registrado': True, 'demandas': len(linhas)}


def atualizar_nomes_resultado(codigo: str, fase: int, nomes: dict[str, str]) -> None:
    """Aplica os nomes amigáveis confirmados (camadas e feições) ao resultado por demanda já gravado."""
    from api.db.connection import atomic_connection

    chave_fase = f'fase_{fase}'
    with atomic_connection():
        row = repo.get_by_codigo(codigo, for_update=True)
        if not row or row.get('status') in STATUS_SEM_ALTERACAO:
            return
        dados = deepcopy(row.get('dados_hierarquizacao') or {})
        for obj in dados.get('objetos', []):
            f = (obj.get('hierarquizacao') or {}).get(chave_fase) or {}
            if not f.get('executada'):
                continue
            if fase == 1:
                for item in [*f.get('restricoes_intersectadas', []), *f.get('riscos_intersectados', [])]:
                    item['criterio_nome'] = item['camada_origem'] = nomes.get(item['criterio_id'], item['criterio_nome'])
                    item['nome'] = nomes.get(item['feicao_id'], item['nome'])
                for grupo in ('sobreposicoes_restricao', 'sobreposicoes_risco'):
                    for base_id, r in (f.get(grupo) or {}).items():
                        r['camada'] = nomes.get(base_id, r['camada'])
                if f.get('resumo_elegibilidade'):
                    f['resumo_elegibilidade']['camadas_de_risco'] = [
                        r['camada'] for r in f['sobreposicoes_risco'].values() if r['feicoes']]
                f['criterios_fase3_sugeridos'] = [_atributo_indice_risco()] if f.get('resumo_elegibilidade') else []
            else:
                for itens in (f.get('extracao_por_feicao') or {}).values():
                    for e in itens:
                        e['camada'] = nomes.get(e['base_id'], e['camada'])
                        e['feicao'] = nomes.get(e['feicao_id'], e['feicao'])
        if fase == 1:
            sugeridos: dict[str, dict] = {}
            for obj in dados.get('objetos', []):
                for s in ((obj.get('hierarquizacao') or {}).get('fase_1') or {}).get('criterios_fase3_sugeridos', []):
                    sugeridos[s['atributo_id']] = s
            dados.setdefault('cabecalho_grupo', {})['criterios_fase3_sugeridos'] = list(sugeridos.values())
        repo.update(codigo, {'dados_hierarquizacao': dados})


def arquivo_relatorio(codigo: str, tipo: str, arquivo: str) -> tuple[bytes, str]:
    from hashlib import sha256
    from pathlib import PurePosixPath
    from api.services import storage_remoto

    if tipo not in {'fase1', 'fase2', 'fase3', 'consolidado'}:
        raise ValueError('Tipo de relatório inválido.')
    registro = _carregar(codigo).get(f'relatorio_{tipo}') or {}
    for analise in registro.get('analises_geoespaciais', []):
        relatorio = analise.get('relatorio') or {}
        for item in (analise, relatorio, relatorio.get('tabela_resumo') or {}):
            if item.get('arquivo') != arquivo:
                continue
            dados = storage_remoto.baixar(arquivo)
            if not item.get('sha256') or sha256(dados).hexdigest() != item['sha256']:
                raise ValueError('O arquivo no Storage diverge do registrado na hierarquização.')
            return dados, PurePosixPath(arquivo).name
    raise FileNotFoundError('Arquivo não associado a este relatório da hierarquização.')


def _linhas_matriz(matriz: Any) -> list[dict[str, Any]]:
    rows = matriz.get("linhas", []) if isinstance(matriz, dict) else (matriz or [])
    return [r for r in rows if isinstance(r, dict)]


def _valor(row: dict[str, Any], *nomes: str) -> Any:
    lower = {str(k).lower(): v for k, v in row.items()}
    return next((lower[n.lower()] for n in nomes if n.lower() in lower), None)


def _criterios(
    matriz: Any, *, fases_a_executar: list[int] | None = None
) -> tuple[dict[str, Any], dict[str, Any]]:
    f2: dict[str, Any] = {}
    f3: dict[str, Any] = {}
    fase_por_alias = {
        "1": 1, "fase1": 1, "fase_1": 1,
        "elegibilidade": 1, "elegibilidade_territorial": 1,
        "2": 2, "fase2": 2, "fase_2": 2,
        "favorabilidade": 2, "favorabilidade_territorial": 2,
        "3": 3, "fase3": 3, "fase_3": 3,
        "priorizacao": 3, "priorizacao_final": 3,
        "ajuste": 3, "ajuste_de_prioridade": 3, "ajuste_de_prioridades": 3,
        "ajuste_fino": 3, "ajuste_fino_de_prioridade": 3,
    }
    prefixos_fase = (
        ("elegibilidade", 1),
        ("favorabilidade", 2),
        ("priorizacao", 3),
        ("ajuste", 3),
    )

    def _classificar_fase(valor_normalizado: str) -> int | None:
        if not valor_normalizado:
            return None
        if valor_normalizado in fase_por_alias:
            return fase_por_alias[valor_normalizado]
        for prefixo, numero in prefixos_fase:
            if valor_normalizado.startswith(prefixo):
                return numero
        return None
    arquivo = (
        matriz.get("arquivo")
        if isinstance(matriz, dict)
        else None
    ) or "planilha carregada"
    aba = matriz.get("aba") if isinstance(matriz, dict) else None
    localizacao = f"arquivo “{arquivo}”" + (
        f", aba “{aba}”" if aba else ""
    )
    for indice, row in enumerate(_linhas_matriz(matriz), start=2):
        nome = _valor(row, "criterio", "critério", "nome")
        etapa_raw = (
            str(
                _valor(
                    row,
                    "etapa",
                    "etapa da hierarquização",
                    "etapa_hierarquizacao",
                )
                or ""
            ).strip()
        )
        etapa_sem_acento = unicodedata.normalize("NFKD", etapa_raw).encode(
            "ascii", "ignore"
        ).decode("ascii")
        etapa_norm = (
            etapa_sem_acento.lower()
            .replace(" ", "_")
            .replace("-", "_")
        )
        fase = _classificar_fase(etapa_norm)
        if not nome:
            continue
        if fase is None:
            valor_exibido = etapa_raw or "(vazio)"
            raise DemandaValidationError(
                (
                    "Não consegui identificar a fase de um critério na matriz de"
                    " premissas e critérios que você enviou.\n"
                    f"• Arquivo: {localizacao}\n"
                    f"• Linha {indice} da planilha\n"
                    f"• Critério: “{nome}”\n"
                    f"• Coluna Etapa lida: “{valor_exibido}”\n\n"
                    "Como corrigir:\n"
                    "1) Abra a planilha e localize a linha indicada.\n"
                    "2) Na coluna Etapa, escolha um dos três valores aceitos:\n"
                    "   • Elegibilidade territorial — critérios da Fase 1"
                    " (avaliados pelo motor geoespacial).\n"
                    "   • Favorabilidade territorial — município e rede rodoviária — critérios da Fase 2.\n"
                    "   • Análise multicritério por atributos — critérios da Fase 3.\n"
                    "3) Salve o arquivo e reenvie a matriz.\n\n"
                    "Dica: você pode baixar novamente o modelo oficial em"
                    " “Baixar modelo” — a coluna Etapa já vem com validação por"
                    " lista suspensa contendo somente esses três valores."
                ),
                field="matriz.fase",
            )
        if fase == 1:
            continue
        modelo = {
            "criterio": str(nome),
            "valor": None,
            "resultado": None,
            "premissas": row,
        }
        if fase == 2:
            f2[str(nome)] = modelo
        else:
            f3[str(nome)] = modelo
    fases = set([1, 2, 3] if fases_a_executar is None else fases_a_executar)
    if (2 in fases or 3 in fases) and not f2 and not f3:
        raise DemandaValidationError(
            (
                "A matriz enviada não possui nenhum critério das Fases 2 ou 3.\n"
                f"• Arquivo: {localizacao}\n\n"
                "Como corrigir:\n"
                "1) Abra a matriz e verifique a coluna Etapa.\n"
                "2) Marque como “Favorabilidade territorial — município e rede rodoviária” (Fase 2) e/ou "
                "“Análise multicritério por atributos” (Fase 3) os critérios utilizados"
                " em cada fase. Somente os critérios da Fase 3 participam do julgamento AHP.\n"
                "3) Salve e reenvie a matriz."
            ),
            field="matriz",
        )
    if 2 in fases and not f2:
        raise DemandaValidationError(
            (
                "Você selecionou a Fase 2, mas a matriz não tem nenhum critério"
                " marcado como “Favorabilidade territorial — município e rede rodoviária”.\n"
                f"• Arquivo: {localizacao}\n\n"
                "Como corrigir:\n"
                "• Na planilha, marque na coluna Etapa o valor "
                "“Favorabilidade territorial — município e rede rodoviária” para os critérios de Fase 2,"
                " ou desmarque a Fase 2 no cadastro desta rodada."
            ),
            field="matriz.fase",
        )
    if 3 in fases and not f3:
        raise DemandaValidationError(
            (
                "Você selecionou a Fase 3, mas a matriz não tem nenhum critério"
                " marcado como “Análise multicritério por atributos”.\n"
                f"• Arquivo: {localizacao}\n\n"
                "Como corrigir:\n"
                "• Na planilha, marque na coluna Etapa o valor "
                "“Análise multicritério por atributos” para os critérios de Fase 3, ou"
                " desmarque a Fase 3 no cadastro desta rodada."
            ),
            field="matriz.fase",
        )
    return f2, f3


def _fases_configuradas(dados: dict[str, Any]) -> set[int]:
    # Rodada sem a chave (ou com null) é anterior ao recorte por fase e roda as
    # três. Lista vazia é declaração explícita de "nenhuma fase" e é preservada
    # como tal — `or [1, 2, 3]` a converteria em "todas", invertendo o contrato.
    fases = (dados.get("cabecalho_grupo") or {}).get("fases_a_executar")
    if fases is None:
        fases = [1, 2, 3]
    return {int(fase) for fase in fases if str(fase).isdigit()}


def _exigir_fase(dados: dict[str, Any], fase: int) -> None:
    if fase not in _fases_configuradas(dados):
        raise DemandaValidationError(
            f"A Fase {fase} não faz parte desta rodada.", field="fases_a_executar"
        )


def _fase1_vazia() -> dict[str, Any]:
    return {
        "executada": False,
        "status_fase1": None,
        "alertas_fase1": [],
        "geometria_ou_area_afetada": None,
        "criterios_fase3_sugeridos": [],
        "restricao": {
            "encontrada": None,
            "valor": None,
            "resultado": None,
            "intersecoes": [],
        },
        "risco": {
            "avaliado": None,
            "encontrado": None,
            "valor": None,
            "resultado": None,
            "intersecoes": [],
        },
    }


def _coordenada_objeto(valor: Any, *, campo: str, indice: int) -> float | None:
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return None
    try:
        numero = float(valor)
    except (TypeError, ValueError) as exc:
        raise DemandaValidationError(
            f"Objeto {indice + 1}: campo {campo} inválido.",
            field=f"objetos[{indice}].{campo}",
        ) from exc
    if math.isnan(numero) or math.isinf(numero):
        return None
    if campo == "latitude" and not (-90 <= numero <= 90):
        raise DemandaValidationError(
            f"Objeto {indice + 1}: latitude fora da faixa permitida.",
            field=f"objetos[{indice}].latitude",
        )
    if campo == "longitude" and not (-180 <= numero <= 180):
        raise DemandaValidationError(
            f"Objeto {indice + 1}: longitude fora da faixa permitida.",
            field=f"objetos[{indice}].longitude",
        )
    return numero


def _normalizar_objeto_contrato(
    objeto: dict[str, Any], *, indice: int, tipo_demanda: str | None, grupo_id: str | None
) -> dict[str, Any]:
    demanda_id = str(objeto.get("id") or objeto.get("demanda_id") or "").strip()
    codigo = str(objeto.get("codigo") or "").strip()
    nome = str(objeto.get("nome") or "").strip()
    if not demanda_id:
        raise DemandaValidationError(
            f"Objeto {indice + 1}: informe id/demanda_id.",
            field=f"objetos[{indice}].id",
        )
    if not codigo:
        raise DemandaValidationError(
            f"Objeto {indice + 1}: informe o código.",
            field=f"objetos[{indice}].codigo",
        )
    if not nome:
        raise DemandaValidationError(
            f"Objeto {indice + 1}: informe o nome.",
            field=f"objetos[{indice}].nome",
        )

    latitude = _coordenada_objeto(
        objeto.get("latitude"), campo="latitude", indice=indice
    )
    longitude = _coordenada_objeto(
        objeto.get("longitude"), campo="longitude", indice=indice
    )

    contrato = {
        "demanda_id": demanda_id,
        "codigo": codigo,
        "nome": nome,
        "status": objeto.get("status"),
        "tipo_demanda": objeto.get("tipo_demanda") or tipo_demanda,
        "grupo_id": objeto.get("grupo_id") or grupo_id,
        "latitude": latitude,
        "longitude": longitude,
    }
    atributos = {
        k: v
        for k, v in objeto.items()
        if k
        not in {
            "id",
            "demanda_id",
            "codigo",
            "nome",
            "status",
            "tipo_demanda",
            "grupo_id",
            "latitude",
            "longitude",
        }
    }
    contrato["atributos"] = atributos
    return contrato


def _atributos_fase3(colunas: list[dict[str, Any]], cadastro: dict[str, Any]) -> dict[str, Any]:
    """Slots de valor por atributo de Etapa 3, chaveados pelo id da coluna."""
    slots: dict[str, Any] = {}
    nativos = mesclar_atributos_nativos(cadastro)
    for col in colunas:
        nativo = VINCULOS_CADASTRAIS.get(col["id"])
        valor, origem = (nativos.get(nativo), "cadastro") if nativo else (None, "gestor")
        slots[col["id"]] = {
            "valor_bruto": valor,
            "valor_rescalonado": None,
            "peso": None,
            # Compatibilidade de leitura durante a transição do contrato.
            "valor": valor,
            "origem": origem,
            "criterio": col.get("criterio"),
            "alias": col.get("alias"),
            "unidade": col.get("unidade"),
            "tipo": col.get("tipo"),
            "relacao": col.get("relacao"),
            "mandatorio": col.get("mandatorio"),
        }
    return slots


def _objeto_novo(
    o: dict[str, Any], idx: int, tipo_demanda: str | None, grupo_id: Any,
    colunas_f3: Any, f2: Any, f3: Any,
) -> dict[str, Any]:
    cabecalho = _normalizar_objeto_contrato(
        o, indice=idx, tipo_demanda=tipo_demanda, grupo_id=grupo_id,
    )
    cabecalho["atributos_fase3"] = _atributos_fase3(colunas_f3, cabecalho.get("atributos") or {})
    return {
        "cabecalho_objeto": cabecalho,
        "hierarquizacao": {
            "fase_1": _fase1_vazia(),
            "fase_2": {
                "executada": False,
                "score_fase2": None,
                "ranking_fase2": None,
                "valor_por_dimensao": {},
                "valor_por_criterio": deepcopy(f2),
                "metodo_extracao": None,
                "geometria_usada_na_extracao": None,
            },
            "fase_3": {
                "executada": False,
                "score_fase3": None,
                "ranking_fase3": None,
                "criterios": deepcopy(f3),
                "atributos_utilizados": [],
                "atributos_ausentes": [],
                "atributos_invalidos": [],
                "grau_completude_fase3": None,
                "contribuicao_por_criterio": {},
            },
            "sintese": {"executada": False, "score_final": None, "posicao_final": None},
        },
    }


def criar_hierarquizacao(
    payload: HierarquizacaoCreateSchema, *, criado_por: str | None = None
) -> HierarquizacaoResponseSchema:
    if payload.matriz_id:
        matriz_registro = matrizes_criterios.obter(payload.matriz_id)
        if payload.matriz_premissas_criterios is not None and not matrizes_criterios.equivalentes(
            matriz_registro["conteudo"], payload.matriz_premissas_criterios
        ):
            raise DemandaValidationError("O conteúdo informado diverge da matriz selecionada.", field="matriz_id")
        payload = payload.model_copy(update={"matriz_premissas_criterios": matriz_registro["conteudo"]})
    elif payload.matriz_premissas_criterios is None:
        raise DemandaValidationError("Selecione ou envie uma matriz de critérios e premissas.", field="matriz_id")
    else:
        matriz_registro = None
    grupo_demanda = agrupamento_demanda_repository.get_by_id(payload.grupo_demanda_id)
    if not grupo_demanda:
        raise DemandaValidationError("Grupo de demandas selecionado não encontrado.", field="grupo_demanda_id")
    tid = int(grupo_demanda["tipo_demanda_id"])
    tipo_demanda = TIPO_DEMANDA_ID_TO_COD.get(tid)
    objetos_selecionados = grupo_demanda.get("objetos") or []
    if not objetos_selecionados:
        raise DemandaValidationError("O grupo selecionado não contém demandas.", field="grupo_demanda_id")
    config = None
    if payload.config_codigo:
        config = config_repo.get_by_codigo("portfolio", payload.config_codigo)
        if not config:
            raise ConfigMulticriterioNotFoundError(payload.config_codigo)
        config_tipo_id = config.get("tipo_demanda_id")
        if config_tipo_id is not None and int(config_tipo_id) != tid:
            raise DemandaValidationError("A configuração não corresponde ao tipo do grupo salvo.", field="config_codigo")
    f2, f3 = _criterios(
        payload.matriz_premissas_criterios,
        fases_a_executar=payload.fases_a_executar,
    )
    colunas_f3 = extrair_colunas(payload.matriz_premissas_criterios)
    codigo = _codigo()
    objetos_doc = [
        _objeto_novo(o, idx, tipo_demanda, payload.grupo_id, colunas_f3, f2, f3)
        for idx, o in enumerate(objetos_selecionados)
    ]
    dados = {
        "versao": 1,
        "cabecalho_grupo": {
            "codigo": codigo,
            "nome": payload.nome.strip(),
            "descricao": payload.descricao,
            "tipo_demanda": tipo_demanda,
            "grupo_demanda_id": str(payload.grupo_demanda_id),
            "quantidade_objetos": len(objetos_doc),
            "matriz_premissas_criterios": payload.matriz_premissas_criterios,
            "fases_a_executar": payload.fases_a_executar,
            "pacotes": {},
            "criado_em": datetime.now(timezone.utc).isoformat(),
        },
        "objetos": objetos_doc,
    }
    data: dict[str, Any] = {
        "codigo": codigo,
        "nome": payload.nome.strip(),
        "descricao": payload.descricao,
        "tipo_demanda_id": tid,
        "grupo_id": payload.grupo_id,
        "grupo_demanda_id": payload.grupo_demanda_id,
        "status": "em_julgamento",
        "dados_hierarquizacao": dados,
    }
    if config:
        data["config_id"] = config["id"]
    if matriz_registro is None:
        matriz_registro = matrizes_criterios.criar(payload.nome, payload.matriz_premissas_criterios)
    data["matriz_id"] = matriz_registro["id"]
    dados["cabecalho_grupo"]["matriz_id"] = str(matriz_registro["id"])
    uid = _uuid(criado_por)
    if uid:
        data["criado_por"] = uid
    tabela = {"plano": "plano", "programa": "programa", "projeto": "projeto"}.get(tipo_demanda or "")
    ids_universo = [o.get("id") for o in objetos_selecionados if o.get("id")]
    transicao = None
    if tabela and ids_universo:
        transicao = {"tabela": ("demandas", tabela), "ids": ids_universo,
                     "de": STATUS_POS_APROVACAO, "para": STATUS_EM_HIERARQUIZACAO}
    try:
        inserted = repo.insert(data, status_transicao=transicao)
    except TypeError as exc:
        if "status_transicao" not in str(exc):
            raise
        inserted = repo.insert(data)
    return _response(inserted)


def listar_hierarquizacoes(
    *, status: str | None = None, grupo: str | None = None
) -> list[HierarquizacaoResponseSchema]:
    return [_response(r) for r in repo.list_all(status=status, grupo=grupo)]


def obter_hierarquizacao(codigo: str) -> HierarquizacaoResponseSchema:
    return _response(_carregar(codigo))


def _transicao_liberacao_universo(row: dict[str, Any]) -> dict[str, Any] | None:
    """Transição inversa da confirmação do universo: devolve as demandas da
    hierarquização excluída de "em análise multicritério" para "aprovada".

    Como a trava só ocorre a partir de ``analise_aprovada``, cada demanda
    pertence a no máximo um universo ativo — a reversão é segura.
    """
    tipo = TIPO_DEMANDA_ID_TO_COD.get(row.get("tipo_demanda_id"))
    ids: set[str] = set()
    for o in row.get("objetos") or []:
        demanda_id = str(o.get("id") or o.get("demanda_id") or "").strip()
        if demanda_id:
            ids.add(demanda_id)
    if row.get("config_id"):
        config = config_repo.get_by_id("portfolio", row["config_id"])
        if config:
            if not tipo:
                tipo = TIPO_DEMANDA_ID_TO_COD.get(config.get("tipo_demanda_id"))
            for o in config.get("universo_objetos") or []:
                demanda_id = str(o.get("id") or o.get("demanda_id") or "").strip()
                if demanda_id:
                    ids.add(demanda_id)
    if not tipo or not ids:
        return None
    return {
        "tabela": ("demandas", tipo),
        "ids": sorted(ids),
        "de": STATUS_EM_HIERARQUIZACAO,
        "de_adicionais": [STATUS_HIERARQUIZACAO_COMPLEMENTACAO],
        "para": STATUS_POS_APROVACAO,
    }


def excluir_hierarquizacao(codigo: str) -> None:
    """Remove a hierarquização e libera suas demandas para nova análise."""
    row = repo.get_by_codigo(codigo)
    if not row:
        raise HierarquizacaoNotFoundError(codigo)
    if row.get("status") == "homologada":
        raise DemandaValidationError("Reverta a homologação antes de excluir a hierarquização.", field="status")
    transicao = _transicao_liberacao_universo(row)
    if not repo.delete_by_codigo(codigo, liberar_demandas=transicao):
        raise HierarquizacaoNotFoundError(codigo)


def matriz_da_hierarquizacao(codigo: str, *, com_nome: bool = False) -> Any:
    """Matriz independente associada à hierarquização."""
    from api.nome_arquivo import nome_arquivo
    row = _carregar(codigo)
    matriz = matrizes_criterios.da_hierarquizacao(row)
    if com_nome:
        return nome_arquivo(row.get('nome'), 'matriz de criterios e premissas', 'json', referencia=codigo), matriz
    return matriz


def atualizar_hierarquizacao(
    codigo: str, payload: HierarquizacaoUpdateSchema
) -> HierarquizacaoResponseSchema:
    if "matriz_id" in payload.model_fields_set:
        from api.db.connection import atomic_connection
        with atomic_connection():
            return _atualizar_hierarquizacao(codigo, payload, bloquear=True)
    return _atualizar_hierarquizacao(codigo, payload)


def _atualizar_hierarquizacao(
    codigo: str, payload: HierarquizacaoUpdateSchema, *, bloquear: bool = False
) -> HierarquizacaoResponseSchema:
    if bloquear:
        locked = repo.get_by_codigo(codigo, for_update=True)
        if not locked:
            raise HierarquizacaoNotFoundError(codigo)
        row = locked
    else:
        row = _carregar(codigo)
    raw = payload.model_dump(exclude_unset=True)
    data = {}
    for key in {
        "nome",
        "descricao",
        "status",
        "julgamento_projetos",
        "dados_hierarquizacao",
    }:
        if key in raw:
            data[key] = raw[key]
    if "dados_hierarquizacao" in raw:
        anterior = (row.get("dados_hierarquizacao") or {}).get("cabecalho_grupo") or {}
        novo = (raw["dados_hierarquizacao"] or {}).get("cabecalho_grupo") or {}
        if row.get("matriz_id") and novo.get("matriz_premissas_criterios") != anterior.get("matriz_premissas_criterios"):
            raise DemandaValidationError("Troque a matriz pelo seu identificador, sem editar o conteúdo associado.", field="matriz_id")
        if row.get("matriz_id") and str(novo.get("matriz_id")) != str(row["matriz_id"]):
            raise DemandaValidationError("O identificador da matriz não pode ser alterado no cabeçalho.", field="matriz_id")
    if "matriz_id" in raw:
        if "dados_hierarquizacao" in raw:
            raise DemandaValidationError("Troque a matriz em uma operação separada dos demais dados do processo.", field="matriz_id")
        if raw["matriz_id"] is None:
            raise DemandaValidationError("A hierarquização deve possuir uma matriz.", field="matriz_id")
        if str(raw["matriz_id"]) != str(row.get("matriz_id")):
            if row.get("status") in STATUS_SEM_ALTERACAO:
                raise DemandaValidationError("Reabra o processo antes de trocar sua matriz.", field="status")
            nova = matrizes_criterios.obter(raw["matriz_id"])
            dados = deepcopy(row.get("dados_hierarquizacao") or {})
            cab = dados.setdefault("cabecalho_grupo", {})
            f2, f3 = _criterios(nova["conteudo"], fases_a_executar=cab.get("fases_a_executar"))
            igual = matrizes_criterios.equivalentes(matrizes_criterios.da_hierarquizacao(row), nova["conteudo"])
            cab.update(matriz_id=str(nova["id"]), matriz_premissas_criterios=nova["conteudo"])
            official = dados.get("comparacao_colaborativa") or {}
            if igual and payload.confirmar_reuso_pesos:
                dados["reuso_matriz"] = {"origem_id": str(row.get("matriz_id")),
                                        "destino_id": str(nova["id"]), "confirmado": True}
                if official:
                    official.update(reuso_confirmado=True, matriz_destino_id=str(nova["id"]))
            else:
                dados.pop("comparacao_colaborativa", None)
                dados.pop("reuso_matriz", None)
            if not igual or not payload.confirmar_reuso_pesos:
                (cab.get("configuracoes") or {}).pop("fase_3", None)
            if not igual:
                for obj in dados.get("objetos", []):
                    fases = obj.setdefault("hierarquizacao", {})
                    fases["fase_2"] = {"executada": False, "score_fase2": None, "valor_por_criterio": deepcopy(f2)}
                    fases["fase_3"] = {"executada": False, "score_fase3": None, "criterios": deepcopy(f3)}
                    fases["sintese"] = {"executada": False}
                    objeto_cab = obj.setdefault("cabecalho_objeto", {})
                    objeto_cab["atributos_fase3"] = _atributos_fase3(
                        extrair_colunas(nova["conteudo"]), objeto_cab.get("atributos") or {})
                (cab.get("configuracoes") or {}).pop("fase_2", None)
                cab.pop("pacotes", None)
            remover_resultados_fase3(dados, incluir_fase3=True)
            cab["troca_matriz"] = {
                "anterior_id": str(row["matriz_id"]) if row.get("matriz_id") else None,
                "nova_id": str(nova["id"]), "equivalente": igual,
                "reuso_confirmado": bool(igual and payload.confirmar_reuso_pesos),
                "registrado_em": datetime.now(timezone.utc).isoformat(),
            }
            data.update(matriz_id=nova["id"], dados_hierarquizacao=dados, ranking=[],
                        relatorio_fase3={}, relatorio_consolidado={}, pesos_projetos=None,
                        julgamento_projetos=None)
            if not igual:
                data["relatorio_fase2"] = {}
    if raw.get("config_codigo"):
        cfg = config_repo.get_by_codigo("portfolio", raw["config_codigo"])
        if not cfg:
            raise ConfigMulticriterioNotFoundError(raw["config_codigo"])
        data["config_id"] = cfg["id"]
    if data.get("status"):
        destino = data["status"]
        if destino not in _STATUS or not repo.status_hierarquizacao_ativo(destino):
            raise DemandaValidationError("Status inválido.", field="status")
        transicao = repo.get_transicao_status_hierarquizacao(row["status"], destino)
        if not transicao:
            raise DemandaValidationError(
                f"Transição de status inválida: «{row['status']}» → «{destino}».",
                field="status",
            )
        if transicao.get("via_homologar"):
            raise DemandaValidationError(
                "A homologação deve ser realizada pelo fluxo específico de homologação.",
                field="status",
            )
    if "matriz_id" in data:
        data["status"] = "em_julgamento"
    return _response(repo.update(codigo, data) or row)


def listar_pacotes_fase(modulo: str) -> list[dict[str, Any]]:
    return repo.listar_pacotes_homologados(modulo)


def listar_fatiamentos_fase1() -> list[dict[str, Any]]:
    return repo.listar_fatiamentos_fase1()


def salvar_fatiamento_fase1(payload: Any) -> dict[str, Any]:
    return repo.salvar_fatiamento_fase1(payload.model_dump())


def _detalhar_hit(hit: dict[str, Any], *, risco: bool) -> dict[str, Any]:
    a = dict(hit.get("propriedades") or {})
    item = {
        "camada_origem": a.get("fonte_nome")
        or a.get("camada_origem")
        or hit.get("camada_origem")
        or "",
        "feature_id": str(
            a.get("feicao_origem_id")
            or a.get("feature_id")
            or a.get("id")
            or hit.get("ordem")
            or ""
        ),
        "nome": a.get("criterio_nome") or a.get("nome") or a.get("name") or "",
        "esfera": a.get("esfera") or a.get("jurisdicao") or "",
        "fonte_id": a.get("fonte_id"),
        "criterio_id": a.get("criterio_id"),
        "criterio_nome": a.get("criterio_nome"),
        "tipo_tratamento": a.get("tipo_tratamento"),
        "severidade": a.get("severidade"),
        "base_legal_ou_tecnica": a.get("base_legal_ou_tecnica"),
        "atributos": a,
        "geometria": hit.get("geometria"),
    }
    if risco:
        item["nivel"] = (
            a.get("nivel") or a.get("severidade") or a.get("classe_risco") or ""
        )
    return item


def mapa_sobreposicao_fase1(codigo: str) -> dict[str, Any]:
    row = repo.get_by_codigo(codigo)
    if not row:
        raise HierarquizacaoNotFoundError(codigo)
    dados = row.get("dados_hierarquizacao") or {}
    rel = row.get("relatorio_fase1") or {}
    cr_id = ((rel.get("camadas") or {}).get("restricao") or {}).get("id")
    ck_id = ((rel.get("camadas") or {}).get("risco") or {}).get("id")
    itens: list[dict[str, Any]] = []
    for obj in dados.get("objetos", []) or []:
        cab = obj.get("cabecalho_objeto") or {}
        f1 = (obj.get("hierarquizacao") or {}).get("fase_1") or {}
        status = f1.get("status_fase1")
        if status not in ("restrito", "apto_com_ressalva"):
            continue
        geo = f1.get("geometria_ou_area_afetada") or {}
        lat = geo.get("latitude") or cab.get("latitude")
        lon = geo.get("longitude") or cab.get("longitude")
        try:
            lat = float(lat)
            lon = float(lon)
        except (TypeError, ValueError):
            continue
        feicoes: list[dict[str, Any]] = []
        if cr_id and status == "restrito":
            for h in repo.intersecoes_camada(cr_id, longitude=lon, latitude=lat):
                d = _detalhar_hit(h, risco=False)
                if d.get("geometria"):
                    feicoes.append({
                        "nome": d.get("nome") or d.get("criterio_nome") or d.get("camada_origem") or "",
                        "tipo": "restricao",
                        "geometria": d.get("geometria"),
                        "esfera": d.get("esfera"),
                        "criterio_id": d.get("criterio_id"),
                        "atributos": d.get("atributos") or {},
                    })
        if ck_id and status == "apto_com_ressalva":
            for h in repo.intersecoes_camada(ck_id, longitude=lon, latitude=lat):
                d = _detalhar_hit(h, risco=True)
                if d.get("geometria"):
                    feicoes.append({
                        "nome": d.get("nome") or d.get("criterio_nome") or d.get("camada_origem") or "",
                        "tipo": "risco",
                        "geometria": d.get("geometria"),
                        "esfera": d.get("esfera"),
                        "criterio_id": d.get("criterio_id"),
                        "atributos": d.get("atributos") or {},
                    })
        itens.append({
            "codigo": cab.get("codigo") or cab.get("demanda_id") or "",
            "nome": cab.get("nome") or "",
            "status": status,
            "latitude": lat,
            "longitude": lon,
            "feicoes": feicoes,
        })
    return {"itens": itens}


def _numero_atributo(item: dict[str, Any], tipo: str) -> float:
    attrs = item.get("atributos") or {}
    nomes = (
        f"indice_{tipo}_calculado",
        f"indice_{tipo}",
        "indice_calculado",
        "indice",
        "valor",
    )
    for nome in nomes:
        try:
            if attrs.get(nome) is not None:
                return float(attrs[nome])
        except (TypeError, ValueError):
            continue
    return 4.0 if tipo == "restricao" else 1.0


def _media_ponderada_itens(
    itens: list[dict[str, Any]], parametros: dict[str, Any], tipo: str
) -> float:
    pesos_config = parametros.get("pesos") or {}
    soma = 0.0
    soma_pesos = 0.0
    for item in itens:
        chave = (
            item.get("criterio_id")
            or item.get("criterio_nome")
            or item.get("nome")
            or item.get("feature_id")
        )
        try:
            peso = max(0.0, float(pesos_config.get(str(chave), 1.0)))
        except (TypeError, ValueError):
            peso = 1.0
        soma += _numero_atributo(item, tipo) * peso
        soma_pesos += peso
    return soma / soma_pesos if soma_pesos else 0.0


def _reclassificar(valor: float, parametros: dict[str, Any], tipo: str) -> str:
    if tipo == "restricao":
        limiar = float((parametros.get("restricao") or {}).get("limiar", 1))
        return "restricao" if valor >= limiar else "sem_restricao"
    for classe in (parametros.get("risco") or {}).get("classes", []):
        minimo, maximo = classe.get("minimo"), classe.get("maximo")
        if (minimo is None or valor >= float(minimo)) and (
            maximo is None or valor < float(maximo)
        ):
            return str(
                classe.get("codigo") or classe.get("rotulo") or "nao_classificado"
            )
    return "nao_classificado"


def _sem_acento(valor: str) -> str:
    return (
        unicodedata.normalize("NFKD", str(valor or ""))
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
    )


def _exigir_conjunto(camada: dict[str, Any], marca: str, rotulo: str, campo: str) -> None:
    """Confere se a camada consolidada é do conjunto esperado.

    Ordem das fontes: ``camada_homologada.finalidade`` e, quando vazia, o campo
    ``conjunto`` gravado pela consolidação em cada feição. A checagem anterior
    também varria ``metadados``, que carrega o nome da camada — bastava a palavra
    "risco" no título para uma camada passar por camada de risco.
    """
    finalidade = str(camada.get("finalidade") or "").strip().lower()
    if finalidade:
        if marca in finalidade:
            return
        raise DemandaValidationError(
            f"A camada indicada não é uma camada de {rotulo}.", field=campo
        )

    conjuntos = repo.conjuntos_camada(str(camada.get("id")))
    if not conjuntos:
        raise DemandaValidationError(
            f"Não é possível confirmar que a camada é de {rotulo}: ela não declara "
            "finalidade nem o conjunto nas feições. Homologue-a novamente pelo "
            "gerador da Fase 1.",
            field=campo,
        )
    if not any(marca in _sem_acento(valor) for valor in conjuntos):
        raise DemandaValidationError(
            f"A camada indicada não é uma camada de {rotulo}: as feições declaram "
            f"conjunto {', '.join(sorted(set(conjuntos)))}.",
            field=campo,
        )


def executar_fase_1(
    codigo: str, payload: HierarquizacaoFase1ExecutarSchema
) -> HierarquizacaoResponseSchema:
    inicio = datetime.now(timezone.utc)
    row = _carregar(codigo)
    if payload.par_id:
        pacote = repo.obter_pacote_homologado(payload.par_id, "fase1")
        if not pacote:
            raise DemandaValidationError(
                "Conjunto homologado da Fase 1 não encontrado.", field="par_id"
            )
        camadas = pacote.get("camadas") or []
        cr = next((c for c in camadas if c.get("id") == payload.camada_restricao_id), None)
        ck = next((c for c in camadas if c.get("id") == payload.camada_risco_id), None)
        if not cr or not ck:
            raise DemandaValidationError(
                "As duas camadas devem pertencer ao mesmo conjunto homologado.",
                field="par_id",
            )
    else:
        biblioteca = camada_repo.listar_biblioteca("fase1")
        cr = next((c for c in biblioteca if c.get("id") == payload.camada_restricao_id), None)
        ck = next((c for c in biblioteca if c.get("id") == payload.camada_risco_id), None)
        if not cr:
            raise DemandaValidationError(
                "Camada de restrição não encontrada na biblioteca canônica.",
                field="camada_restricao_id",
            )
        if not ck:
            raise DemandaValidationError(
                "Camada de risco não encontrada na biblioteca canônica.",
                field="camada_risco_id",
            )
        # Downstream espera cr["id"]/ck["id"] como UUID de camada_homologada; listar_biblioteca retorna recurso_sessao_id.
        cr = {**cr, "id": str(cr.get("homologacao_id"))}
        ck = {**ck, "id": str(ck.get("homologacao_id"))}
    _exigir_conjunto(cr, "restri", "restrição", "camada_restricao_id")
    _exigir_conjunto(ck, "risco", "risco", "camada_risco_id")
    fatiamento = repo.obter_fatiamento_padrao_fase1()
    if not fatiamento:
        raise DemandaValidationError(
            "Classificação padrão da Fase 1 não encontrada.",
            field="fatiamento",
        )
    parametros = fatiamento.get("parametros") or {}
    dados = deepcopy(row.get("dados_hierarquizacao") or {})
    _exigir_fase(dados, 1)
    sugeridos: dict[str, dict[str, Any]] = {}
    contagem = {
        "objetos": 0,
        "restritos": 0,
        "com_risco": 0,
        "sem_ocorrencia": 0,
        "sem_coordenadas": 0,
    }
    for obj in dados.get("objetos", []):
        contagem["objetos"] += 1
        cab = obj["cabecalho_objeto"]
        lat, lon = cab.get("latitude"), cab.get("longitude")
        if lat is None or lon is None:
            contagem["sem_coordenadas"] += 1
            raise DemandaValidationError(
                f"Demanda {cab.get('codigo')} sem coordenadas.",
                field="objetos.coordenadas",
            )
        rh = [
            _detalhar_hit(x, risco=False)
            for x in repo.intersecoes_camada(
                cr["id"], longitude=float(lon), latitude=float(lat)
            )
        ]
        if rh:
            valores = [_numero_atributo(x, "restricao") for x in rh]
            # Restrição nunca pode ser diluída pela média de outras
            # incidências. A taxonomia da Fase 1 exige o maior valor restritivo.
            valor = max(valores)
            arredondado = _reclassificar(valor, parametros, "restricao")
            f1 = _fase1_vazia()
            f1.update(
                {
                    "executada": True,
                    "status_fase1": "restrito",
                    "alertas_fase1": ["Objeto segregado do ranking ordinário."],
                }
            )
            f1["restricao"] = {
                "encontrada": True,
                "indice_calculado": valor,
                "indice_arredondado": arredondado,
                "resultado": "Com restrição",
                "intersecoes": rh,
            }
            f1["risco"] = {
                "avaliado": False,
                "encontrado": None,
                "valor": None,
                "resultado": "Não avaliado devido à existência de restrição",
                "intersecoes": [],
            }
            f1["restricoes_intersectadas"] = rh
            f1["riscos_intersectados"] = []
            f1["geometria_ou_area_afetada"] = {
                "tipo": "Point",
                "longitude": lon,
                "latitude": lat,
                "quantidade_intersecoes": len(rh),
            }
            contagem["restritos"] += 1
        else:
            kh = [
                _detalhar_hit(x, risco=True)
                for x in repo.intersecoes_camada(
                    ck["id"], longitude=float(lon), latitude=float(lat)
                )
            ]
            valor = _media_ponderada_itens(kh, parametros, "risco") if kh else 0.0
            arredondado = (
                _reclassificar(valor, parametros, "risco") if kh else "sem_risco"
            )
            sugestoes = []
            for x in kh:
                nome_risco = (
                    x.get("criterio_nome") or x.get("nome") or x.get("feature_id")
                )
                sid = "risco:" + str(x.get("criterio_id") or nome_risco)
                sugestao = {
                    "atributo_id": sid,
                    "nome_coluna": sid,
                    "criterio": nome_risco,
                    "tipo_dado": "booleano",
                    "direcao": "menor_melhor",
                    "origem": "fase1_risco",
                }
                sugeridos[sid] = sugestao
                sugestoes.append(sugestao)
            f1 = _fase1_vazia()
            f1.update(
                {
                    "executada": True,
                    "status_fase1": "apto_com_ressalva" if kh else "apto",
                    "alertas_fase1": [
                        f"{len(kh)} risco(s) territorial(is) identificado(s)."
                    ]
                    if kh
                    else [],
                    "criterios_fase3_sugeridos": sugestoes,
                }
            )
            f1["restricao"] = {
                "encontrada": False,
                "indice_calculado": 0,
                "indice_arredondado": "sem_restricao",
                "resultado": "Sem restrição",
                "intersecoes": [],
            }
            f1["risco"] = {
                "avaliado": True,
                "encontrado": bool(kh),
                "indice_calculado": valor,
                "indice_arredondado": arredondado,
                "resultado": "Com risco" if kh else "Sem risco",
                "intersecoes": kh,
            }
            f1["restricoes_intersectadas"] = []
            f1["riscos_intersectados"] = kh
            f1["geometria_ou_area_afetada"] = {
                "tipo": "Point",
                "longitude": lon,
                "latitude": lat,
                "quantidade_intersecoes": len(kh),
            }
            contagem["com_risco" if kh else "sem_ocorrencia"] += 1
        obj["hierarquizacao"]["fase_1"] = f1
    dados["cabecalho_grupo"].setdefault("pacotes", {})["fase_1"] = {
        **{
            k: (pacote.get(k) if payload.par_id else None)
            for k in (
                "pacote_id",
                "codigo",
                "nome",
                "versao",
                "status",
                "crs_saida",
                "metadados",
            )
        },
        "camada_restricao_id": cr["id"],
        "camada_risco_id": ck["id"],
        "configuracao_fatiamento": fatiamento,
    }
    dados["cabecalho_grupo"]["criterios_fase3_sugeridos"] = list(sugeridos.values())
    fim = datetime.now(timezone.utc)
    relatorio = {
        "fase": 1,
        "hierarquizacao": codigo,
        "iniciado_em": inicio.isoformat(),
        "concluido_em": fim.isoformat(),
        "duracao_ms": round((fim - inicio).total_seconds() * 1000),
        "operacao": "ST_Intersects (restrição precedente ao risco)",
        "par_id": payload.par_id,
        "camadas": {"restricao": cr, "risco": ck},
        "fatiamento": fatiamento,
        "resumo": contagem,
    }
    return _response(
        repo.update(
            codigo,
            {
                "dados_hierarquizacao": dados,
                "relatorio_fase1": relatorio,
                "status": "em_julgamento",
            },
        )
        or row
    )


def salvar_fase_1(
    codigo: str, payload: HierarquizacaoFase1UpdateSchema
) -> HierarquizacaoResponseSchema:
    row = _carregar(codigo)
    dados = deepcopy(row.get("dados_hierarquizacao") or {})
    _exigir_fase(dados, 1)
    enviados = {
        str(x.get("demanda_id")): x.get("fase_1") for x in payload.resultados_objetos
    }
    for obj in dados.get("objetos", []):
        oid = str(obj.get("cabecalho_objeto", {}).get("demanda_id"))
        if oid in enviados:
            obj["hierarquizacao"]["fase_1"] = enviados[oid]
    return _response(repo.update(codigo, {"dados_hierarquizacao": dados}) or row)


def executar_fase_2(
    codigo: str, payload: HierarquizacaoFase2ExecutarSchema
) -> HierarquizacaoResponseSchema:
    if payload.metodo_extracao != "ponto":
        raise DemandaValidationError(
            "Esta versão aceita extração pontual.", field="metodo_extracao"
        )
    row = _carregar(codigo)
    if payload.camada_grade_id or payload.camada_rede_id:
        if not payload.camada_grade_id or not payload.camada_rede_id:
            raise DemandaValidationError("Selecione as camadas homologadas de grade e de rede.", field="camadas")
        if payload.camada_grade_id == payload.camada_rede_id:
            raise DemandaValidationError("As camadas de grade e de rede devem ser diferentes.", field="camadas")
        rasters = {
            "grade": repo.raster_homologado(payload.camada_grade_id),
            "rede": repo.raster_homologado(payload.camada_rede_id),
        }
        if not all(rasters.values()):
            raise DemandaValidationError("Uma das camadas selecionadas não é um raster homologado.", field="camadas")
        from rasterio.io import MemoryFile
        from rasterio.warp import transform

        dados = deepcopy(row.get("dados_hierarquizacao") or {})
        _exigir_fase(dados, 2)
        objetos = dados.get("objetos", [])
        for dimensao, raster in rasters.items():
            with MemoryFile(bytes(raster["dados_geotiff"])) as mem:
                with mem.open() as ds:
                    for obj in objetos:
                        cab = obj["cabecalho_objeto"]
                        lat, lon = cab.get("latitude"), cab.get("longitude")
                        if lat is None or lon is None:
                            raise DemandaValidationError(f"Demanda {cab.get('codigo')} sem coordenadas.", field="objetos.coordenadas")
                        if not ds.crs or str(ds.crs) == "EPSG:4326":
                            x, y = float(lon), float(lat)
                        else:
                            xs, ys = transform("EPSG:4326", ds.crs, [float(lon)], [float(lat)])
                            x, y = xs[0], ys[0]
                        sample = next(ds.sample([(x, y)], masked=True))
                        valor = None if bool(sample.mask[0]) else float(sample[0])
                        if valor is not None and (not math.isfinite(valor) or valor < 0 or valor > 1):
                            raise DemandaValidationError(
                                f"Raster de {dimensao} retornou valor fora da faixa 0–1 para {cab.get('codigo')}: {valor}.",
                                field=f"camada_{dimensao}_id",
                            )
                        f2 = obj["hierarquizacao"]["fase_2"]
                        f2["executada"] = True
                        f2["metodo_extracao"] = "ponto"
                        f2[f"indice_favorabilidade_{dimensao}"] = valor
                        f2.setdefault("valor_por_dimensao", {})[dimensao] = valor
                        f2.setdefault("camadas_homologadas", {})[dimensao] = {
                            "id": raster["id"], "nome": raster.get("nome"), "versao": raster.get("versao")
                        }
                        f2["geometria_usada_na_extracao"] = {
                            "tipo": "Point", "longitude": lon, "latitude": lat
                        }
        for obj in objetos:
            f2 = obj["hierarquizacao"]["fase_2"]
            grade = f2.get("indice_favorabilidade_grade")
            rede = f2.get("indice_favorabilidade_rede")
            f2["score_fase2"] = (grade + rede) / 2 if grade is not None and rede is not None else None
        dados["cabecalho_grupo"].setdefault("camadas", {})["fase_2"] = {
            dimensao: {"id": raster["id"], "nome": raster.get("nome"), "versao": raster.get("versao")}
            for dimensao, raster in rasters.items()
        }
        dados["cabecalho_grupo"].setdefault("relatorios", {})["fase_2"] = {
            "executada_em": datetime.now(timezone.utc).isoformat(),
            "metodo_extracao": "ponto",
            "camada_grade_id": payload.camada_grade_id,
            "camada_rede_id": payload.camada_rede_id,
            "objetos_avaliados": len(objetos),
            "objetos_com_ambos_indices": sum(
                1 for obj in objetos
                if obj["hierarquizacao"]["fase_2"].get("score_fase2") is not None
            ),
        }
        return _response(repo.update(codigo, {"dados_hierarquizacao": dados, "relatorio_fase2": dados["cabecalho_grupo"]["relatorios"]["fase_2"], "status": "em_julgamento"}) or row)

    if not payload.pacote_id:
        raise DemandaValidationError("Selecione as camadas homologadas de grade e de rede.", field="camadas")
    pacote = repo.obter_pacote_homologado(payload.pacote_id, "fase2")
    if not pacote:
        raise DemandaValidationError(
            "Pacote homologado da Fase 2 não encontrado.", field="pacote_id"
        )
    raster_meta = next(
        (c for c in pacote.get("camadas", []) if c.get("tipo") == "raster"), None
    )
    if not raster_meta:
        raise DemandaValidationError(
            "Pacote sem raster final homologado.", field="pacote_id"
        )
    raster = repo.raster_homologado(raster_meta["id"])
    if not raster:
        raise DemandaValidationError(
            "Conteúdo do raster homologado não encontrado.", field="pacote_id"
        )
    from rasterio.io import MemoryFile
    from rasterio.warp import transform

    dados = deepcopy(row.get("dados_hierarquizacao") or {})
    _exigir_fase(dados, 2)
    scores = []
    with MemoryFile(bytes(raster["dados_geotiff"])) as mem:
        with mem.open() as ds:
            for obj in dados.get("objetos", []):
                cab = obj["cabecalho_objeto"]
                lat, lon = cab.get("latitude"), cab.get("longitude")
                if lat is None or lon is None:
                    raise DemandaValidationError(
                        f"Demanda {cab.get('codigo')} sem coordenadas.",
                        field="objetos.coordenadas",
                    )
                if not ds.crs or str(ds.crs) == "EPSG:4326":
                    xs, ys = [float(lon)], [float(lat)]
                else:
                    coordenadas = transform(
                        "EPSG:4326", ds.crs, [float(lon)], [float(lat)]
                    )
                    xs, ys = coordenadas[0], coordenadas[1]
                sample = next(ds.sample([(xs[0], ys[0])], masked=True))
                score = None if bool(sample.mask[0]) else float(sample[0])
                if score is not None and (
                    not math.isfinite(score) or score < 0 or score > 1
                ):
                    raise DemandaValidationError(
                        f"Raster homologado retornou valor fora da faixa 0–1 para "
                        f"{cab.get('codigo')}: {score}.",
                        field="pacote_id",
                    )
                f2 = obj["hierarquizacao"]["fase_2"]
                f2.update(
                    {
                        "executada": True,
                        "score_fase2": score,
                        "metodo_extracao": "ponto",
                        "geometria_usada_na_extracao": {
                            "tipo": "Point",
                            "longitude": lon,
                            "latitude": lat,
                        },
                        "pacote_id": payload.pacote_id,
                        "valor_por_criterio": {
                            "favorabilidade_territorial": score
                        },
                    }
                )
                if score is not None:
                    scores.append((obj, score))
    for pos, (obj, _score) in enumerate(
        sorted(scores, key=lambda x: x[1], reverse=True), 1
    ):
        obj["hierarquizacao"]["fase_2"]["ranking_fase2"] = pos
    dados["cabecalho_grupo"].setdefault("pacotes", {})["fase_2"] = {
        k: pacote.get(k)
        for k in (
            "pacote_id",
            "codigo",
            "nome",
            "versao",
            "status",
            "crs_saida",
            "metadados",
        )
    }
    dados["cabecalho_grupo"].setdefault("relatorios", {})["fase_2"] = {
        "executada_em": datetime.now(timezone.utc).isoformat(),
        "metodo_extracao": payload.metodo_extracao,
        "pacote_id": payload.pacote_id,
        "objetos_avaliados": len(dados.get("objetos", [])),
        "objetos_com_score": len(scores),
    }
    return _response(
        repo.update(codigo, {"dados_hierarquizacao": dados, "relatorio_fase2": dados["cabecalho_grupo"]["relatorios"]["fase_2"], "status": "em_julgamento"})
        or row
    )


def _normalizar(
    valores: list[Any], criterio: dict[str, Any]
) -> tuple[dict[str, float | None], set[int], set[int]]:
    tipo = criterio.get("tipo_dado", "numerico")
    direcao = criterio.get("direcao", "maior_melhor")
    indice_risco = (criterio.get("nome_coluna") or criterio.get("atributo_id")) == INDICE_RISCO
    if indice_risco:
        tipo, direcao = "numerico", "maior_melhor"
    mapping = criterio.get("mapeamento") or {}
    converted: list[float | None] = []
    ausentes: set[int] = set()
    invalidos: set[int] = set()
    bool_true = {"1", "true", "sim", "s", "yes"}
    bool_false = {"0", "false", "nao", "não", "n", "no"}
    for idx, v in enumerate(valores):
        try:
            if vazio(v):
                x = None
                ausentes.add(idx)
            elif tipo == "booleano":
                token = str(v).strip().lower()
                if token in bool_true:
                    x = 1.0
                elif token in bool_false:
                    x = 0.0
                else:
                    raise ValueError("booleano inválido")
            elif tipo in {"ordinal", "categorico"}:
                x = float(mapping[str(v)])
            else:
                x = float(v)
        except (ValueError, TypeError, KeyError):
            x = None
            invalidos.add(idx)
        converted.append(x)
    validos = [x for x in converted if x is not None]
    lo = criterio.get("valor_minimo")
    hi = criterio.get("valor_maximo")
    if indice_risco:
        lo, hi = 0, 1
    lo = float(lo) if lo is not None else (min(validos) if validos else 0.0)
    hi = float(hi) if hi is not None else (max(validos) if validos else 0.0)
    result = {}
    for idx, x in enumerate(converted):
        if x is None:
            n = None
        elif tipo in {"numerico", "ordinal", "categorico"}:
            if hi > lo:
                n = (x - lo) / (hi - lo)
            else:
                # Escala absoluta (ex.: hectares sobrepostos): sem variação e sem sobreposição é o melhor caso.
                n = 0.0 if criterio.get("escala_absoluta") and x == lo else 1.0
        else:
            n = x
        if n is not None and direcao in {"menor_melhor", "negativa"}:
            n = 1 - n
        if n is not None and (not math.isfinite(n) or n < 0 or n > 1):
            n = None
            invalidos.add(idx)
        result[str(idx)] = n
    return result, ausentes, invalidos


def _valor_atributo_objeto(obj: dict[str, Any], chave: Any) -> Any:
    """Valor do atributo de Fase 3 do objeto: prioriza os slots ``atributos_fase3``."""
    cab = obj.get("cabecalho_objeto") or {}
    if chave == INDICE_RISCO:
        fase1 = (obj.get("hierarquizacao") or {}).get("fase_1") or {}
        if not fase1.get("executada"):
            return None
        return (fase1.get("resumo_elegibilidade") or {}).get(INDICE_RISCO)
    if str(chave).startswith("risco_area:"):
        # Critério de risco herdado da Fase 1: área sobreposta à camada, em hectares (ausente se a Fase 1 não rodou).
        fase1 = (obj.get("hierarquizacao") or {}).get("fase_1") or {}
        if not fase1.get("executada"):
            return None
        sobreposicao = (fase1.get("sobreposicoes_risco") or {}).get(str(chave).split(":", 1)[1]) or {}
        return sobreposicao.get("area_ha", 0.0)
    if str(chave).startswith("cadastro:"):
        atributo = str(chave).split(":", 1)[1]
        cadastro = cab.get("atributos") or {}
        canonicos = cadastro.get("atributos_cadastrais") or {}
        if atributo == "vinculo_institucional":
            return canonicos.get(atributo, cadastro.get(atributo, False))
        return canonicos.get(atributo, cadastro.get(atributo))
    af3 = cab.get("atributos_fase3") or {}
    slot = af3.get(chave)
    if not isinstance(slot, dict):
        slot = next(
            (s for s in af3.values() if isinstance(s, dict) and s.get("criterio") == chave),
            None,
        )
    if isinstance(slot, dict):
        valor_bruto = slot.get("valor_bruto")
        if valor_bruto is None:
            valor_bruto = slot.get("valor")
        if valor_bruto is not None:
            return valor_bruto
    return (cab.get("atributos") or {}).get(chave)


def _decisao_risco_fase3(obj: dict[str, Any]) -> tuple[str, float]:
    """Consolida as decisões e retorna o fator multiplicador do score."""
    fase1 = (obj.get("hierarquizacao") or {}).get("fase_1") or {}
    riscos = fase1.get("riscos_intersectados") or (fase1.get("risco") or {}).get("intersecoes") or []
    if not riscos:
        return "sem_risco", 1.0
    tratamentos = fase1.get("tratamentos_riscos_fase3") or {}
    decisao_unica = tratamentos.get("risco")
    if decisao_unica == "barrar":
        return "barrar", 0.0
    if decisao_unica == "ignorar":
        return "ignorar", 1.0
    decisoes = {
        tratamentos.get(_chave_risco_fase1(risco), "aplicar_penalizacao")
        for risco in riscos
        if isinstance(risco, dict)
    }
    if "barrar" in decisoes:
        return "barrar", 0.0
    if decisoes and decisoes <= {"ignorar"}:
        return "ignorar", 1.0
    indice = (fase1.get("risco") or {}).get("indice_calculado", 0)
    try:
        indice = max(0.0, min(1.0, float(indice)))
    except (TypeError, ValueError):
        indice = 0.0
    return "aplicar_penalizacao", 1.0 - indice


def executar_fase_3(
    codigo: str,
    payload: HierarquizacaoFase3ExecutarSchema,
    *,
    persistir: bool = True,
    versao_esperada: datetime | None = None,
) -> HierarquizacaoResponseSchema:
    row = _carregar(codigo)
    if versao_esperada and row.get("atualizado_em") != versao_esperada:
        raise DemandaValidationError(
            "A hierarquização mudou desde a prévia. Recalcule o índice antes de salvar.",
            field="versao_esperada",
        )
    dados = deepcopy(row.get("dados_hierarquizacao") or {})
    _exigir_fase(dados, 3)
    remover_resultados_fase3(dados)
    objs = dados.get("objetos", [])
    for objeto in objs:
        cab = objeto["cabecalho_objeto"]
        if (cab.get("complementacao_atributos") or {}).get("concluida") is False:
            raise DemandaValidationError(
                f"Conclua a complementação dos atributos da demanda {cab.get('codigo')} antes de executar a Fase 3.",
                field="atributos_fase3",
            )
    if dados.get("cabecalho_grupo", {}).get("matriz_premissas_criterios") is not None:
        colunas = colunas_da_hierarquizacao(row)
        dominios = dominio_repository.list_atributos_objeto()
        for objeto in objs:
            cab = objeto["cabecalho_objeto"]
            if pendencias(cab, colunas, dominios):
                raise DemandaValidationError(
                    f"Preencha os atributos de Cadastro e Dinâmicos da demanda {cab.get('codigo')} na tabela 2 antes de executar a Fase 3.",
                    field="atributos_fase3",
                )
    criterios_salvos = (
        dados.get("cabecalho_grupo", {}).get("configuracoes", {}).get("fase_3", {}).get("criterios")
        or []
    )
    criterios_base = payload.criterios or criterios_salvos
    from api.services.ponderacao_fase3 import resolver
    criterios = resolver(row, dados, criterios_base, payload)
    if not criterios:
        raise DemandaValidationError(
            "Informe ao menos um critério da Fase 3.", field="criterios"
        )
    pesos = [max(0.0, float(c.get("peso", 0))) for c in criterios]
    total = sum(pesos)
    if total <= 0:
        raise DemandaValidationError(
            "A soma dos pesos deve ser positiva.", field="criterios.peso"
        )
    if payload.modo_pesos == "normalizados":
        pesos = [p / total for p in pesos]
    norm_por_criterio = []
    for c in criterios:
        chave = c.get("nome_coluna") or c.get("atributo_id") or c.get("criterio")
        if str(chave).startswith("risco:"):
            alvo = str(chave)[6:]
            vals = [
                1
                if any(
                    str(
                        x.get("criterio_id")
                        or x.get("criterio_nome")
                        or x.get("nome")
                        or x.get("feature_id")
                    )
                    == alvo
                    for x in o["hierarquizacao"]["fase_1"]
                    .get("risco", {})
                    .get("intersecoes", [])
                )
                else 0
                for o in objs
            ]
        else:
            vals = [_valor_atributo_objeto(o, chave) for o in objs]
        norm_por_criterio.append(_normalizar(vals, c))
    ranqueaveis = []
    for i, obj in enumerate(objs):
        contrib = {}
        ausentes = []
        invalidos = []
        soma = 0.0
        pesos_validos = 0.0
        falha_obrigatoria = False
        for j, c in enumerate(criterios):
            nome = (
                c.get("criterio")
                or c.get("rotulo")
                or c.get("nome_coluna")
                or f"Critério {j + 1}"
            )
            normalizados, indices_ausentes, indices_invalidos = norm_por_criterio[j]
            n = normalizados[str(i)]
            chave = c.get("nome_coluna") or c.get("atributo_id") or c.get("criterio")
            slots_objeto = (obj.get("cabecalho_objeto") or {}).setdefault("atributos_fase3", {})
            slot_atributo = slots_objeto.get(chave)
            if not isinstance(slot_atributo, dict):
                slot_atributo = slots_objeto[chave] = {
                    "valor_bruto": _valor_atributo_objeto(obj, chave),
                    "origem": "cadastro" if str(chave).startswith("cadastro:")
                    else "fase1" if chave == INDICE_RISCO or str(chave).startswith("risco_area:") else "complementacao",
                }
            if chave == INDICE_RISCO:
                slot_atributo.update(valor_bruto=_valor_atributo_objeto(obj, chave), origem="fase1")
            if n is None:
                falha_obrigatoria = falha_obrigatoria or c.get("obrigatorio") is True
                if i in indices_invalidos:
                    invalidos.append(nome)
                else:
                    ausentes.append(nome)
                if payload.regra_ausentes == "imputar_neutro":
                    n = 0.5
                elif payload.regra_ausentes == "imputar_pior":
                    n = 0.0
                elif payload.regra_ausentes == "imputar_medio":
                    existentes = [v for v in normalizados.values() if v is not None]
                    n = sum(existentes) / len(existentes) if existentes else 0.5
                else:
                    if isinstance(slot_atributo, dict):
                        slot_atributo["valor_rescalonado"] = None
                        slot_atributo["peso"] = pesos[j]
                    continue
            if isinstance(slot_atributo, dict):
                slot_atributo["valor_rescalonado"] = n
                slot_atributo["peso"] = pesos[j]
            contrib[nome] = n * pesos[j]
            soma += contrib[nome]
            pesos_validos += pesos[j]
        completude = (len(criterios) - len(ausentes) - len(invalidos)) / len(
            criterios
        )
        bloqueado = payload.regra_ausentes == "bloquear" and bool(
            ausentes or invalidos
        )
        contribuicoes_aplicadas = (
            {nome: valor / pesos_validos for nome, valor in contrib.items()}
            if pesos_validos
            else {}
        )
        score_base = (
            sum(contribuicoes_aplicadas.values())
            if pesos_validos
            and completude >= payload.completude_minima
            and not falha_obrigatoria
            and not bloqueado
            else None
        )
        decisao_risco, fator_risco = _decisao_risco_fase3(obj)
        bloqueada_por_risco = decisao_risco == "barrar"
        score = (
            score_base * fator_risco
            if score_base is not None and not bloqueada_por_risco
            else None
        )
        f3 = obj["hierarquizacao"]["fase_3"]
        f3.pop("desatualizado", None)
        f3.update(
            {
                "executada": True,
                "ranking_fase3": None,
                "score_fase3": score,
                "score_fase3_antes_risco": score_base,
                "decisao_risco_fase1": decisao_risco,
                "fator_penalizacao_risco": fator_risco,
                "bloqueada_por_risco": bloqueada_por_risco,
                "atributos_utilizados": list(contrib),
                "atributos_ausentes": ausentes,
                "atributos_invalidos": invalidos,
                "grau_completude_fase3": completude,
                "pesos_fase3": dict(
                    zip(
                        [
                            c.get("criterio") or c.get("nome_coluna")
                            for c in criterios
                        ],
                        pesos,
                    )
                ),
                "contribuicao_por_criterio": contribuicoes_aplicadas,
                "regra_ausentes": payload.regra_ausentes,
                "bloqueada_por_atributo_obrigatorio": falha_obrigatoria,
            }
        )
        if score is not None:
            ranqueaveis.append((obj, score))
    for pos, (obj, _score) in enumerate(
        sorted(ranqueaveis, key=lambda x: x[1], reverse=True), 1
    ):
        obj["hierarquizacao"]["fase_3"]["ranking_fase3"] = pos
    configuracao = payload.model_dump(mode="json")
    configuracao["criterios"] = criterios
    dados["cabecalho_grupo"].setdefault("configuracoes", {})["fase_3"] = configuracao
    dados["cabecalho_grupo"].setdefault("relatorios", {})["fase_3"] = {
        "executada_em": datetime.now(timezone.utc).isoformat(),
        "objetos_avaliados": len(objs),
        "objetos_com_score": len(ranqueaveis),
        "completude_minima": payload.completude_minima,
        "regra_ausentes": payload.regra_ausentes,
    }
    atualizacoes = {
        "dados_hierarquizacao": dados,
        "relatorio_fase3": dados["cabecalho_grupo"]["relatorios"]["fase_3"],
        "relatorio_consolidado": {},
        "ranking": [],
        "status": "em_julgamento",
    }
    if not persistir:
        return _response({**row, **atualizacoes})
    if versao_esperada:
        return _response(repo.update(codigo, atualizacoes, expected_updated_at=versao_esperada) or row)
    return _response(repo.update(codigo, atualizacoes) or row)


def salvar_atributos_fase3(
    codigo: str, payload: HierarquizacaoFase3AtributosSchema
) -> HierarquizacaoResponseSchema:
    """Persiste os valores editados dos slots ``atributos_fase3`` por objeto."""
    row = _carregar(codigo)
    dados = deepcopy(row.get("dados_hierarquizacao") or {})
    por_codigo = payload.valores or {}
    for obj in dados.get("objetos", []):
        cab = obj.get("cabecalho_objeto") or {}
        atualizacoes = por_codigo.get(cab.get("codigo"))
        if not atualizacoes:
            continue
        slots = cab.setdefault("atributos_fase3", {})
        for col_id, valor in atualizacoes.items():
            slot = slots.get(col_id)
            if not isinstance(slot, dict):
                slot = slots[col_id] = {
                    "origem": "complementacao",
                    "valor_rescalonado": None,
                    "peso": None,
                }
            slot["valor_bruto"] = valor
            slot["valor"] = valor
            slot["valor_rescalonado"] = None
            slot["peso"] = None
    remover_resultados_fase3(dados)
    return _response(repo.update(codigo, {
        "dados_hierarquizacao": dados, "relatorio_fase3": {},
        "relatorio_consolidado": {}, "ranking": [],
    }) or row)


def salvar_pesos_fase3(codigo: str, payload: Any) -> HierarquizacaoResponseSchema:
    """Persiste o peso dos atributos dinâmicos em todos os objetos da rodada."""
    row = _carregar(codigo)
    dados = deepcopy(row.get("dados_hierarquizacao") or {})
    from api.services.ponderacao_fase3 import resolver, configuracao
    criterios = resolver(row, dados, payload.criterios or [], payload)
    if not criterios:
        raise DemandaValidationError("Informe os pesos dos atributos.", field="criterios")
    pesos = {
        str(c.get("nome_coluna") or c.get("atributo_id")): float(c.get("peso", 0))
        for c in criterios
    }
    for obj in dados.get("objetos", []):
        slots = (obj.get("cabecalho_objeto") or {}).setdefault("atributos_fase3", {})
        for chave, peso in pesos.items():
            slot = slots.setdefault(chave, {
                "valor_bruto": _valor_atributo_objeto(obj, chave),
                "valor_rescalonado": None,
                "origem": "cadastro" if chave.startswith("cadastro:")
                else "fase1" if chave == INDICE_RISCO or chave.startswith("risco_area:") else "complementacao",
            })
            if chave == INDICE_RISCO:
                slot.update(valor_bruto=_valor_atributo_objeto(obj, chave), origem="fase1")
            slot["peso"] = peso
    config = dados["cabecalho_grupo"].setdefault("configuracoes", {}).setdefault("fase_3", {})
    config["criterios"] = criterios
    config.update(configuracao(payload))
    remover_resultados_fase3(dados)
    return _response(repo.update(codigo, {
        "dados_hierarquizacao": dados, "relatorio_fase3": {},
        "relatorio_consolidado": {}, "ranking": [],
    }) or row)


def _chave_risco_fase1(risco: dict[str, Any]) -> str:
    return str(
        risco.get("criterio_id")
        or risco.get("feature_id")
        or risco.get("nome")
        or risco.get("criterio_nome")
        or ""
    )


def salvar_tratamentos_riscos_fase3(codigo: str, payload: Any) -> HierarquizacaoResponseSchema:
    """Persiste a decisão gerencial para cada risco sobreposto na Fase 1."""
    row = _carregar(codigo)
    dados = deepcopy(row.get("dados_hierarquizacao") or {})
    por_objeto = payload.tratamentos or {}
    for obj in dados.get("objetos", []):
        cab = obj.get("cabecalho_objeto") or {}
        enviados = por_objeto.get(str(cab.get("codigo")))
        if enviados is None:
            continue
        fase1 = (obj.get("hierarquizacao") or {}).setdefault("fase_1", {})
        riscos = fase1.get("riscos_intersectados") or (fase1.get("risco") or {}).get("intersecoes") or []
        chaves_validas = {"risco"} if riscos else set()
        invalidas = set(enviados) - chaves_validas
        if invalidas:
            raise DemandaValidationError(
                "Um tratamento informado não corresponde aos riscos sobrepostos do objeto.",
                field="tratamentos",
            )
        fase1["tratamentos_riscos_fase3"] = {"risco": enviados["risco"]}
    return _response(repo.update(codigo, {"dados_hierarquizacao": dados}) or row)


def _indices_objeto(obj: dict[str, Any]) -> tuple[Any, Any, Any]:
    h = obj.get("hierarquizacao") or {}
    f2 = h.get("fase_2") or {}
    dimensoes = f2.get("valor_por_dimensao") or {}
    rede = f2.get("indice_favorabilidade_rede", dimensoes.get("rede"))
    grade = f2.get("indice_favorabilidade_grade", dimensoes.get("grade"))
    if rede is None and grade is None:
        grade = f2.get("score_fase2")
    prioridade = (h.get("fase_3") or {}).get("score_fase3")
    return rede, grade, prioridade


def sintetizar(
    codigo: str,
    payload: HierarquizacaoSinteseSchema,
    *,
    persistir: bool = True,
    versao_esperada: datetime | None = None,
) -> HierarquizacaoResponseSchema:
    row = _carregar(codigo)
    if versao_esperada and row.get("atualizado_em") != versao_esperada:
        raise DemandaValidationError(
            "A hierarquização mudou desde a prévia. Recalcule a síntese antes de salvar.",
            field="versao_esperada",
        )
    dados = deepcopy(row.get("dados_hierarquizacao") or {})
    if 3 in _fases_configuradas(dados):
        for objeto in dados.get("objetos", []):
            cab = objeto["cabecalho_objeto"]
            f3 = (objeto.get("hierarquizacao") or {}).get("fase_3") or {}
            if (cab.get("complementacao_atributos") or {}).get("concluida") is False or f3.get("desatualizado"):
                raise DemandaValidationError(
                    "Conclua a complementação e recalcule a Fase 3 antes de gerar a síntese.",
                    field="fase_3",
                )
        if any((o.get("hierarquizacao") or {}).get("fase_3", {}).get("executada")
               for o in dados.get("objetos", [])) and configuracao_fase3_desatualizada(row):
            raise DemandaValidationError(
                "Os critérios da tabela 2 mudaram. Confira os atributos e recalcule a Fase 3 antes de gerar a síntese.",
                field="fase_3",
            )
    campos_enviados = payload.model_fields_set
    modo_legado = "operador" not in campos_enviados and bool({"peso_fase2", "peso_fase3"} & campos_enviados)
    pesos = [payload.peso_rede, payload.peso_grade, payload.peso_prioridade]
    if payload.operador == "media_ponderada" and abs(sum(pesos) - 1) > 1e-6:
        raise DemandaValidationError("Os pesos dos três índices devem somar 1.", field="pesos")
    ranking = []
    for obj in dados.get("objetos", []):
        h = obj["hierarquizacao"]
        restrito = h["fase_1"].get("status_fase1") == "restrito"
        barrado_risco = (h.get("fase_3") or {}).get("bloqueada_por_risco") is True
        rede, grade, prioridade = _indices_objeto(obj)
        if barrado_risco:
            score = None
        elif restrito and not payload.incluir_restritos:
            score = None
        elif modo_legado:
            score = (
                payload.peso_fase2 * grade + payload.peso_fase3 * prioridade
                if grade is not None and prioridade is not None
                else grade if grade is not None else prioridade
            )
        else:
            valores = (rede, grade, prioridade)
            if any(valor is None for valor in valores):
                score = None
            elif payload.operador == "media_simples":
                score = sum(float(valor) for valor in valores) / 3
            else:
                score = sum(float(valor) * pesos[indice] for indice, valor in enumerate(valores))
        h["sintese"] = {
            "executada": True,
            "score_final": score,
            "posicao_final": None,
            "restrito_segregado": restrito and not payload.incluir_restritos,
            "barrado_por_risco": barrado_risco,
            "contribuicoes": {
                "favorabilidade_rede": rede,
                "favorabilidade_grade": grade,
                "prioridade": prioridade,
            },
            "motivo": (
                "Risco sobreposto barrou a demanda por decisão do gestor."
                if barrado_risco
                else "Restrição territorial segregou o objeto."
                if restrito and not payload.incluir_restritos
                else "Composição ponderada das Fases 2 e 3."
                if payload.operador == "media_ponderada" and score is not None
                else "Resultado da única fase quantitativa disponível."
                if score is not None
                else "Nenhuma fase quantitativa produziu score."
            ),
        }
        if score is not None:
            ranking.append((obj, score))
    final = []
    for pos, (obj, score) in enumerate(
        sorted(ranking, key=lambda x: x[1], reverse=True), 1
    ):
        obj["hierarquizacao"]["sintese"]["posicao_final"] = pos
        c = obj["cabecalho_objeto"]
        final.append(
            {
                "posicao": pos,
                "demanda_id": c["demanda_id"],
                "codigo": c.get("codigo"),
                "nome": c.get("nome"),
                "score": score,
            }
        )
    dados["cabecalho_grupo"]["sintese"] = payload.model_dump()
    dados["cabecalho_grupo"].setdefault("relatorios", {})["sintese"] = {
        "executada_em": datetime.now(timezone.utc).isoformat(),
        "operador": payload.operador,
        "objetos_ranqueados": len(final),
        "objetos_segregados": sum(
            1
            for obj in dados.get("objetos", [])
            if obj["hierarquizacao"]["sintese"].get("restrito_segregado")
        ),
    }
    atualizacoes = {
        "dados_hierarquizacao": dados,
        "ranking": final,
        "relatorio_consolidado": dados["cabecalho_grupo"]["relatorios"]["sintese"],
        "status": "calculada",
    }
    if not persistir:
        return _response({**row, **atualizacoes})
    if versao_esperada:
        return _response(repo.update(codigo, atualizacoes, expected_updated_at=versao_esperada) or row)
    return _response(repo.update(codigo, atualizacoes) or row)


def calcular_hierarquizacao(codigo: str) -> HierarquizacaoResponseSchema:
    return sintetizar(
        codigo,
        HierarquizacaoSinteseSchema(peso_fase2=0.7, peso_fase3=0.3),
    )


def _sintese_vencida(dados: dict[str, Any]) -> bool:
    if (dados.get("cabecalho_grupo") or {}).get("composicao_divergente"):
        return True
    relatorios = (dados.get("cabecalho_grupo") or {}).get("relatorios") or {}
    if any((relatorios.get(chave) or {}).get("desatualizado") for chave in ("fase_3", "sintese")):
        return True
    for objeto in dados.get("objetos") or []:
        h = objeto.get("hierarquizacao") or {}
        if any((h.get(chave) or {}).get("desatualizado") for chave in ("fase_1", "fase_2", "fase_3", "sintese")):
            return True
        if (objeto.get("cabecalho_objeto", {}).get("complementacao_atributos") or {}).get("concluida") is False:
            return True
    return False


def homologar_hierarquizacao(
    codigo: str, *, homologado_por: str | None = None
) -> HierarquizacaoResponseSchema:
    """Única operação que conclui as demandas; trava o recálculo das três fases."""
    row = _carregar(codigo)
    if row.get("status") != "calculada":
        raise DemandaValidationError(
            "Só é possível homologar uma rodada com resultados calculados.", field="status"
        )
    if not row.get("ranking"):
        raise DemandaValidationError("Gere a síntese antes de homologar.", field="status")
    if _sintese_vencida(row.get("dados_hierarquizacao") or {}):
        raise DemandaValidationError(
            "Há resultados desatualizados, complementação pendente ou o grupo de demandas foi alterado. Recalcule as fases e a síntese antes de homologar.",
            field="status",
        )
    return _response(repo.homologar(codigo, _uuid(homologado_por)) or row)


def resultados_desatualizados(row: dict[str, Any]) -> bool:
    return (
        _sintese_vencida(row.get("dados_hierarquizacao") or {})
        or any((row.get(chave) or {}).get("desatualizado") for chave in (
            "relatorio_fase1", "relatorio_fase2", "relatorio_fase3", "relatorio_consolidado",
        ))
        or configuracao_fase3_desatualizada(row)
    )


def publicar_hierarquizacao(codigo: str, *, publicado_por: str) -> HierarquizacaoResponseSchema:
    """Publica somente a versão homologada e atual, sob trava da rodada."""
    from api.db.connection import atomic_connection
    from api.services.publicacao_hierarquizacao import assinatura_resultados, publicacao_vigente

    with atomic_connection():
        row = repo.get_by_codigo(codigo, for_update=True)
        if not row:
            raise HierarquizacaoNotFoundError(codigo)
        if row.get("status") != "homologada" or not row.get("ranking"):
            raise DemandaValidationError("A rodada precisa estar homologada para publicar os resultados.", field="status")
        if resultados_desatualizados(row):
            raise DemandaValidationError("Resultados desatualizados. Reverta a homologação e recalcule antes de publicar.", field="status")
        if publicacao_vigente(row):
            atualizada = repo.atualizar_publicacao(
                codigo, deepcopy(row.get("dados_hierarquizacao") or {}), publicada=True,
            )
            if not atualizada:
                raise HierarquizacaoNotFoundError(codigo)
            return _response(atualizada)
        dados = deepcopy(row.get("dados_hierarquizacao") or {})
        dados.setdefault("cabecalho_grupo", {})["publicacao"] = {
            "ativa": True,
            "publicado_por": publicado_por,
            "publicado_em": datetime.now(timezone.utc).isoformat(),
            "assinatura_resultados": assinatura_resultados(row),
        }
        repo._registrar_historico(dados, "publicada", publicado_por)
        atualizada = repo.atualizar_publicacao(codigo, dados, publicada=True)
        if not atualizada:
            raise HierarquizacaoNotFoundError(codigo)
        return _response(atualizada)


def despublicar_hierarquizacao(codigo: str, *, despublicado_por: str) -> HierarquizacaoResponseSchema:
    """Revoga a divulgação sem desfazer a homologação nem alterar os índices."""
    from api.db.connection import atomic_connection

    with atomic_connection():
        row = repo.get_by_codigo(codigo, for_update=True)
        if not row:
            raise HierarquizacaoNotFoundError(codigo)
        dados = deepcopy(row.get("dados_hierarquizacao") or {})
        publicacao = dados.get("cabecalho_grupo", {}).get("publicacao") or {}
        if row.get("status") != "homologada" or not publicacao.get("ativa"):
            raise DemandaValidationError("A rodada precisa estar publicada para retirar os resultados do painel.", field="status")
        publicacao.update({
            "ativa": False, "despublicado_por": despublicado_por,
            "despublicado_em": datetime.now(timezone.utc).isoformat(),
        })
        repo._registrar_historico(dados, "despublicada", despublicado_por)
        atualizada = repo.atualizar_publicacao(codigo, dados, publicada=False)
        if not atualizada:
            raise HierarquizacaoNotFoundError(codigo)
        return _response(atualizada)


def sincronizar_composicao(codigo: str) -> HierarquizacaoResponseSchema:
    """Alinha as demandas da hierarquização ao grupo; resultados anteriores ficam desatualizados."""
    row = _carregar(codigo)
    if row.get("status") == "homologada":
        raise DemandaValidationError(repo.MENSAGEM_HOMOLOGADA, field="status")
    dados = deepcopy(row.get("dados_hierarquizacao") or {})
    divergencia = (dados.get("cabecalho_grupo") or {}).get("composicao_divergente")
    if not divergencia:
        return _response(row)
    grupo = agrupamento_demanda_repository.get_by_id(row["grupo_demanda_id"])
    if not grupo:
        raise DemandaValidationError("Grupo de demandas não encontrado.", field="grupo_demanda_id")
    cabecalho = dados["cabecalho_grupo"]
    tipo_demanda = cabecalho.get("tipo_demanda")
    f2, f3 = _criterios(
        cabecalho.get("matriz_premissas_criterios"),
        fases_a_executar=cabecalho.get("fases_a_executar"),
    )
    colunas_f3 = extrair_colunas(cabecalho.get("matriz_premissas_criterios"))
    removidas = set(divergencia.get("removidas") or [])
    adicionadas = set(divergencia.get("adicionadas") or [])
    objetos = [
        o for o in dados.get("objetos") or []
        if str((o.get("cabecalho_objeto") or {}).get("demanda_id")) not in removidas
    ]
    for idx, membro in enumerate(grupo.get("objetos") or [], start=len(objetos)):
        if str(membro.get("id")) in adicionadas:
            objetos.append(_objeto_novo(membro, idx, tipo_demanda, row.get("grupo_id"), colunas_f3, f2, f3))
    for objeto in objetos:
        for fase in ("fase_1", "fase_2", "fase_3", "sintese"):
            bloco = (objeto.get("hierarquizacao") or {}).get(fase)
            if isinstance(bloco, dict):
                bloco["desatualizado"] = True
    relatorios = cabecalho.setdefault("relatorios", {})
    for chave in ("fase_3", "sintese"):
        if isinstance(relatorios.get(chave), dict):
            relatorios[chave]["desatualizado"] = True
    dados["objetos"] = objetos
    cabecalho["quantidade_objetos"] = len(objetos)
    cabecalho.pop("composicao_divergente", None)
    return _response(repo.sincronizar_composicao(codigo, dados, sorted(adicionadas)) or row)


def pode_reverter_homologacao(row: dict[str, Any], user: Any) -> bool:
    """Operação MAD autorizada e separação entre homologador e revisor."""
    from api.services.autorizacao import permite
    homologou = str(row["homologado_por"]) if row.get("homologado_por") else None
    return permite(user, 'mad.operar') and homologou != str(user.id)


def reverter_homologacao(codigo: str, user: Any) -> HierarquizacaoResponseSchema:
    row = _carregar(codigo)
    if row.get("status") != "homologada":
        raise DemandaValidationError("Só é possível reverter uma resultados da análise homologados.", field="status")
    if not pode_reverter_homologacao(row, user):
        raise PermissionError("A homologação exige permissão de operação do MAD e um responsável diferente de quem homologou.")
    return _response(repo.reverter_homologacao(codigo, _uuid(user.id)) or row)
