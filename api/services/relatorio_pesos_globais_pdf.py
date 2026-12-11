"""Relatório em PDF do cálculo dos pesos globais (final ou parcial), resumido em gráficos.

Quatro seções, nesta ordem: 1 Colaboradores, 2 Notas e pesos de critérios e dimensões,
3 Parâmetros de cálculo e 4 Resultados. Os registros de inclusão exógena ficam no anexo final.
"""
from io import BytesIO
import math
import textwrap
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import Flowable, Image, KeepTogether, PageBreak, Paragraph, Spacer, Table, TableStyle

from api.services import extracao_atributos_relatorios as estilo
from api.services.relatorio_fases_pdf import _hero

MEDIDAS = {
    'aritmetica': 'Média aritmética dos índices',
    'geometrica': 'Média geométrica dos índices',
    'mediana': 'Mediana dos índices',
    'moda': 'Moda dos índices',
}
BASES = {
    'ponderados': 'Pesos ponderados (peso do critério × peso da dimensão)',
    'brutos': 'Pesos brutos (peso do critério, sem o peso da dimensão)',
}
ALERTA = colors.HexColor('#e07b24')
ALERTA_FUNDO = colors.HexColor('#fdf1e6')
TINTA = '#1b2a38'
EIXO = '#33495c'
GRADE = '#e3e9ee'
LARGURA_POL = 7.2
ESCALA_SAATY = [1 / 9, 1 / 7, 1 / 5, 1 / 3, 1, 3, 5, 7, 9]


def _num(valor, casas=4):
    if valor is None or not math.isfinite(float(valor)):
        return '—'
    return estilo.numero(valor, casas)


def _pct(valor, casas=2):
    return '—' if valor is None else estilo.numero(float(valor) * 100, casas) + '%'


def _tabela_ajustada(e, linhas, *, cabecalho=True, direita=(), largura=estilo.LARGURA, padding=3):
    celulas = []
    for indice, linha in enumerate(linhas):
        celulas.append([
            (' '.join(valor.getPlainText().split()), valor.style) if isinstance(valor, Paragraph)
            else (' '.join(estilo._vazio(valor).split()),
                  e['celN' if cabecalho and indice == 0 else 'celD' if coluna in direita else 'cel'])
            for coluna, valor in enumerate(linha)
        ])
    minimas = [
        max(stringWidth(linha[coluna][0], linha[coluna][1].fontName, linha[coluna][1].fontSize)
            for linha in celulas) + 1
        for coluna in range(len(celulas[0]))
    ]
    disponivel = largura - 2 * padding * len(minimas)
    proporcao = disponivel / sum(minimas)
    escala = min(1.0, proporcao)
    larguras = [2 * padding + minima * proporcao for minima in minimas]
    dados = [
        [Paragraph(escape(texto), ParagraphStyle(
            'celulaLinhaUnica', parent=fonte, fontSize=fonte.fontSize * escala,
            leading=fonte.leading * escala, splitLongWords=False,
        )) for texto, fonte in linha]
        for linha in celulas
    ]
    tabela = estilo._tabela(e, dados, larguras, cabecalho=cabecalho, direita=direita)
    tabela.setStyle(TableStyle([
        ('LEFTPADDING', (0, 0), (-1, -1), padding),
        ('RIGHTPADDING', (0, 0), (-1, -1), padding),
    ]))
    return tabela


def _faixa(e, texto):
    quadro = Table([[Paragraph(escape(texto), e['corpo'])]], colWidths=[estilo.LARGURA], hAlign='LEFT')
    quadro.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), ALERTA_FUNDO), ('BOX', (0, 0), (-1, -1), .8, ALERTA),
        ('LINEBEFORE', (0, 0), (0, -1), 4, ALERTA), ('LEFTPADDING', (0, 0), (-1, -1), 8),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8), ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6)]))
    return quadro


def _secao(e, numero, titulo, subtitulo):
    """Cabeçalho de seção em faixa clara com filete verde."""
    nome = ParagraphStyle('secao', parent=e['h1'], fontSize=13, leading=16, spaceBefore=0, spaceAfter=0)
    texto = [Paragraph(escape(f'{numero}  {titulo}'), nome), Paragraph(escape(subtitulo), e['nota'])]
    tabela = Table([[texto]], colWidths=[estilo.LARGURA], hAlign='LEFT')
    comandos = [('BACKGROUND', (0, 0), (-1, -1), estilo.AZUL_CLARO), ('LINEBEFORE', (0, 0), (0, -1), 5, estilo.VERDE),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('LEFTPADDING', (0, 0), (-1, -1), 9),
                ('TOPPADDING', (0, 0), (-1, -1), 6), ('BOTTOMPADDING', (0, 0), (-1, -1), 6)]
    tabela.setStyle(TableStyle(comandos))
    return [tabela, Spacer(1, 8)]


def _figura(fig, largura=estilo.LARGURA):
    """Converte a figura do matplotlib em imagem do PDF, ajustada à largura útil."""
    import matplotlib.pyplot as plt
    buffer = BytesIO()
    fig.savefig(buffer, format='png', dpi=200, bbox_inches='tight', pad_inches=.04)
    plt.close(fig)
    buffer.seek(0)
    w, h = ImageReader(buffer).getSize()
    buffer.seek(0)
    return Image(buffer, width=largura, height=largura * h / w, hAlign='LEFT')


def _eixos(altura, largura=LARGURA_POL, **extra):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    return plt.subplots(figsize=(largura, altura), **extra)


def _limpar(ax, grade='x'):
    for lado in ('top', 'right'):
        ax.spines[lado].set_visible(False)
    for lado in ('left', 'bottom'):
        ax.spines[lado].set_color('#9fb0be')
    ax.grid(axis=grade, color=GRADE, linewidth=.6, zorder=0)
    ax.tick_params(labelsize=7, colors=EIXO)


