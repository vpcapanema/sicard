// Estados e telemetria controlados; nenhum arquivo é gravado no acervo.
const {chromium}=require('playwright');const assert=require('node:assert/strict');
(async()=>{const browser=await chromium.launch({headless:true,args:['--no-sandbox','--no-proxy-server','--enable-unsafe-swiftshader']});
try{
const p=await browser.newPage(),errors=[];let estado='executando',exportacoes=0,cancelamentos=0,erroPacote=false;
p.on('pageerror',e=>errors.push(e.message));
const job=()=>({id:'j1',status:estado,cancelavel:estado==='executando',percentual:33,progresso_tarefa:65,
 etapa:'Preparando atributos',etapas:[{sequencia:1,mensagem:'Municípios carregados.'},{sequencia:2,mensagem:'Preparando indicador 13 de 20.'}],erro:estado==='erro'?'Geração indisponível no teste.':null});
await p.route('**/api/**',async r=>{
 const path=new URL(r.request().url()).pathname;
 if(path.includes('/auth/'))return r.fulfill({json:{authenticated:true,id:'teste',username:'analista',nome:'Teste',tipo_usuario:'ADMIN'}});
 if(path.endsWith('/categorias'))return r.fulfill({json:{categorias:[{id:'social',nome:'Social'}]}});
 if(path.endsWith('/catalog'))return r.fulfill({json:{municipalities:645,attributes:[{id:'pop',label:'População',field:'populacao_2022',source:'IBGE · Censo 2022',year:2022,theme:'01_populacao',unit:'pessoas',coverage:645,detail:'{}'}]}});
 if(path.endsWith('/preview'))return r.fulfill({json:{rows:[],fields:[],totalAttributes:1}});
 if(path.endsWith('/jobs')){assert.equal(r.request().postDataJSON().format,'geojson');exportacoes++;return r.fulfill({json:job()});}
 if(path.endsWith('/cancelar')){cancelamentos++;estado='cancelado';return r.fulfill({json:job()});}
 if(path.endsWith('/jobs/j1'))return r.fulfill({json:job()});
 if(path.endsWith('/pacote')){
  if(erroPacote)return r.fulfill({status:503,json:{detail:'A camada foi gerada, mas não foi possível baixar o pacote salvo no Storage. Consulte as saídas no acervo; não gere outra camada apenas para repetir o download.'}});
  return r.fulfill({contentType:'application/zip',headers:{'X-Camada-Arquivo':'data/geoespacial/teste.fgb','X-Camada-Id':'teste-gerado'},body:'ZIP simulado'});
 }
 return r.fulfill({json:[]});
});
await p.goto('http://127.0.0.1:8730/restrict/geoespacial/gerador-camadas-territoriais/?categoria=social',{waitUntil:'domcontentloaded'});
await p.locator('#admin-session-bar:not(.hidden)').waitFor();
assert.match(await p.locator('#admin-session-bar').textContent(),/Teste.*analista.*Administrador/s);
await p.locator('#territorial-category').selectOption('social');
await p.locator('.mlb-attribute input').check();
assert.equal(await p.locator('.mlb-output select').locator('option').count(),4);
await p.locator('.mlb-output select').selectOption('geojson');
async function iniciar(){await p.getByRole('button',{name:'Gerar camada',exact:true}).click();await p.locator('#pfsConfirmOk').click();await p.waitForFunction(()=>document.querySelector('[data-pfs="progress-meta"]')?.textContent.includes('Tarefa atual: 65%'));}
await iniciar();assert.equal(exportacoes,1);
assert.equal(await p.locator('[data-pfs="progress-percent"]').innerText(),'33%');
assert.match(await p.locator('#pfsProgressBox .pfs-body').textContent(),/Municípios carregados.*Preparando indicador 13/s);
await p.getByRole('button',{name:'CANCELAR',exact:true}).click();await p.locator('.notification-toast.info').waitFor();assert.equal(cancelamentos,1);
await p.evaluate(()=>Notify.clearAll());assert.equal(await p.locator('.mlb-attribute input').isChecked(),true);assert.equal(await p.locator('#territorial-result').isVisible(),false);
await p.locator('#pfsProgressClose').click();
estado='executando';await iniciar();estado='concluido';await p.locator('#pfsSuccessBox.pfs-active').waitFor();assert.equal(await p.locator('#territorial-result').isVisible(),true);assert.equal(await p.locator('#territorial-download').getAttribute('download'),'municipios_sp_geojson.zip');
assert.equal(await p.locator('.mlb-status:visible,#ea-feedback:visible').count(),0);await p.locator('#pfsSuccessOk').click();
estado='executando';await iniciar();estado='erro';await p.locator('#pfsErrorBox.pfs-active').waitFor();assert.match(await p.locator('#pfsErrorBox').textContent(),/Geração indisponível/);
await p.locator('#pfsErrorBox .pfs-close').click();
estado='executando';erroPacote=true;await iniciar();const pedidos=exportacoes;estado='concluido';
await p.locator('#pfsErrorBox.pfs-active').waitFor();
assert.match(await p.locator('[data-pfs="error-message"]').innerText(),/A camada foi gerada.*não gere outra camada/);
assert.equal(exportacoes,pedidos,'Falha de download não dispara uma nova geração');
assert.equal(await p.locator('.mlb-attribute input').isChecked(),true);
assert.deepEqual(errors,[]);console.log('PASS: quatro formatos, GeoJSON no pedido e download ZIP, progresso, cancelamento, seleção preservada, sucesso e erro.');
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exit(1)});
