const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs'), http = require('node:http'), path = require('node:path');
const {execFileSync} = require('node:child_process');
const root = path.resolve(__dirname, '../..');
const python = path.join(root, '.venv', 'Scripts', 'python.exe');

const objetivoLongo = 'Objetivo completo '.repeat(10).trim();
const dados = tipo => Array.from({length: 20}, (_, i) => ({
  id: `${tipo.toUpperCase()}-${String(i).padStart(2, '0')}`, codigo: `${tipo}-${i}`,
  nome: `Demanda ${tipo} ${i}`, status: 'cadastro_rascunho', objetivo: objetivoLongo,
  criadoEm: new Date(Date.UTC(2026, 0, 20 - i)).toISOString(),
}));

(async () => {
  // A rota restrita exige sessão no banco; o template é renderizado pelo mesmo ambiente Jinja da aplicação.
  const html = execFileSync(python, ['-B', '-X', 'utf8', '-c', [
    'from api.server import app, templates', 'from starlette.requests import Request',
    'req = Request({"type": "http", "method": "GET", "path": "/restrict/demandas/", "headers": [], "query_string": b"", "server": ("local", 80), "scheme": "http", "root_path": "", "app": app})',
    'print(templates.get_template("paginas/admin/demandas.html").render(request=req, access_read_only=False, access_module="mocad", access_profile="ADMIN", access_policy={"modulo": "mocad", "permissoes": [], "perfil_nome": "ADMIN"}, can_page=lambda p: True))',
  ].join('\n')], {cwd: root, encoding: 'utf8'});
  const server = http.createServer((req, res) => {
    const nome = new URL(req.url, 'http://local').pathname;
    if (nome === '/restrict/demandas/') { res.setHeader('Content-Type', 'text/html; charset=utf-8'); res.end(html); return; }
    const relativo = nome.startsWith('/restrict/') && nome.endsWith('.js') ? nome.replace(/^\/restrict\//, '/admin/') : nome;
    const arquivo = path.resolve(root, '.' + relativo);
    if (path.relative(root, arquivo).startsWith('..')) { res.writeHead(403).end(); return; }
    fs.readFile(arquivo, (erro, conteudo) => {
      if (erro) { res.writeHead(404).end(); return; }
      res.setHeader('Content-Type', arquivo.endsWith('.js') ? 'text/javascript; charset=utf-8' : arquivo.endsWith('.css') ? 'text/css' : 'application/octet-stream');
      res.end(conteudo);
    });
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  let browser;
  try {
    browser = await chromium.launch({channel: process.env.SICARD_TEST_BROWSER || 'msedge', headless: true});
    const page = await browser.newPage({viewport: {width: 1440, height: 1000}, acceptDownloads: true});
    const erros = [];
    page.on('pageerror', e => erros.push(e.stack || e.message));
    await page.route('https://**/*', route => route.abort());
    await page.route('**/api/**', route => {
      const p = new URL(route.request().url()).pathname;
      const json = p.endsWith('/auth/me') ? {id: 'u', nome: 'Teste', tipo_usuario: 'ADMIN'}
        : p === '/api/auth/session' ? {authenticated: true}
        : p === '/api/demandas/internas' ? dados('projeto')
        : p === '/api/planos/internas' ? dados('plano')
        : p === '/api/programas/internas' ? dados('programa') : [];
      return route.fulfill({json});
    });
    await page.goto(`http://127.0.0.1:${server.address().port}/restrict/demandas/`);
    await page.waitForFunction(() => document.querySelectorAll('[data-demandas-body="projeto"] tr').length === 15);
    const exportar = page.locator('#btn-bulk-export');
    assert.equal(await exportar.getAttribute('title'), 'Exportar selecionados para XLSX');
    assert.equal(await exportar.isDisabled(), true, 'sem seleção, exportação desabilitada');
    const ordem = await page.locator('#bulk-actions > button').evaluateAll(bs => bs.map(b => b.id));
    assert.deepEqual(ordem, ['btn-bulk-edit', 'btn-bulk-cancel', 'btn-bulk-save', 'btn-bulk-delete', 'btn-bulk-export'], 'exportar após excluir');

    // Seleção em duas páginas: a exportação inclui todas as demandas marcadas.
    await page.locator('[data-demandas-body="projeto"] .row-select').nth(0).check();
    await page.locator('[data-demandas-body="projeto"] .row-select').nth(2).check();
    await page.locator('#pagination-next').click();
    await page.locator('[data-demandas-body="projeto"] .row-select').nth(0).check();
    assert.equal(await exportar.isDisabled(), false);

    await page.waitForTimeout(400); // .admin-icon-btn tem transição de cor de 0,15 s
    const estilo = await exportar.evaluate(b => { const s = getComputedStyle(b), d = getComputedStyle(document.querySelector('#btn-bulk-delete'));
      return {cor: s.color, borda: s.borderTopColor, fundo: s.backgroundColor, w: s.width, h: s.height, raio: s.borderTopLeftRadius, dw: d.width, dh: d.height, draio: d.borderTopLeftRadius}; });
    assert.equal(estilo.cor, 'rgb(22, 101, 52)');
    assert.equal(estilo.borda, 'rgb(14, 67, 34)');
    assert.equal(estilo.fundo, 'rgb(255, 255, 255)');
    assert.deepEqual([estilo.w, estilo.h, estilo.raio], [estilo.dw, estilo.dh, estilo.draio], 'mesma geometria dos demais botões');

    const [download] = await Promise.all([page.waitForEvent('download'), exportar.click()]);
    assert.equal(download.suggestedFilename(), 'Demandas_projetos_selecionados.xlsx');
    const destino = path.join(require('node:os').tmpdir(), `sicard-export-${process.pid}.xlsx`);
    await download.saveAs(destino);
    const planilha = JSON.parse(execFileSync(python, ['-B', '-X', 'utf8', '-c',
      'import json, sys, openpyxl; ws = openpyxl.load_workbook(sys.argv[1]).active; print(json.dumps({"aba": ws.title, "linhas": [[c.value for c in r] for r in ws.iter_rows()]}))', destino], {encoding: 'utf8'}));
    fs.rmSync(destino, {force: true});
    assert.equal(planilha.aba, 'Projetos');
    const [cabecalho, ...linhas] = planilha.linhas;
    assert.deepEqual(cabecalho.slice(0, 4), ['Status', 'Processo SEI', 'Código', 'Projeto']);
    assert.ok(!cabecalho.includes('Ações'), 'sem colunas de interface');
    assert.deepEqual(linhas.map(l => l[2]), ['PROJETO-00', 'PROJETO-02', 'PROJETO-15'], 'somente selecionados, na ordem da tabela');

    // Programa: textos truncados na tela saem completos na planilha.
    await page.locator('#tipo-tabs [data-tipo="programa"]').click();
    await page.waitForFunction(() => document.querySelectorAll('[data-demandas-body="programa"] tr').length === 15);
    assert.equal(await exportar.isDisabled(), true, 'troca de tipo limpa a seleção');
    await page.locator('[data-demandas-body="programa"] .row-select').nth(1).check();
    const [download2] = await Promise.all([page.waitForEvent('download'), exportar.click()]);
    assert.equal(download2.suggestedFilename(), 'Demandas_programas_selecionados.xlsx');
    const destino2 = path.join(require('node:os').tmpdir(), `sicard-export2-${process.pid}.xlsx`);
    await download2.saveAs(destino2);
    const planilha2 = JSON.parse(execFileSync(python, ['-B', '-X', 'utf8', '-c',
      'import json, sys, openpyxl; ws = openpyxl.load_workbook(sys.argv[1]).active; print(json.dumps([[c.value for c in r] for r in ws.iter_rows()]))', destino2], {encoding: 'utf8'}));
    fs.rmSync(destino2, {force: true});
    const col = planilha2[0].indexOf('Objetivo');
    assert.equal(planilha2[1][col], objetivoLongo);
    assert.deepEqual(erros, []);
    console.log('PASS: exportação XLSX das demandas selecionadas (várias páginas, ordem da tabela, nome padrão, texto completo, cores e geometria do botão). APIs simuladas.');
  } finally { if (browser) await browser.close(); await new Promise(resolve => server.close(resolve)); }
})().catch(error => { console.error(error); process.exitCode = 1; });