def _legenda_dimensoes(ax, dimensoes, cores, extra=None):
    from matplotlib.patches import Patch
    itens = [Patch(color=cores[d], label=d) for d in dimensoes] + (extra or [])
    ax.legend(handles=itens, loc='upper center', bbox_to_anchor=(.5, -.12), ncol=min(len(itens), 4), fontsize=6.5,
              frameon=False)


def _cores_dimensoes(dimensoes):
    return {d: estilo.PALETA[i % len(estilo.PALETA)] for i, d in enumerate(dimensoes)}


def _rotulo(texto, largura=40):
    return textwrap.fill(str(texto), largura)


# ------------------------------------------------------------------ seção 1

def _grafico_colaboradores(dados, rotulos):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch
    incluidos = sum(not j.get('exogeno') for j in dados['julgadores'])
    recebidas, convidados = dados['respostas_recebidas'], dados['convidados']
    fora = max(recebidas - incluidos, 0)
    pendentes = max(convidados - max(recebidas, incluidos), 0)
    fatias = [(incluidos, 'Incluídas no cálculo', '#02a344'),
              (fora, 'Recebidas e não incluídas', '#e07b24'), (pendentes, 'Sem resposta', '#c9d5df')]
    fatias = [f for f in fatias if f[0] > 0] or [(1, 'Sem respostas', '#c9d5df')]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(LARGURA_POL, 2 if len(rotulos) > 35 else 2.2),
                                  gridspec_kw={'width_ratios': [1, 2.4]})
    ax1.pie([f[0] for f in fatias], colors=[f[2] for f in fatias], startangle=90, counterclock=False,
            wedgeprops={'width': .38, 'edgecolor': 'white'})
    ax1.text(0, .06, str(incluidos), ha='center', va='center', fontsize=16, fontweight='bold', color='#003b5a')
    ax1.text(0, -.2, f'de {convidados}', ha='center', va='center', fontsize=7, color=EIXO)
    ax1.legend(handles=[Patch(color=f[2], label=f'{f[1]} ({f[0]})') for f in fatias], loc='upper center',
               bbox_to_anchor=(.5, .02), fontsize=6.5, frameon=False)
    ax1.set_title('Situação dos participantes', fontsize=8, color='#003b5a', fontweight='bold')
    limite = dados['rc_maximo']
    valores = [j['rc_dimensoes'] if j['rc_dimensoes'] is not None else float('nan') for j in dados['julgadores']]
    cores = ['#02a344' if v <= limite else '#e07b24' for v in valores]
    ax2.bar(range(len(valores)), valores, color=cores, width=.7, zorder=3)
    ax2.axhline(limite, color='#a34242', linewidth=.9, linestyle='--', zorder=4)
    ax2.text(len(valores) - .4, limite, f' limite {_num(limite, 2)}', va='bottom', ha='right', fontsize=6.5, color='#a34242')
    ax2.set_xticks(range(len(valores)))
    ax2.set_xticklabels(rotulos, fontsize=6, rotation=90)
    ax2.set_ylabel('RC das dimensões', fontsize=7, color=EIXO)
    ax2.set_title('Razão de consistência (RC) por julgador', fontsize=8, color='#003b5a', fontweight='bold')
    _limpar(ax2, 'y')
    ax2.tick_params(axis='x', labelsize=min(6, 270 / max(len(valores), 1)))
    fig.tight_layout(w_pad=2)
    return _figura(fig)


def _lista_colaboradores(e, dados, rotulos):
    julgadores = list(zip(rotulos, dados['julgadores'], strict=True))
    por_bloco = math.ceil(len(julgadores) / 3)
    linhas = [['Cód.', 'Colaborador', 'RC'] * 3]
    for linha in range(por_bloco):
        celulas = []
        for bloco in range(3):
            indice = bloco * por_bloco + linha
            if indice < len(julgadores):
                codigo, julgador = julgadores[indice]
                celulas += [codigo, julgador['nome'], _num(julgador['rc_dimensoes'], 3)]
            else:
                celulas += ['—', '—', '—']
        linhas.append(celulas)
    return _tabela_ajustada(e, linhas, direita=(2, 5, 8))


def _secao_colaboradores(e, dados, rotulos):
    limite = dados['rc_maximo']
    acima = sum(1 for j in dados['julgadores'] if j['rc_dimensoes'] is not None and j['rc_dimensoes'] > limite)
    pendentes = max(dados['convidados'] - dados['respostas_recebidas'], 0)
    return [
        *_secao(e, '1', 'Colaboradores', 'Quem respondeu e entrou no cálculo'),
        estilo._kpis(e, [(str(dados['convidados']), 'Participantes'), (str(dados['respostas_recebidas']), 'Respostas recebidas'),
                         (str(len(dados['julgadores'])), 'Incluídas no cálculo'), (str(pendentes), 'Sem resposta'),
                         (str(acima), f'RC das dimensões acima de {_num(limite, 2)}')]),
        Spacer(1, 8), _grafico_colaboradores(dados, rotulos), Spacer(1, 6),
        estilo._p(e, 'Julgadores incluídos no cálculo', 'h2'),
        _lista_colaboradores(e, dados, rotulos),
        Spacer(1, 3),
        estilo._p(e, 'J: julgador intrínseco. JE: julgador exógeno. '
                      'RC individual: razão de consistência das comparações disponíveis do julgador. '
                      'Em cada escopo, as observações disponíveis têm a mesma participação '
                      'na medida de tendência central.', 'nota'),
    ]


# ------------------------------------------------------------------ seção 2

def _saaty(valor):
    """Índice de Saaty como o julgador o vê: 3, 1/3, 1,17."""
    valor = float(valor)
    if valor >= 1:
        return _num(valor, 2).replace(',00', '')
    return '1/' + _num(1 / valor, 2).replace(',00', '')


