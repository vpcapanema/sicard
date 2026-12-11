(function () {
  "use strict";

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  const TIPOS = ["plano", "programa", "projeto"];
  const ROTULOS = { plano: "Plano", programa: "Programa", projeto: "Projeto" };
  const GESTAO_HIERARQUIZACOES = { url: '/restrict/hierarquizacao/processos/', label: 'Abrir Rodadas de análise' };
  const STATUS_ELEGIVEIS = new Set(["analise_aprovada", "hierarq_em_andamento", "hierarq_aguardando_complementacao"]);
  const POR_PAGINA = 15;
  const SELECIONADOS = new Set();
  const membrosGrupo = new Map();
  const membrosSelecionados = new Set();
  let grupoConfirmado = false;
  let salvandoGrupo = false;
  let universoRevisao = 0;
  let agrupamentoEmEdicao = null;
  let abrindoGrupo = false;
  let paginaGrupos = 1, paginaComposicao = 1;
  const resumoTabela = (selecionados, naPagina, total) => `${selecionados} selecionados / ${naPagina} na página / ${total} no total`;
  const recorte = (lista, paginaAtual) => lista.slice((paginaAtual - 1) * POR_PAGINA, paginaAtual * POR_PAGINA);
  function paginar(prefixo, lista, atual, mudar, bloqueado = false) {
    const paginas = Math.max(1, Math.ceil(lista.length / POR_PAGINA));
    atual = Math.max(1, Math.min(atual, paginas));
    const alvo = $(`#${prefixo}-paginacao`);
    SLTTable.paginate(alvo.id, lista, atual, mudar);
    if (bloqueado) alvo.querySelectorAll('button').forEach(button => { button.disabled = true; });
    return atual;
  }

  function inversaoAtiva(botao) { return botao.getAttribute('aria-pressed') === 'true'; }
  function definirInversao(botao, ativo) {
    botao.setAttribute('aria-pressed', String(ativo));
    botao.title = ativo ? 'Seleção invertida — clique para desativar' : 'Inverter seleção';
  }

  function valorDemanda(item, campo) {
    if (item[campo] == null || item[campo] === '') return '';
    const span = document.createElement('span');
    span.innerHTML = formatarValor(item, campo);
    return span.textContent;
  }

  function filtrarDemandas(lista, prefixo) {
    const campo = $(`#${prefixo}-coluna`).value;
    const valor = $(`#${prefixo}-valor`).value;
    if (!campo || !valor) return lista;
    return lista.filter(item => {
      const atual = valorDemanda(item, campo);
      const igual = valor === '__vazias__' ? !atual : atual === valor;
      return inversaoAtiva($(`#${prefixo}-inverter`)) ? !igual : igual;
    });
  }

  function atualizarFiltroDemandas(prefixo, lista) {
    const coluna = $(`#${prefixo}-coluna`), valor = $(`#${prefixo}-valor`);
    const campoAnterior = coluna.value, valorAnterior = valor.value;
    coluna.innerHTML = '<option value="">— Coluna —</option>' + colunas().map(c => `<option value="${c.campo}">${escapar(c.rotulo || 'Demanda')}</option>`).join('');
    coluna.value = [...coluna.options].some(o => o.value === campoAnterior) ? campoAnterior : "";
    const campo = coluna.value;
    valor.disabled = !campo;
    valor.innerHTML = '<option value="">— Valor —</option>' + (campo ? '<option value="__vazias__">(vazias)</option>' + [...new Set(lista.map(item => valorDemanda(item, campo)).filter(Boolean))].sort((a,b) => a.localeCompare(b, 'pt-BR', {numeric:true})).map(v => `<option value="${escapar(v)}">${escapar(v)}</option>`).join('') : '');
    valor.value = [...valor.options].some(o => o.value === valorAnterior) ? valorAnterior : "";
  }

  function bindFiltroDemandas(prefixo, lista, selecionar, render) {
    const aplicar = () => { selecionar.clear(); if (prefixo === "composicao-filtro") paginaComposicao = 1; else pagina = 1; render(); };
    $(`#${prefixo}-coluna`).onchange = () => {
      $(`#${prefixo}-valor`).value = '';
      atualizarFiltroDemandas(prefixo, lista()); aplicar();
    };
    $(`#${prefixo}-valor`).onchange = aplicar;
    $(`#${prefixo}-inverter`).onclick = event => { definirInversao(event.currentTarget, !inversaoAtiva(event.currentTarget)); aplicar(); };
    $(`#${prefixo}-limpar`).onclick = () => {
      $(`#${prefixo}-coluna`).value = ''; definirInversao($(`#${prefixo}-inverter`), false);
      atualizarFiltroDemandas(prefixo, lista()); aplicar();
    };
  }

  function atualizarComposicao() {
    const fechado = grupoConfirmado || salvandoGrupo;
    $('#grupo-adicionar').disabled = fechado || !SELECIONADOS.size;
    $('#grupo-confirmar').disabled = fechado || !membrosGrupo.size;
    $('#grupo-editar').disabled = !grupoConfirmado || salvandoGrupo;
    $('#grupo-remover').disabled = fechado || !membrosSelecionados.size;
    $('#agrupamento-salvar').disabled = !grupoConfirmado || !membrosGrupo.size || salvandoGrupo;
    $('#agrupamento-tipo').disabled = fechado || membrosGrupo.size > 0;
    $('#agrupamento-new').disabled = salvandoGrupo || abrindoGrupo;
    $('#agrupamento-cancel').disabled = salvandoGrupo;
    $$('#agrupamento-rows input, #grupo-composicao-rows input, #grupo-selecionar-todos').forEach(el => { el.disabled = fechado; });
    const semDemandas = !$('#agrupamento-rows [data-demanda-id]');
    $$('#agrupamento-selecionar-todos, #universo-filtro-selecionar-tudo').forEach(el => { el.disabled = fechado || semDemandas; });
    const membrosFiltrados = filtrarDemandas([...membrosGrupo.values()], 'composicao-filtro');
    const selecionarMembros = $('#grupo-selecionar-todos');
    if (selecionarMembros) selecionarMembros.disabled = fechado || !membrosFiltrados.length;
    $('#agrupamento-selecao-resumo').textContent = resumoTabela(membrosSelecionados.size, recorte(membrosFiltrados, paginaComposicao).length, membrosGrupo.size);
    $('#grupo-confirmar').title = grupoConfirmado ? 'Registros confirmados' : 'Confirmar registros do grupo';
  }

  function renderComposicao() {
    atualizarFiltroDemandas('composicao-filtro', [...membrosGrupo.values()]);
    const lista = ordenarComposicao(filtrarDemandas([...membrosGrupo.values()], 'composicao-filtro'));
    paginaComposicao = paginar('composicao', lista, paginaComposicao, p => { paginaComposicao = p; renderComposicao(); });
    const visiveis = recorte(lista, paginaComposicao);
    const nome = $('#agrupamento-nome').value.trim();
    $('#grupo-composicao-titulo').textContent = `Tabela de demandas do grupo${nome ? ' — ' + nome : ''}`;
    const cols = colunas();
    $('#grupo-composicao-head').innerHTML = `<tr><th class="col-select"><input type="checkbox" id="grupo-selecionar-todos" aria-label="Selecionar todos os registros do grupo"></th>${cols.map(c => `<th>${escapar(c.rotulo || 'Demanda')}</th>`).join('')}</tr>`;
    $('#grupo-composicao-rows').innerHTML = visiveis.length ? visiveis.map(item => `<tr><td class="col-select"><input type="checkbox" data-membro-id="${escapar(item.id)}" aria-label="Selecionar registro do grupo ${escapar(item.codigo)}"${membrosSelecionados.has(String(item.id)) ? ' checked' : ''}></td>${cols.map(c => `<td>${formatarValor(item,c.campo)}</td>`).join('')}</tr>`).join('') : `<tr><td colspan="${cols.length + 1}">Nenhuma demanda adicionada ao grupo.</td></tr>`;
    const todos = $('#grupo-selecionar-todos');
    todos.checked = lista.length > 0 && lista.every(item => membrosSelecionados.has(String(item.id)));
    todos.indeterminate = lista.some(item => membrosSelecionados.has(String(item.id))) && !todos.checked;
    todos.onchange = () => {
      if (grupoConfirmado || salvandoGrupo) return;
      membrosSelecionados.clear();
      if (todos.checked) lista.forEach(item => membrosSelecionados.add(String(item.id)));
      renderComposicao();
    };
    $$('[data-membro-id]').forEach(el => { el.onchange = () => {
      if (grupoConfirmado || salvandoGrupo) return;
      el.checked ? membrosSelecionados.add(el.dataset.membroId) : membrosSelecionados.delete(el.dataset.membroId);
      renderComposicao();
    }; });
    atualizarComposicao();
  }

  async function visualizarGrupo(id) {
    try {
      const grupo = await HierApi.obterAgrupamento(id);
      window.SLTDemandasGrupo.showModal(
        'modal-objetos',
        `Demandas do grupo — ${grupo.nome || grupo.codigo}`,
        window.SLTDemandasGrupo.render(grupo.objetos),
      );
    } catch (error) { erro(error.message, '#agrupamentos-error'); }
  }

  async function editarGrupo(id) {
    if (salvandoGrupo || abrindoGrupo || !SLTAdminAuth.can('operate')) return;
    abrindoGrupo = true;
    atualizarComposicao();
    try {
      const grupo = await HierApi.obterAgrupamento(id);
      agrupamentoEmEdicao = id;
      $('#agrupamento-nome').value = grupo.nome;
      $('#agrupamento-descricao').value = grupo.descricao || '';
      $('#agrupamento-tipo').value = grupo.tipo_demanda;
      membrosGrupo.clear(); membrosSelecionados.clear(); SELECIONADOS.clear();
      for (const item of grupo.objetos || []) membrosGrupo.set(String(item.id), item);
      grupoConfirmado = false;
      $('#grupo-composicao').classList.remove('hidden');
      $('#agrupamento-editor-title').textContent = `Editar grupo — ${grupo.codigo}`;
      $('#agrupamento-editor').classList.remove('hidden');
      await carregarUniverso();
      renderComposicao();
      $('#grupo-composicao').scrollIntoView({behavior:'smooth', block:'start'});
    } catch (error) { erro(error.message, '#agrupamentos-error'); }
    finally { abrindoGrupo = false; atualizarComposicao(); }
  }
  let universo = [];
  let campos = [];
  let pagina = 1;
  let grupos = [];
  const gruposSelecionados = new Set();
  let grupoEditando = null;
  let ocupado = false;
  const colunasGrupo = {codigo: 'Código', nome: 'Nome', tipo_demanda: 'Tipo de demanda', quantidade_demandas: 'Demandas', criado_em: 'Criado em', criado_por_nome: 'Agrupado por'};

  function valorGrupo(grupo, campo) {
    if (campo === 'criado_em') return formatarData(grupo[campo]);
    if (campo === 'tipo_demanda') return ROTULOS[grupo[campo]] || grupo[campo];
    return String(grupo[campo] ?? '');
  }

  const ordenarGrupos = SLTTable.sorting($('#agrupamentos-tbody').closest('table'), () => [null,...Object.keys(colunasGrupo).map(key=>g=>valorGrupo(g,key))], () => { paginaGrupos=1; renderGrupos(); }, () => !ocupado && !grupoEditando);
  const ordenarUniverso = SLTTable.sorting($('#agrupamento-rows').closest('table'), () => [null,...colunas().map(col=>item=>SLTTable.plainText(formatarValor(item,col.campo)))], () => { pagina=1; renderDemandas(); });
  const ordenarComposicao = SLTTable.sorting($('#grupo-composicao-rows').closest('table'), () => [null,...colunas().map(col=>item=>SLTTable.plainText(formatarValor(item,col.campo)))], () => { paginaComposicao=1; renderComposicao(); });
  function gruposFiltrados() {
    const campo = $('#grupos-filtro-coluna').value;
    const valor = $('#grupos-filtro-valor').value;
    if (!campo || !valor) return ordenarGrupos(grupos);
    return ordenarGrupos(grupos.filter(g => {
      const igual = valor === '__vazias__' ? !valorGrupo(g, campo) : valorGrupo(g, campo) === valor;
      return inversaoAtiva($('#grupos-filtro-inverter')) ? !igual : igual;
    }));
  }

  function valoresFiltroGrupo() {
    const campo = $('#grupos-filtro-coluna').value;
    const select = $('#grupos-filtro-valor');
    select.disabled = !campo;
    select.innerHTML = '<option value="">— Valor —</option>' + (campo ? '<option value="__vazias__">(vazias)</option>' + [...new Set(grupos.map(g => valorGrupo(g, campo)).filter(Boolean))].sort((a,b) => a.localeCompare(b, 'pt-BR', {numeric:true})).map(v => `<option value="${escapar(v)}">${escapar(v)}</option>`).join('') : '');
  }

  function controlesGrupos() {
    const admin = SLTAdminAuth.can('mad.operar');
    const botao = (acao, icone, texto, desabilitado = false) => `<button type="button" class="admin-icon-btn ${acao}" data-grupo-acao="${acao}" title="${escapar(texto)}" aria-label="${escapar(texto)}"${desabilitado || ocupado ? ' disabled' : ''}><i class="fa-solid ${icone}" aria-hidden="true"></i></button>`;
    $('#grupos-controles').innerHTML = grupoEditando
      ? botao('save', 'fa-check', 'Salvar alterações') + botao('cancel', 'fa-xmark', 'Cancelar')
      : botao('edit-group', 'fa-pen-to-square', 'Editar grupo', gruposSelecionados.size !== 1 || !SLTAdminAuth.can('operate')) + botao('reload', 'fa-rotate-right', 'Recarregar') + botao('edit', 'fa-pen', 'Editar selecionado — operação do MAD', !admin || gruposSelecionados.size !== 1) + botao('delete', 'fa-trash', 'Excluir selecionados — operação do MAD', !admin || !gruposSelecionados.size);
    const todos = $('#grupos-selecionar-todos'), lista = gruposFiltrados();
    $('#grupos-selecao').textContent = resumoTabela(gruposSelecionados.size, recorte(lista, paginaGrupos).length, grupos.length);
    paginar('grupos', lista, paginaGrupos, p => { paginaGrupos = p; renderGrupos(); }, ocupado || Boolean(grupoEditando));
    todos.checked = lista.length > 0 && lista.every(g => gruposSelecionados.has(g.id));
    todos.indeterminate = !todos.checked && lista.some(g => gruposSelecionados.has(g.id));
    todos.disabled = ocupado || Boolean(grupoEditando) || !lista.length;
    $$('[data-grupo-id]').forEach(checkbox => { checkbox.disabled = ocupado || Boolean(grupoEditando); });
    for (const el of document.querySelectorAll('.agrupamentos-list-section .admin-filter-bar input, .agrupamentos-list-section .admin-filter-bar select, #grupos-filtro-inverter, #grupos-filtro-limpar')) el.disabled = ocupado || Boolean(grupoEditando) || (el.id === 'grupos-filtro-valor' && !$('#grupos-filtro-coluna').value);
  }

  function instrucoesExclusaoGrupo(grupo) {
    const nome = `“${grupo.nome}” (${grupo.codigo})`;
    const hierarquizacoes = grupo.hierarquizacoes_vinculadas;
    const rotulo = hierarquia => `“${hierarquia.nome}” (${hierarquia.codigo})`;
    const lista = registros => '\n• ' + registros.map(rotulo).join('\n• ');
    const homologadas = hierarquizacoes.filter(hierarquia => hierarquia.status === 'homologada');
    const passos = [];
    if (homologadas.length) {
      passos.push('Em Homologação e publicação dos resultados, um gestor diferente de quem homologou deve reverter a homologação dos registros abaixo.' + lista(homologadas));
    }
    const alvo = hierarquizacoes.length === 1
      ? `a rodada de análise ${rotulo(hierarquizacoes[0])}.`
      : 'as rodadas de análise abaixo.' + lista(hierarquizacoes);
    passos.push('Na Rodadas de análise, exclua ' + alvo);
    passos.push(`Volte à página Agrupamento de Demandas, recarregue a lista e exclua o agrupamento ${nome}.`);
    return `Para excluir o agrupamento ${nome}, siga esta ordem.\n` + passos.map((passo, i) => `${i + 1}. ${passo}`).join('\n');
  }

  async function acaoGrupo(acao) {
    if (ocupado) return;
    if (acao === 'edit-group' && gruposSelecionados.size === 1) { await editarGrupo([...gruposSelecionados][0]); return; }
    if (acao === 'reload') { gruposSelecionados.clear(); await carregarGrupos(); return; }
    if (acao === 'cancel') { grupoEditando = null; renderGrupos(); return; }
    if (!SLTAdminAuth.can('mad.operar')) { window.SICARDAccess?.denied('alterar agrupamentos'); return; }
    if (acao === 'edit' && gruposSelecionados.size === 1) {
      grupoEditando = [...gruposSelecionados][0];
      paginaGrupos = Math.floor(gruposFiltrados().findIndex(grupo => grupo.id === grupoEditando) / POR_PAGINA) + 1;
      renderGrupos();
      $('#grupo-nome-edicao').focus();
      return;
    }
    let body, method, selecionados = [];
    if (acao === 'save' && grupoEditando) {
      const nome = $('#grupo-nome-edicao').value.trim();
      if (!nome) { erro('Informe o nome do agrupamento.', '#agrupamentos-error'); return; }
      body = {chave: {id: grupoEditando}, valores: {nome}}; method = 'PATCH';
    } else if (acao === 'delete' && gruposSelecionados.size) {
      selecionados = grupos.filter(g => gruposSelecionados.has(g.id));
      const vinculados = selecionados.filter(grupo => grupo.hierarquizacoes_vinculadas?.length);
      if (vinculados.length) {
        window.StatusFeedback.erro({
          title: 'Agrupamento em uso', actionTitle: 'Excluir agrupamentos', codigo: 'agrupamento_em_uso',
          message: vinculados.map(instrucoesExclusaoGrupo).join('\n\n') + '\n\nNenhum agrupamento foi excluído.',
          solution: 'Exclua as rodadas de análise listadas somente se elas puderem ser descartadas. ' +
            'Para excluir apenas os agrupamentos livres, desmarque os agrupamentos em uso.',
          solutionLink: GESTAO_HIERARQUIZACOES,
        });
        return;
      }
      body = {chaves: selecionados.map(g => ({id:g.id}))}; method = 'DELETE';
    } else return;
    ocupado = true; controlesGrupos(); limparErro('#agrupamentos-error');
    try {
      if (method === 'DELETE' && !(await window.ProcessFeedback.confirmar({
        title: 'Excluir Agrupamentos',
        message: selecionados.length === 1 ? 'Excluir o agrupamento selecionado?' : `Excluir os ${selecionados.length} agrupamentos selecionados?`,
        warning: selecionados.map(g => `${g.codigo} — ${g.nome}`).join('\n') +
          '\n\nAs demandas não serão excluídas. Agrupamentos utilizados por rodadas de análise não podem ser excluídos. ' +
          'Se houver algum vínculo, nenhum agrupamento desta seleção será excluído.',
        confirmLabel: 'Excluir', danger: true,
      }))) return;
      const endpoint = '/api/admin/tabelas/demandas/grupos_demandas';
      const response = await (window.SICARDBrowserLogs?.fetch || fetch)(endpoint, {method, credentials:'same-origin', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
      const result = await response.json().catch(error => { if (response.ok) throw error; return {}; });
      if (!response.ok) {
        window.StatusFeedback.erro({
          title: result?.title || (method === 'DELETE' ? 'Exclusão de Agrupamentos' : 'Alteração de Agrupamento'),
          status: response.status, method, endpoint, detail: result?.detail || 'Não foi possível concluir a operação.',
          body: result, codigo: result?.codigo,
          solutionLink: result?.codigo === 'agrupamento_em_uso' ? GESTAO_HIERARQUIZACOES : null,
        });
        return;
      }
      if (method === 'DELETE' && (!Number.isInteger(result.removidos) || result.removidos < 0 || result.removidos > selecionados.length)) {
        throw new Error('O servidor não confirmou quantos agrupamentos foram excluídos. Recarregue a lista para conferir antes de tentar novamente.');
      }
      grupoEditando = null; gruposSelecionados.clear();
      const atualizada = await carregarGrupos();
      const mensagem = method === 'DELETE'
        ? `${result.removidos === 1 ? '1 agrupamento excluído' : `${result.removidos} agrupamentos excluídos`}. As demandas foram preservadas.`
        : 'O nome do agrupamento foi atualizado.';
      if (!atualizada) {
        window.StatusFeedback.parcial({title: 'Operação Realizada; Lista Não Atualizada',
          message: `${mensagem} Não foi possível atualizar a lista. Recarregue-a antes de continuar.`});
      } else if (method === 'DELETE' && result.removidos !== selecionados.length) {
        window.StatusFeedback.parcial({title: 'Confira o Resultado da Exclusão',
          message: `${mensagem} Alguns agrupamentos selecionados já não estavam disponíveis.`});
      } else {
        window.StatusFeedback.sucesso({title: method === 'DELETE' ? 'Agrupamentos Excluídos' : 'Agrupamento Atualizado', message: mensagem});
      }
    } catch (error) {
      const semConfirmacao = error instanceof TypeError || error instanceof SyntaxError;
      if (semConfirmacao) console.error('Não foi possível confirmar a operação sobre os agrupamentos.', error);
      window.StatusFeedback.erro({
        title: method === 'DELETE' ? 'Exclusão de Agrupamentos' : 'Alteração de Agrupamento',
        message: semConfirmacao
          ? 'Não foi possível confirmar o resultado da operação. Verifique a conexão e recarregue a lista antes de tentar novamente.'
          : error.message,
      });
    }
    finally { ocupado = false; controlesGrupos(); }
  }

  function escapar(valor) {
    return String(valor ?? "").replace(/[&<>"']/g, (c) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    })[c]);
  }

  function erro(mensagem, destino = "#agrupamento-form-error") {
    window.SICARDBrowserLogs?.log("validacao.agrupamento", { valido: false }, "error");
    const elemento = $(destino);
    if (!elemento) return;
    elemento.textContent = mensagem || "Não foi possível concluir a operação.";
    elemento.classList.remove("hidden");
    Notify.error("Agrupamento de demandas", elemento.textContent);
  }

  function limparErro(destino = "#agrupamento-form-error") {
    const elemento = $(destino);
    if (!elemento) return;
    elemento.textContent = "";
    elemento.classList.add("hidden");
  }

  function formatarData(valor) {
    if (!valor) return "—";
    const data = new Date(valor);
    return Number.isNaN(data.getTime()) ? String(valor) : data.toLocaleString("pt-BR");
  }

  function statusHtml(item, tipo) {
    const labels = window.SLTAdminLabels;
    return labels?.statusBadgeHtml?.(item.status, tipo) || escapar(item.status || "—");
  }

  function formatarValor(item, campo) {
    const labels = window.SLTAdminLabels || {};
    if (campo === "status") return statusHtml(item, $("#agrupamento-tipo").value);
    if (campo === "diretoria_id") return escapar(labels.diretoriaLabel?.(item.diretoria_id) || item.diretoria_id || "—");
    if (campo === "plano_id") return escapar(item.plano_id_alias || labels.planoLabel?.(item.plano_id) || item.plano_id || "—");
    if (campo === "programa_id") return escapar(item.programa_id_alias || item.programa_id || "—");
    if (campo === "instituicao_nome") return escapar(labels.instituicaoLabel?.(item) || item.instituicao_nome || "—");
    if (campo === "representante_nome") return escapar(labels.representanteLabel?.(item) || item.representante_nome || "—");
    if (campo === "valor_global") return escapar(labels.formatMoney?.(item.valor_global) || item.valor_global || "—");
    if (["criado_em", "atualizado_em", "aprovado_em"].includes(campo)) return escapar(formatarData(item[campo]));
    const valor = item[campo];
    if (valor === null || valor === undefined || valor === "") return "—";
    if (typeof valor === "boolean") return valor ? "Sim" : "Não";
    return escapar(valor);
  }

  function colunas() {
    const tipo = $("#agrupamento-tipo").value;
    const comuns = [{ campo: "origem_sei_processo", rotulo: "Processo SEI" }, { campo: "status", rotulo: "Situação" }, { campo: "codigo", rotulo: "Código" }, { campo: "nome", rotulo: ROTULOS[tipo] }];
    if (tipo === "plano") return [...comuns, { campo: "diretoria_id", rotulo: "Diretoria" }, { campo: "instituicao_nome", rotulo: "Instituição" }, { campo: "representante_nome", rotulo: "Representante" }, { campo: "objetivo_estrategico", rotulo: "Objetivo estratégico" }, { campo: "valor_global", rotulo: "Valor global" }, { campo: "criado_em", rotulo: "Cadastro" }];
    if (tipo === "programa") return [...comuns, { campo: "plano_id", rotulo: "Plano vinculado" }, { campo: "vinculo_institucional", rotulo: "Vínculo institucional" }, { campo: "diretoria_id", rotulo: "Diretoria" }, { campo: "instituicao_nome", rotulo: "Instituição" }, { campo: "objetivo", rotulo: "Objetivo" }, { campo: "valor_global", rotulo: "Valor global" }, { campo: "criado_em", rotulo: "Cadastro" }];
    return [...comuns, { campo: "diretoria_id", rotulo: "Diretoria" }, { campo: "plano_id", rotulo: "Plano estratégico" }, { campo: "programa_id", rotulo: "Programa vinculado" }, { campo: "instituicao_nome", rotulo: "Instituição" }, { campo: "representante_nome", rotulo: "Representante" }, { campo: "geometria_tipo", rotulo: "Geometria" }, { campo: "criado_em", rotulo: "Cadastro" }];
  }

  function elegivel(item) {
    return STATUS_ELEGIVEIS.has(item.status);
  }

  function filtrados() {
    return ordenarUniverso(filtrarDemandas(universo.filter(elegivel), 'universo-filtro'));
  }

  function selecionarDemandas(lista, marcar) {
    SELECIONADOS.clear();
    if (marcar) lista.forEach(item => SELECIONADOS.add(String(item.id)));
    renderDemandas();
  }

  function renderDemandas() {
    const tbody = $("#agrupamento-rows");
    const head = $("#agrupamento-head");
    const tipo = $("#agrupamento-tipo").value;
    if (!tipo) {
      head.innerHTML = "";
      tbody.innerHTML = '<tr><td>Selecione o tipo de demanda.</td></tr>';
      $("#agrupamento-contagem").textContent = resumoTabela(0, 0, 0);
      $("#agrupamento-pagina-info").textContent = "Página 1 de 1";
      $("#universo-paginacao").querySelectorAll("button").forEach(button => { button.disabled = true; });
      atualizarComposicao();
      return;
    }
    const lista = filtrados();
    const totalPaginas = Math.max(1, Math.ceil(lista.length / POR_PAGINA));
    pagina = Math.max(1, Math.min(pagina, totalPaginas));
    const inicio = (pagina - 1) * POR_PAGINA;
    const visiveis = lista.slice(inicio, inicio + POR_PAGINA);
    const cols = colunas();
    head.innerHTML = `<tr><th class="col-select" scope="col"><input type="checkbox" id="agrupamento-selecionar-todos" aria-label="Selecionar todas as demandas filtradas" title="Selecionar todas as demandas em todas as páginas"></th>${cols.map((c) => `<th scope="col">${escapar(c.rotulo)}</th>`).join("")}</tr>`;
    tbody.innerHTML = visiveis.length ? visiveis.map((item) => `<tr data-id="${escapar(item.id)}"><td class="col-select"><input type="checkbox" data-demanda-id="${escapar(item.id)}" aria-label="Selecionar ${escapar(item.codigo)}"${SELECIONADOS.has(String(item.id)) ? " checked" : ""}></td>${cols.map((col) => `<td>${formatarValor(item, col.campo)}</td>`).join("")}</tr>`).join("") : `<tr><td colspan="${cols.length + 1}" class="process-empty-row">Nenhuma demanda elegível encontrada.</td></tr>`;
    $("#agrupamento-contagem").textContent = resumoTabela(SELECIONADOS.size, visiveis.length, universo.filter(elegivel).length);
    $("#agrupamento-pagina-info").textContent = `Página ${pagina} de ${totalPaginas}`;
    $("#agrupamento-primeira").disabled = $("#agrupamento-anterior").disabled = pagina <= 1;
    $("#agrupamento-ultima").disabled = $("#agrupamento-proxima").disabled = pagina >= totalPaginas;
    const selectAll = $("#agrupamento-selecionar-todos");
    selectAll.checked = lista.length > 0 && lista.every(item => SELECIONADOS.has(String(item.id)));
    selectAll.indeterminate = !selectAll.checked && SELECIONADOS.size > 0;
    selectAll.onchange = () => selecionarDemandas(lista, selectAll.checked);
    tbody.querySelectorAll("[data-demanda-id]").forEach((checkbox) => {
      checkbox.onchange = () => {
        checkbox.checked ? SELECIONADOS.add(checkbox.dataset.demandaId) : SELECIONADOS.delete(checkbox.dataset.demandaId);
        renderDemandas();
      };
    });
    atualizarComposicao();
  }

  async function carregarUniverso() {
    const tipo = $("#agrupamento-tipo").value;
    const revisao = ++universoRevisao;
    universo = [];
    campos = [];
    SELECIONADOS.clear();
    pagina = 1;
    limparErro();
    atualizarFiltroDemandas('universo-filtro', []);
    renderDemandas();
    renderComposicao();
    if (!tipo) return;
    $("#agrupamento-rows").innerHTML = '<tr><td>Carregando demandas…</td></tr>';
    try {
      const [itens, camposTipo] = await Promise.all([HierApi.listarUniverso(tipo, "todas"), HierApi.listarCamposUniverso(tipo)]);
      if (revisao !== universoRevisao) return;
      universo = itens;
      campos = camposTipo;
      atualizarFiltroDemandas('universo-filtro', universo.filter(elegivel));
      renderDemandas();
    } catch (error) {
      erro(error.message);
      $("#agrupamento-rows").innerHTML = '<tr><td>Não foi possível carregar o universo.</td></tr>';
    }
  }

  function renderGrupos() {
    const tbody = $("#agrupamentos-tbody");
    paginaGrupos = Math.max(1, Math.min(paginaGrupos, Math.ceil(gruposFiltrados().length / POR_PAGINA) || 1));
    const lista = recorte(gruposFiltrados(), paginaGrupos);
    tbody.innerHTML = lista.length ? lista.map((grupo) => `<tr data-ver-agrupamento="${escapar(grupo.id)}" tabindex="0" aria-label="Visualizar demandas do agrupamento ${escapar(grupo.codigo)}" title="Selecionar para visualizar as demandas"><td class="col-select"><input type="checkbox" data-grupo-id="${escapar(grupo.id)}" aria-label="Selecionar ${escapar(grupo.codigo)}"${gruposSelecionados.has(grupo.id) ? " checked" : ""}${grupoEditando || ocupado ? " disabled" : ""}></td><td><code>${escapar(grupo.codigo)}</code></td><td>${grupoEditando === grupo.id ? `<input id="grupo-nome-edicao" aria-label="Nome do agrupamento" maxlength="200" value="${escapar(grupo.nome)}">` : escapar(grupo.nome)}</td><td>${escapar(ROTULOS[grupo.tipo_demanda] || grupo.tipo_demanda)}</td><td>${Number(grupo.quantidade_demandas || 0)}</td><td>${escapar(formatarData(grupo.criado_em))}</td><td>${escapar(grupo.criado_por_nome || "\u2014")}</td></tr>`).join("") : '<tr><td colspan="7" class="agrupamentos-empty">Nenhum agrupamento cadastrado.</td></tr>';
    tbody.querySelectorAll('[data-grupo-id]').forEach(checkbox => {
      checkbox.onchange = () => {
        checkbox.checked ? gruposSelecionados.add(checkbox.dataset.grupoId) : gruposSelecionados.delete(checkbox.dataset.grupoId);
        controlesGrupos();
      };
    });
    controlesGrupos();
    tbody.querySelectorAll("[data-ver-agrupamento]").forEach((row) => {
      const visualizar = () => visualizarGrupo(row.dataset.verAgrupamento);
      row.onclick = event => { if (!grupoEditando && !event.target.closest("input, button, a, .col-select")) visualizar(); };
      row.onkeydown = (event) => {
        if (event.target !== row || grupoEditando) return;
        if (event.key !== "Enter" && event.key !== " ") return;
        event.preventDefault();
        visualizar();
      };
    });
  }

  async function carregarGrupos() {
    $("#agrupamentos-tbody").innerHTML = '<tr><td colspan="7">Carregando agrupamentos…</td></tr>';
    try {
      grupos = await HierApi.listarAgrupamentos();
      const valor = $('#grupos-filtro-valor').value;
      valoresFiltroGrupo(); $('#grupos-filtro-valor').value = valor;
      renderGrupos();
      return true;
    }
    catch (error) { erro(error.message, "#agrupamentos-error"); $("#agrupamentos-tbody").innerHTML = '<tr><td colspan="7">Não foi possível carregar os agrupamentos.</td></tr>'; return false; }
  }

  function iniciar() {
    bindFiltroDemandas('universo-filtro', () => universo.filter(elegivel), SELECIONADOS, renderDemandas);
    $('#universo-filtro-selecionar-tudo').onclick = () => selecionarDemandas(filtrados(), true);
    bindFiltroDemandas('composicao-filtro', () => [...membrosGrupo.values()], membrosSelecionados, renderComposicao);
    $('#agrupamento-nome').oninput = renderComposicao;
    $('#grupo-adicionar').onclick = () => {
      if (grupoConfirmado || salvandoGrupo) return;
      universo.filter(item => elegivel(item) && SELECIONADOS.has(String(item.id))).forEach(item => membrosGrupo.set(String(item.id), item));
      $('#grupo-composicao').classList.remove('hidden');
      SELECIONADOS.clear(); renderDemandas(); renderComposicao();
    };
    $('#grupo-confirmar').onclick = () => {
      if (!membrosGrupo.size || salvandoGrupo) return;
      grupoConfirmado = true; membrosSelecionados.clear(); SELECIONADOS.clear();
      renderDemandas(); renderComposicao();
    };
    $('#grupo-editar').onclick = () => {
      if (salvandoGrupo) return;
      grupoConfirmado = false; renderDemandas(); renderComposicao();
    };
    $('#grupo-remover').onclick = () => {
      if (grupoConfirmado || salvandoGrupo) return;
      membrosSelecionados.forEach(id => membrosGrupo.delete(id));
      membrosSelecionados.clear(); renderComposicao();
    };
    $('#grupos-filtro-coluna').insertAdjacentHTML('beforeend', Object.entries(colunasGrupo).map(([key,label]) => `<option value="${key}">${escapar(label)}</option>`).join(''));
    const filtrar = () => { paginaGrupos = 1; gruposSelecionados.clear(); renderGrupos(); };
    $('#grupos-filtro-coluna').onchange = () => { valoresFiltroGrupo(); filtrar(); };
    $('#grupos-filtro-valor').onchange = filtrar;
    $('#grupos-filtro-inverter').onclick = event => { definirInversao(event.currentTarget, !inversaoAtiva(event.currentTarget)); filtrar(); };
    $('#grupos-filtro-limpar').onclick = () => {
      $('#grupos-filtro-coluna').value = ''; definirInversao($('#grupos-filtro-inverter'), false);
      valoresFiltroGrupo(); filtrar();
    };
    $('#grupos-selecionar-todos').onchange = event => {
      gruposSelecionados.clear();
      if (event.target.checked) gruposFiltrados().forEach(g => gruposSelecionados.add(g.id));
      renderGrupos();
    };
    $('#grupos-controles').onclick = event => {
      const button = event.target.closest('[data-grupo-acao]');
      if (button && !button.disabled) acaoGrupo(button.dataset.grupoAcao);
    };
    const abrir = $("#agrupamento-editor");
    $("#agrupamento-new").onclick = () => {
      agrupamentoEmEdicao = null;
      $('#grupo-composicao').classList.add('hidden');
      $("#agrupamento-editor-title").textContent = "Novo agrupamento";
      $("#agrupamento-form").reset();
      for (const prefixo of ["universo-filtro", "composicao-filtro"]) definirInversao($(`#${prefixo}-inverter`), false);
      membrosGrupo.clear(); membrosSelecionados.clear(); grupoConfirmado = false;
      renderComposicao();
      SELECIONADOS.clear();
      pagina = 1;
      abrir.classList.remove("hidden");
      carregarUniverso();
      abrir.scrollIntoView({ behavior: "smooth", block: "start" });
      $("#agrupamento-nome").focus();
    };
    $("#agrupamento-cancel").onclick = () => { abrir.classList.add("hidden"); limparErro(); };
    $("#agrupamento-tipo").onchange = carregarUniverso;
    $("#agrupamento-primeira").onclick = () => { pagina = 1; renderDemandas(); };
    $("#agrupamento-ultima").onclick = () => { pagina = Math.max(1, Math.ceil(filtrados().length / POR_PAGINA)); renderDemandas(); };
    $("#agrupamento-anterior").onclick = () => { pagina -= 1; renderDemandas(); };
    $("#agrupamento-proxima").onclick = () => { pagina += 1; renderDemandas(); };
    window.SLTDemandasGrupo.bindModalClosures();
    $("#agrupamento-form").onsubmit = async (event) => {
      event.preventDefault();
      limparErro();
      if (salvandoGrupo) return;
      if (!grupoConfirmado || !membrosGrupo.size) return erro("Adicione as demandas à tabela do grupo e confirme os registros antes de salvar.");
      salvandoGrupo = true; atualizarComposicao();
      const tarefa = "Gravar agrupamento";
      const proc = ProcessFeedback.iniciarCadastro({title: agrupamentoEmEdicao ? "Atualizar agrupamento" : "Criar agrupamento", tasks: [tarefa]});
      proc.tarefaAtual(tarefa);
      let gravado = false;
      try {
        const payload = { nome: $("#agrupamento-nome").value.trim(), descricao: $("#agrupamento-descricao").value.trim() || null, tipo_demanda: $("#agrupamento-tipo").value, demanda_ids: [...membrosGrupo.keys()] };
        if (agrupamentoEmEdicao) await HierApi.atualizarAgrupamento(agrupamentoEmEdicao, payload);
        else await HierApi.criarAgrupamento(payload);
        gravado = true;
        proc.concluirTarefa(tarefa);
        abrir.classList.add("hidden");
        const atualizada = await carregarGrupos();
        proc.sucesso({title: "Agrupamento salvo", message: atualizada ? "O agrupamento foi registrado e a lista foi atualizada."
          : "O agrupamento foi registrado, mas a lista não foi atualizada. Recarregue-a antes de continuar.",
          _status: atualizada ? undefined : "partial"});
      } catch (error) {
        if (gravado) proc.sucesso({_status: "partial", message: `Agrupamento registrado, mas a tela não foi atualizada: ${error.message}`});
        else proc.erro({message: error.message});
      }
      finally { salvandoGrupo = false; atualizarComposicao(); }
    };
    carregarGrupos();
    renderDemandas();
    renderComposicao();
  }

  (async () => {
    if (!(await SLTAdminAuth.requireAuth())) return;
    await SLTAdminLabels.init("/restrict/");
    iniciar();
  })().catch((error) => erro(error.message, "#agrupamentos-error"));
})();