def _grafico_dimensoes(dados, cores):
    """Pesos das dimensões (barras) ao lado do mapa de calor da matriz pareada agregada."""
    from matplotlib.colors import LogNorm
    dimensoes = dados['dimensoes']
    n = len(dimensoes)
    fig, (ax, mapa) = _eixos(max(2.5, .3 * n + .9), gridspec_kw={'width_ratios': [1.35, 1]}, ncols=2)
    pesos = [float(p) for p in dados['pesos_dimensoes']]
    ax.barh(range(n), pesos, color=[cores[d] for d in dimensoes], height=.62, zorder=3)
    for i, p in enumerate(pesos):
        ax.text(p + max(pesos) * .012, i, _pct(p), va='center', fontsize=7, color=TINTA)
    ax.set_yticks(range(n))
    ax.set_yticklabels([f'D{i + 1} · ' + _rotulo(d, 30) for i, d in enumerate(dimensoes)], fontsize=7)
    ax.invert_yaxis()
    ax.set_xlim(0, max(pesos) * 1.2)
    ax.xaxis.set_major_formatter(lambda v, _: _pct(v, 0))
    ax.set_title('Peso de cada dimensão', fontsize=8, color='#003b5a', fontweight='bold', loc='left')
    _limpar(ax)
    ax.tick_params(axis='y', length=0)
    matriz = [[float(v) if j >= i else float('nan') for j, v in enumerate(linha)] for i, linha in enumerate(dados['matriz_dimensoes'])]
    mapa.imshow(matriz, cmap='RdYlBu', norm=LogNorm(vmin=1 / 9, vmax=9), aspect='equal')
    tamanho = 7 if n <= 6 else 6 if n <= 8 else 5
    for i in range(n):
        for j in range(i, n):
            mapa.text(j, i, _saaty(matriz[i][j]), ha='center', va='center', fontsize=tamanho, color=TINTA)
    mapa.set_xticks(range(n))
    mapa.set_yticks(range(n))
    mapa.set_xticklabels([f'D{i + 1}' for i in range(n)], fontsize=7)
    mapa.set_yticklabels([f'D{i + 1}' for i in range(n)], fontsize=7)
    mapa.xaxis.tick_top()
    mapa.tick_params(length=0, colors=EIXO)
    for lado in mapa.spines.values():
        lado.set_visible(False)
    mapa.set_title('Medida central das notas (linha × coluna)', fontsize=8, color='#003b5a', fontweight='bold',
                   loc='right', pad=16)
    fig.tight_layout(w_pad=2)
    return _figura(fig)


def _grafico_distribuicao_notas(dados):
    """Frequência dos índices de Saaty atribuídos em cada etapa, em percentual das notas."""
    import math as m
    def contar(pares):
        total = [0] * len(ESCALA_SAATY)
        for par in pares:
            for nota in par['notas']:
                total[min(range(len(ESCALA_SAATY)), key=lambda k: abs(m.log(float(nota)) - m.log(ESCALA_SAATY[k])))] += 1
        soma = sum(total) or 1
        return [v / soma for v in total], sum(total)
    dim, n_dim = contar(dados['pares_dimensoes'])
    crit, n_crit = contar([p for g in dados['grupos'] for p in g['pares']])
    fig, ax = _eixos(1.65)
    x = range(len(ESCALA_SAATY))
    ax.bar([k - .2 for k in x], dim, width=.38, color='#1769aa', label=f'Dimensões ({n_dim} notas)', zorder=3)
    ax.bar([k + .2 for k in x], crit, width=.38, color='#217f83', label=f'Critérios ({n_crit} notas)', zorder=3)
    ax.set_xticks(list(x))
    ax.set_xticklabels(['1/9', '1/7', '1/5', '1/3', '1', '3', '5', '7', '9'])
    ax.yaxis.set_major_formatter(lambda v, _: _pct(v, 0))
    ax.set_xlabel('Índice de Saaty (acima de 1: o primeiro elemento do par é preferido; abaixo de 1: o segundo)',
                  fontsize=7, color=EIXO)
    ax.set_title('Distribuição das notas dos julgadores', fontsize=8, color='#003b5a', fontweight='bold', loc='left')
    ax.legend(fontsize=7, frameon=False, loc='upper left')
    _limpar(ax, 'y')
    return _figura(fig)


def _grafico_pesos_locais(dados, cores):
    itens = []
    for grupo in dados['grupos']:
        for nome, peso in zip(grupo['criterios'], grupo['pesos']):
            itens.append((nome, float(peso), grupo['dimensao']))
    fig, ax = _eixos(max(1.5, .165 * len(itens) + .8))
    ax.barh(range(len(itens)), [i[1] for i in itens], color=[cores.get(i[2], '#58657a') for i in itens], height=.66, zorder=3)
    maximo = max([i[1] for i in itens] or [1]) or 1
    for k, (_, peso, _) in enumerate(itens):
        ax.text(peso + maximo * .012, k, _pct(peso, 1), va='center', fontsize=6.5, color=TINTA)
    ax.set_yticks(range(len(itens)))
    ax.set_yticklabels([textwrap.shorten(i[0], 58, placeholder='…') for i in itens], fontsize=6.5)
    ax.invert_yaxis()
    ax.set_xlim(0, maximo * 1.16)
    ax.xaxis.set_major_formatter(lambda v, _: _pct(v, 0))
    ax.set_title('Peso local dos critérios dentro de cada dimensão (segunda etapa)', fontsize=8, color='#003b5a',
                 fontweight='bold', loc='left')
    _limpar(ax)
    ax.tick_params(axis='y', length=0)
    _legenda_dimensoes(ax, [g['dimensao'] for g in dados['grupos']], cores)
    return _figura(fig)


def _secao_notas_e_pesos(e, dados, cores):
    return [
        *_secao(e, '2', 'Notas e pesos de critérios e dimensões',
                'Índices consolidados e pesos resultantes de cada dimensão e critério'),
        _grafico_dimensoes(dados, cores), Spacer(1, 6),
        _grafico_pesos_locais(dados, cores),
    ]


# ------------------------------------------------------------------ seção 3

def _parametros(e, pares):
    """Quadro compacto de rótulo/valor em duas colunas de pares."""
    linhas = []
    for k in range(0, len(pares), 2):
        par = pares[k:k + 2] + [('', '')] * (2 - len(pares[k:k + 2]))
        linhas.append([estilo._p(e, par[0][0], 'celN'), estilo._p(e, par[0][1], 'cel'),
                       estilo._p(e, par[1][0], 'celN'), estilo._p(e, par[1][1], 'cel')])
    tabela = _tabela_ajustada(e, linhas, cabecalho=False, padding=5)
    tabela.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'), ('BACKGROUND', (0, 0), (0, -1), estilo.AZUL_CLARO),
        ('BACKGROUND', (2, 0), (2, -1), estilo.AZUL_CLARO), ('BACKGROUND', (1, 0), (1, -1), estilo.FUNDO),
        ('BACKGROUND', (3, 0), (3, -1), estilo.FUNDO), ('GRID', (0, 0), (-1, -1), .4, estilo.LINHA),
        ('LEFTPADDING', (0, 0), (-1, -1), 5), ('RIGHTPADDING', (0, 0), (-1, -1), 5),
        ('TOPPADDING', (0, 0), (-1, -1), 3), ('BOTTOMPADDING', (0, 0), (-1, -1), 3)]))
    return tabela


def _secao_parametros(e, dados):
    return [
        *_secao(e, '3', 'Parâmetros de cálculo', 'Condições em que os pesos foram calculados'),
        _parametros(e, [
            ('Análise', f'{dados["analise_nome"]} ({dados["analise_codigo"]})'),
            ('Julgamento', dados['ambiente_nome'] + (f' ({dados["ambiente_codigo"]})' if dados['ambiente_codigo'] else '')),
            ('Tipo de cálculo', 'Parcial (sem homologação)' if dados['parcial'] else 'Final'),
            ('Prazo de preenchimento', estilo.hora(dados['prazo_preenchimento']) if dados.get('prazo_preenchimento')
             else 'Não registrado na fotografia desta análise'),
            ('Julgadores incluídos', f'{len(dados["julgadores"])} observações incluídas; {dados["convidados"]} participantes '
                                     f'intrínsecos ({dados["respostas_recebidas"]} respostas recebidas)'),
            ('Tendência central', MEDIDAS.get(dados['medida'], dados['medida'])),
            ('RC máximo', _num(dados['rc_maximo'], 2)),
            ('Base dos pesos', BASES.get(dados['base_pesos'], dados['base_pesos'])),
            ('Calculado em', estilo.hora(dados['calculado_em'])),
        ]),
        Spacer(1, 10),
    ]


# ------------------------------------------------------------------ seção 4

def _grafico_global(dados, cores):
    linhas = dados['criterios']
    fig, ax = _eixos(max(2, .32 * len(linhas) + 1))
    finais = [float(r['final']) for r in linhas]
    ax.barh(range(len(linhas)), finais, color=[cores.get(r['dimensao'], '#58657a') for r in linhas], height=.66, zorder=3)
    com_faixa = [k for k, r in enumerate(linhas) if r['minimo'] is not None and r['maximo'] is not None]
    if com_faixa:
        ax.errorbar([finais[k] for k in com_faixa], com_faixa,
                    xerr=[[max(finais[k] - float(linhas[k]['minimo']), 0) for k in com_faixa],
                          [max(float(linhas[k]['maximo']) - finais[k], 0) for k in com_faixa]],
                    fmt='none', ecolor='#4a5d6e', elinewidth=.7, capsize=1.8, capthick=.7, zorder=4, alpha=.8)
    maximo = max(max(finais, default=0), max([float(linhas[k]['maximo']) for k in com_faixa], default=0)) or 1
    for k, valor in enumerate(finais):
        topo = float(linhas[k]['maximo']) if k in com_faixa else valor
        ax.text(max(topo, valor) + maximo * .012, k, _pct(valor), va='center', fontsize=6.8, color=TINTA, fontweight='bold')
    ax.set_yticks(range(len(linhas)))
    ax.set_yticklabels([f'{r["posicao"]}. {r["codigo"]} · ' + textwrap.shorten(r['criterio'], 44, placeholder='…')
                        for r in linhas], fontsize=6.8)
    ax.invert_yaxis()
    ax.set_xlim(0, maximo * 1.14)
    ax.xaxis.set_major_formatter(lambda v, _: _pct(v, 0))
    ax.set_title('Ranking dos pesos globais dos critérios', fontsize=8, color='#003b5a', fontweight='bold', loc='left')
    _limpar(ax)
    ax.tick_params(axis='y', length=0)
    from matplotlib.lines import Line2D
    extra = [Line2D([], [], color='#4a5d6e', linewidth=.8, marker='|', markersize=6,
                    label='faixa mín–máx entre julgadores')] if com_faixa else []
    _legenda_dimensoes(ax, dados['dimensoes'], cores, extra)
    return _figura(fig)


def _tabela_ranking(e, dados):
    linhas = [['Rank', 'Cód.', 'Critério', 'Dimensão', 'Peso da dimensão', 'Peso do critério', 'Peso global']] + [
        [r['posicao'], r['codigo'], r['criterio'], r['dimensao'], _pct(r['peso_dimensao']), _pct(r['bruto']),
         _pct(r['final'])] for r in dados['criterios']]
    linhas.append(['\u00a0', '\u00a0', 'Soma dos pesos globais', '\u00a0', '\u00a0', '\u00a0', _pct(sum(float(r['final']) for r in dados['criterios']))])
    tabela = _tabela_ajustada(e, linhas, direita=(4, 5, 6))
    tabela.setStyle(TableStyle([('LINEABOVE', (0, -1), (-1, -1), .8, estilo.VERDE),
                                ('BACKGROUND', (0, -1), (-1, -1), estilo.AZUL_CLARO)]))
    return tabela


def _tabela_consistencia(e, dados):
    limite = dados['rc_maximo']
    lambdas = [dados['resultado_dimensoes'].get('lambdaMax')] + [
        g['resultado'].get('lambdaMax') for g in dados['grupos'] if len(g['criterios']) > 1]
    linhas = [['Matriz', 'λ máx.', 'RC', 'Situação']]
    for m, lamb in zip(dados['consistencia'], lambdas):
        linhas.append([m['rotulo'], _num(lamb), _num(m['rc']), 'Consistente' if float(m['rc']) <= limite else 'Acima do limite'])
    return _tabela_ajustada(e, linhas, direita=(1, 2))


def _tabela_ranking_dimensoes(e, dados):
    quantidade = {g['dimensao']: len(g['criterios']) for g in dados['grupos']}
    pesos = [float(p) for p in dados['pesos_dimensoes']]
    ordem = sorted(range(len(pesos)), key=lambda i: -pesos[i])
    linhas = [['Rank', 'Cód.', 'Dimensão', 'Nº de critérios', 'Peso da dimensão']] + [
        [posicao, f'D{i + 1}', dados['dimensoes'][i], quantidade.get(dados['dimensoes'][i], 0), _pct(pesos[i])]
        for posicao, i in enumerate(ordem, 1)]
    linhas.append(['\u00a0', '\u00a0', 'Soma dos pesos das dimensões', '\u00a0', _pct(sum(pesos))])
    tabela = _tabela_ajustada(e, linhas, direita=(3, 4))
    tabela.setStyle(TableStyle([('LINEABOVE', (0, -1), (-1, -1), .8, estilo.VERDE),
                                ('BACKGROUND', (0, -1), (-1, -1), estilo.AZUL_CLARO)]))
    return tabela


def _tabela_ranking_por_dimensao(e, dados):
    """Critérios ordenados pelo peso local dentro da própria dimensão; dimensões na ordem do seu peso."""
    globais = {r['indice']: r for r in dados['criterios']}
    peso_dimensao = dict(zip(dados['dimensoes'], (float(p) for p in dados['pesos_dimensoes']), strict=True))
    linhas = [['Dimensão', 'Pos.', 'Cód.', 'Critério', 'Peso local', 'Peso global']]
    for grupo in sorted(dados['grupos'], key=lambda g: -peso_dimensao[g['dimensao']]):
        unico = len(grupo['criterios']) == 1
        ordem = sorted(range(len(grupo['criterios'])), key=lambda k: -float(grupo['pesos'][k]))
        for posicao, k in enumerate(ordem, 1):
            linha = globais[grupo['indices'][k]]
            linhas.append([grupo['dimensao'] if posicao == 1 else '\u00a0', posicao, linha['codigo'], linha['criterio'],
                           _pct(grupo['pesos'][k]) + (' (único)' if unico else ''), _pct(linha['final'])])
    return _tabela_ajustada(e, linhas, direita=(4, 5))


def _secao_resultados(e, dados, cores):
    unicos = [g['dimensao'] for g in dados['grupos'] if len(g['criterios']) == 1]
    nota_unico = (' Em dimensão com critério único (' + ', '.join(unicos) + '), o peso local é 100% e o peso global '
                  'é igual ao peso da dimensão; o peso global desse critério decorre da estrutura '
                  'da matriz, sem comparação com outros critérios.') if unicos else ''
    return [
        *_secao(e, '4', 'Resultados', 'Pesos das dimensões, dos critérios em cada dimensão e dos pesos globais'),
        KeepTogether([estilo._p(e, '4.1 Pesos das dimensões', 'h2'), _tabela_ranking_dimensoes(e, dados), Spacer(1, 3),
                      estilo._p(e, 'Pesos obtidos na primeira etapa, pela comparação pareada das dimensões. '
                                    'A soma dos pesos das dimensões é 100%.', 'nota')]),
        Spacer(1, 8),
        KeepTogether([estilo._p(e, '4.2 Pesos dos critérios em cada dimensão', 'h2'), _tabela_ranking_por_dimensao(e, dados),
                      Spacer(1, 3),
                      estilo._p(e, 'Peso local: peso do critério dentro da própria dimensão (soma 100% em cada dimensão).'
                                + nota_unico, 'nota')]),
        PageBreak(), estilo._p(e, '4.3 Ranking global dos critérios', 'h2'),
        _grafico_global(dados, cores), Spacer(1, 8),
        _tabela_ranking(e, dados), Spacer(1, 3),
        estilo._p(e, 'Peso global = peso do critério × peso da dimensão. A soma dos pesos globais é 100%.' + nota_unico, 'nota'),
        KeepTogether([estilo._p(e, 'Consistência das matrizes agregadas', 'h2'), _tabela_consistencia(e, dados),
                      Spacer(1, 3),
                      estilo._p(e, 'RC acima do limite indica comparações que merecem revisão; λ máx. é o maior autovalor '
                                    'da matriz pareada agregada.', 'nota')]),
    ]


def _tabela_indices_par(e, observacoes, largura):
    cabecalho = ParagraphStyle('indicesCabecalho', parent=e['celN'], textColor=colors.white,
                              alignment=1, wordWrap='LTR')
    linhas = [[Paragraph(escape(texto), cabecalho) for texto in
               ['Código', 'Nome do colaborador', 'Instituição', 'Índice atribuído']]]
    centralizado = ParagraphStyle('indicesValor', parent=e['cel'], alignment=1)
    estilos = {**e, 'cel': ParagraphStyle('indicesTexto', parent=e['cel'], wordWrap='LTR')}
    linhas += [[Paragraph(escape(j['codigo']), centralizado), estilo._p(estilos, j['nome'], 'cel'),
                estilo._p(estilos, j.get('instituicao'), 'cel'),
                Paragraph(_num(j['valor'], 3), centralizado)] for j in observacoes]
    larguras = [largura * f for f in (.12, .34, .32, .22)]
    tabela = estilo._tabela(estilos, linhas, larguras, cabecalho=False)
    tabela.repeatRows = 1
    tabela.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), estilo.AZUL),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#edf4f8')]),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE')]))
    alturas = []
    for i, linha in enumerate(linhas):
        altura = max(celula.wrap(coluna - 6, estilo.ALTURA)[1]
                     for celula, coluna in zip(linha, larguras, strict=True))
        padding = max(2, (25 - altura) / 2) if i else 2
        alturas.append(altura + 2 * padding)
        tabela.setStyle(TableStyle([('TOPPADDING', (0, i), (-1, i), padding),
                                   ('BOTTOMPADDING', (0, i), (-1, i), padding)]))
    return tabela, alturas


class _ReguasComparacao(Flowable):
    def __init__(self, escopo, observacoes, largura, alturas):
        super().__init__()
        self.escopo = escopo
        self.observacoes = observacoes
        self.alturas = alturas
        self.width = largura
        self.height = sum(alturas)
        self.hAlign = 'LEFT'

    def draw(self):
        canvas = self.canv
        passos = list(reversed(ESCALA_SAATY))
        unidade = 25 / 3
        forma = 'sicard_regua_saaty'
        if not canvas.hasForm(forma):
            # O mesmo gradiente vetorial é reutilizado por todas as réguas do documento.
            canvas.beginForm(forma, 0, 0, 1, 1)
            paleta = [colors.HexColor(c) for c in (
                '#7b1a1a', '#c0392b', '#f4a7a0', '#f5f5f5', '#a9cdec', '#2f6fad', '#0d3b66')]
            posicoes = [0, .18, .4, .5, .6, .82, 1]
            for i in range(256):
                posicao = i / 255
                trecho = min(max(k for k, ponto in enumerate(posicoes) if ponto <= posicao), len(paleta) - 2)
                fracao = (posicao - posicoes[trecho]) / (posicoes[trecho + 1] - posicoes[trecho])
                a, b = paleta[trecho], paleta[trecho + 1]
                canvas.setFillColorRGB(a.red + (b.red - a.red) * fracao,
                                       a.green + (b.green - a.green) * fracao,
                                       a.blue + (b.blue - a.blue) * fracao)
                canvas.rect(i / 256, 0, 1 / 256 + .00001, 1, stroke=0, fill=1)
            canvas.endForm()

        def texto(x, y, valor, tamanho: float = 6.5, cor=TINTA, negrito=False, esquerda=False):
            canvas.setFillColor(colors.HexColor(cor))
            canvas.setFont('Helvetica-Bold' if negrito else 'Helvetica', tamanho)
            linhas = str(valor).split('\n')
            for i, linha in enumerate(linhas):
                desenhar = canvas.drawString if esquerda else canvas.drawCentredString
                desenhar(x * self.width, y + ((len(linhas) - 1) / 2 - i) * tamanho * 1.15
                         - tamanho * .35, linha)

        topo = self.height - self.alturas[0]
        for i, julgador in enumerate(self.observacoes):
            valor = julgador['valor']
            altura = self.alturas[i + 1]
            y = topo - altura / 2
            indice = min(range(len(passos)), key=lambda k: abs(math.log(passos[k]) - math.log(valor)))
            texto(.035, y, julgador['codigo'], negrito=True)
            sigla = 'DM' if self.escopo == 'Dimensões' else 'CT'
            texto(.15, y, sigla + ' 1', 6, '#7b1a1a')
            texto(.97, y, sigla + ' 2', 6, '#0d3b66')
            canvas.saveState()
            canvas.translate(self.width * .25, y - unidade * .12)
            canvas.scale(self.width * .63, unidade * .24)
            canvas.doForm(forma)
            canvas.restoreState()
            for k, passo in enumerate(passos):
                x = (.25 + .63 * k / 8) * self.width
                canvas.setStrokeColor(colors.HexColor(EIXO))
                canvas.setLineWidth(.5)
                canvas.line(x, y - unidade * .22, x, y + unidade * .22)
                rotulo_valor = _num(valor, 3) if k == indice else str(int(passo)) if passo >= 1 else _num(passo, 3)
                texto(x / self.width, y - unidade * .85, rotulo_valor, 5.5, negrito=k == indice)
            canvas.setFillColor(colors.HexColor('#116593'))
            canvas.setStrokeColor(colors.HexColor('#003b5a'))
            canvas.setLineWidth(1.5)
            canvas.roundRect((.25 + .63 * indice / 8) * self.width - 2, y - 3,
                             4, 6, 1, stroke=1, fill=1)
            canvas.setStrokeColor(colors.HexColor(GRADE))
            canvas.setLineWidth(.5)
            topo -= altura
            canvas.line(0, topo, self.width, topo)


def _comparacoes_individuais(e, respostas, ambiente):
    from api.services import comparacao_colaborativa_service as service
    from api.services.julgadores_exogenos import escopos

    historia: list[Flowable] = [estilo._p(e, 'Comparações pareadas por par — todos os julgadores', 'h2'),
                estilo._p(e, 'Mesmas tabelas e réguas da seção “Índices de intensidade de importância de Saaty”, '
                              'agrupadas por par: todas as respostas de J e JE lado a lado na mesma leitura. '
                              'Cada linha da tabela e do gráfico identifica um julgador. O seletor à esquerda '
                              'favorece DM/CT 1; à direita, DM/CT 2; no centro (1), igualdade. '
                              'Ausências não são preenchidas.', 'nota')]
    catalogo = {'Dimensões': {}, 'Critérios': {}}
    for i, resposta in enumerate(respostas):
        stats = resposta.get('estatisticas') or {}
        codigo = (stats.get('exogeno') or {}).get('codigo') or f'J{i + 1}'
        criterios_resposta = service._criterios_resposta(ambiente, resposta)
        nomes = service._criterio_nomes(criterios_resposta)
        etapas = []
        if ambiente.get('modo_comparacao') == 'dimensoes':
            etapas.append(('Dimensões', nomes, resposta['matriz_comparacao']))
        else:
            if 'dimensoes' in escopos(resposta):
                etapa = stats.get('julgamento_dimensoes') or {}
                if etapa.get('matriz'):
                    dimensoes = etapa.get('dimensoes') or list(service._grupos_comparacao(
                        service._criterios_resposta(ambiente, resposta)))
                    etapas.append(('Dimensões', dimensoes, etapa['matriz']))
            if 'criterios' in escopos(resposta):
                etapas.append(('Critérios', nomes, resposta['matriz_comparacao']))
        for escopo, itens, matriz in etapas:
            grupos = (list(service._grupos_comparacao(criterios_resposta).values())
                      if escopo == 'Critérios' and ambiente.get('modo_comparacao') in {'duas_etapas', 'por_grupo'}
                      else [list(range(len(itens)))])
            for grupo in grupos:
                for posicao, a in enumerate(grupo):
                    for b in grupo[posicao + 1:]:
                        chave = (itens[a], itens[b])
                        observacoes = catalogo[escopo].setdefault(chave, [])
                        if matriz[a][b] is not None:
                            observacoes.append({'codigo': codigo, 'nome': resposta['nome_completo'],
                                                'instituicao': resposta.get('instituicao'),
                                                'valor': float(matriz[a][b])})
    for escopo, pares in catalogo.items():
        for numero, ((primeiro, segundo), observacoes) in enumerate(pares.items(), 1):
            inicio = 0
            while inicio < len(observacoes):
                fim = min(inicio + 15, len(observacoes))
                largura_tabela, largura_grafico = estilo.LARGURA * .60, estilo.LARGURA * .40 - 8
                while True:
                    lote = observacoes[inicio:fim]
                    tabela, alturas = _tabela_indices_par(e, lote, largura_tabela)
                    if tabela.wrap(largura_tabela, estilo.ALTURA)[1] <= estilo.ALTURA - 100 or fim - inicio == 1:
                        break
                    fim = inicio + (fim - inicio) // 2
                faixa = (f' · observações {inicio + 1}–{inicio + len(lote)} de {len(observacoes)}'
                         if inicio or fim < len(observacoes) else '')
                grafico = _ReguasComparacao(escopo, lote, largura_grafico, alturas)
                painel = Table([[tabela, '', grafico]], colWidths=[largura_tabela, 8, largura_grafico],
                               hAlign='LEFT')
                painel.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP'),
                                            ('LEFTPADDING', (0, 0), (-1, -1), 0),
                                            ('RIGHTPADDING', (0, 0), (-1, -1), 0),
                                            ('TOPPADDING', (0, 0), (-1, -1), 0),
                                            ('BOTTOMPADDING', (0, 0), (-1, -1), 0)]))
                sigla = 'DM' if escopo == 'Dimensões' else 'CT'
                historia.append(KeepTogether([
                    estilo._p(e, f'{escopo} · Par {numero} — {primeiro} × {segundo}{faixa}', 'h2'),
                    estilo._p(e, f'{sigla} 1: {primeiro} · {sigla} 2: {segundo}', 'nota'),
                    painel, Spacer(1, 8)]))
                inicio = fim
    return historia


def _anexo_inclusoes(e, dados):
    historia = []
    exogenos = [j for j in dados['julgadores'] if j.get('exogeno')]
    if exogenos:
        historia += [PageBreak(), estilo._p(e, 'Anexo A — Registro da inclusão de julgadores exógenos', 'h1'),
                     estilo._p(e, 'Foram incorporadas observações de outros julgamentos mediante correspondência '
                                   'integral dos conjuntos e confirmação do responsável. Cada observação participa '
                                   'somente do escopo compatível: dimensões e/ou critérios. Ausências não recebem '
                                   'valores imputados. O número de observações pode diferir entre as etapas; '
                                   'o universo de dimensões e critérios permanece inalterado.', 'corpo'),
                     estilo._p(e, 'As faixas de pesos individuais, quando disponíveis, consideram somente respostas '
                                   'intrínsecas completas. Não se atribuem pesos globais individuais a observações '
                                   'exógenas restritas a uma etapa.', 'nota'),
                     estilo._p(e, f'Observações de dimensões: {dados.get("observacoes_dimensoes", 0)}; '
                                   f'observações de critérios: {dados.get("observacoes_criterios", 0)}.', 'corpo')]
        linhas = [['Cód.', 'Origem', 'Escopos', 'Registro da inclusão']]
        for julgador in exogenos:
            origem = julgador['exogeno']
            associacao = "; ".join(
                f'Grupo de comparação — etapa {grupo[-1]}: {"dimensões" if escopo == "dimensoes" else "critérios"}'
                for escopo, grupo in (origem.get("associacao") or {}).items())
            linhas.append([
                julgador["codigo"], f'{origem["origem_nome"]} ({origem["origem_id"]})',
                ", ".join("dimensões" if s == "dimensoes" else "critérios" for s in origem["escopos"]),
                f'Resposta: {origem["resposta_id"]}; inclusão em {origem["incluido_em"]}; '
                f'responsável: {origem["incluido_por"]}.'
                + (f' Associação declarada nesta análise: {associacao}.' if associacao else ''),
            ])
        historia.append(_tabela_ajustada(e, linhas))
    return historia


def documento_pareado(dados):
    e = estilo._estilos()
    analise, ambiente, respostas = dados['analise'], dados['ambiente'], dados['respostas']
    julgadores = [{'nome': r['nome_completo'], 'codigo': (r.get('estatisticas') or {}).get('exogeno', {}).get('codigo') or f'J{i + 1}',
                   'rc_dimensoes': r.get('razao_consistencia'),
                   'resposta': r,
                   'exogeno': (r.get('estatisticas') or {}).get('exogeno')} for i, r in enumerate(respostas)]
    registro = analise.get('estatisticas_analise') or {}
    parcial = bool(registro.get('parcial'))
    titulo = 'Relatório parcial da análise AHP' if parcial else 'Relatório final da análise AHP'
    historia = [_hero(e), Spacer(1, 10), estilo._p(e, titulo, 'h1'),
                estilo._p(e, f'{ambiente.get("nome", "")} — {analise["nome"]} ({analise["codigo"]})', 'h2'),
                estilo._p(e, f'Código do relatório: {dados["codigo_relatorio"]}', 'corpo')]
    if parcial:
        historia += [_faixa(e, 'Cálculo parcial: os resultados consideram somente as respostas recebidas '
                               'até o momento, podem mudar com novas respostas e não podem ser homologados.'),
                     Spacer(1, 8)]
    historia += [*_secao(e, '1', 'Colaboradores', 'Quem respondeu e entrou no cálculo'),
                 estilo._p(e, 'Julgadores incluídos no cálculo', 'h2'),
                 _lista_colaboradores(e, {'julgadores': julgadores}, [j['codigo'] for j in julgadores]),
                 Spacer(1, 3),
                 estilo._p(e, 'J: julgador intrínseco. JE: julgador exógeno. '
                               'RC: razão de consistência da comparação de cada julgador.', 'nota')]
    historia += [PageBreak(), *_secao(e, '2', 'Notas e pesos de critérios e dimensões',
                 'Índices consolidados e pesos resultantes de cada dimensão e critério'),
                 estilo._p(e, 'Pesos resultantes das dimensões' if ambiente.get('modo_comparacao') == 'dimensoes'
                               else 'Pesos resultantes dos critérios', 'h2'),
                 _tabela_ajustada(e, [['Dimensão' if ambiente.get('modo_comparacao') == 'dimensoes' else 'Critério',
                                    'Peso resultante']] +
                                [[n, _pct(p)] for n, p in zip(dados['criterios'], analise['pesos_consolidados'], strict=True)],
                                direita=(1,))]
    historia += [PageBreak(), *_secao(e, '3', 'Parâmetros de cálculo',
                 'Condições em que os pesos foram calculados'),
                 _parametros(e, [
                     ('Análise', f'{analise["nome"]} ({analise["codigo"]})'),
                     ('Julgamento', ambiente.get('nome', '')),
                     ('Tipo de cálculo', 'Parcial (sem homologação)' if parcial else 'Final'),
                     ('Julgadores incluídos', str(len(julgadores))),
                     ('Método de agregação', MEDIDAS.get(analise['metodo_agregacao'], analise['metodo_agregacao'])),
                     ('RC da matriz agregada', _num(analise['razao_consistencia'])),
                     ('Calculado em', estilo.hora(registro.get('calculado_em') or analise.get('criado_em'))),
                 ]), Spacer(1, 10),
                 *_secao(e, '4', 'Resultados', 'Pesos obtidos pelo método AHP'),
                 KeepTogether([estilo._p(e, 'Pesos finais', 'h2'),
                 _tabela_ajustada(e, [['Critério', 'Peso']] +
                                [[n, _pct(p)] for n, p in zip(dados['criterios'], analise['pesos_consolidados'], strict=True)],
                                direita=(1,))])]
    historia += _anexo_inclusoes(e, {'julgadores': julgadores,
                                'observacoes_dimensoes': sum('dimensoes' in (j['exogeno'] or {}).get('escopos', ['dimensoes'] if ambiente.get('modo_comparacao') == 'dimensoes' else []) for j in julgadores),
                                'observacoes_criterios': sum('criterios' in (j['exogeno'] or {}).get('escopos', [] if ambiente.get('modo_comparacao') == 'dimensoes' else ['criterios']) for j in julgadores)})
    buffer = BytesIO()
    estilo._construir(buffer, 'Análise AHP', historia)
    return buffer.getvalue()


def documento(dados):
    e = estilo._estilos()
    parcial = dados['parcial']
    rotulos = [j.get('codigo') or f'J{k + 1}' for k, j in enumerate(dados['julgadores'])]
    cores = _cores_dimensoes(dados['dimensoes'])
    titulo = 'Relatório parcial dos pesos globais dos critérios' if parcial else 'Relatório final dos pesos globais dos critérios'
    historia = [_hero(e), Spacer(1, 10), estilo._p(e, titulo, 'h1'),
                estilo._p(e, f'{dados["ambiente_nome"]} — análise {dados["analise_nome"]} ({dados["analise_codigo"]})', 'h2'),
                estilo._p(e, f'Código do relatório: {dados["codigo_relatorio"]}', 'corpo')]
    if parcial:
        historia += [_faixa(e, f'Cálculo parcial: {dados["respostas_recebidas"]} de {dados["convidados"]} participantes '
                               f'responderam até {estilo.hora(dados["calculado_em"])}. Os resultados consideram somente as '
                               'respostas recebidas até o momento, podem mudar com novas respostas e não podem ser homologados.'),
                     Spacer(1, 8)]
    elif dados.get('prazo_encerrado'):
        historia += [_faixa(e, 'Cálculo final: prazo de preenchimento encerrado. '
                               'Participantes sem resposta não impedem o cálculo final. '
                               'Somente respostas enviadas são consideradas; respostas incompletas são preservadas, '
                               'mas não entram no cálculo.'),
                     Spacer(1, 8)]
    historia += _secao_colaboradores(e, dados, rotulos)
    historia += [PageBreak(), *_secao_notas_e_pesos(e, dados, cores)]
    historia += [PageBreak(), *_secao_parametros(e, dados), *_secao_resultados(e, dados, cores)]
    historia += _anexo_inclusoes(e, dados)
    buffer = BytesIO()
    estilo._construir(buffer, 'Pesos globais dos critérios', historia)
    return buffer.getvalue()
