(function () {
  "use strict";

  var PAGE_SIZE = 15;
  var julgamentos = [];
  var hierarquizacoes = [];
  var respostasCentral = [];
  var draftEmails = [];
  var draftSelected = new Set();
  var draftEditing = true, draftSnapshot = [];
  var draftPage = 1, draftVisibleCount = 0, sortDrafts = function (rows) { return rows; };
  var importedCollaborators = [], importGroups = [], importPage = 1, sortImport;
  var importSource, importTrigger, importReadOnly = false;
  var pairwiseMatrices = {};
  var pairwiseConfigured = {};
  var pairwiseMode = null;
  var pairwiseZoom = 1;
  var criteriaMatrix = null;
  var matrixPicker = null;
  var surfaceContext = null;
  var surfaceLoading = new URLSearchParams(location.search).has("superficie_id");
  var activeSurfaceId = null;
  var criteriaMatrixFileBase64 = null;
  var criteriaMatrixFileName = null;
  var currentPage = 1;
  var selectedIds = new Set();
  var selectedId = null;
  var editingId = null;
  var environmentMode = "create";
  var environmentId = null, environmentSaving = false, analysisSaving = false, analysisLoading = false;
  var analysisResponseIds = new Set();
  var analysisWorkspace = null;
  var analysisSource = null, analysisScope = -1;
  var analysisMode = "view";
  var analysisRequest = 0;
  var selectedJudgeId = null; // null = todos os julgadores juntos
  var observadoresAlturaPares = {};
  var analysisDims = null; // dados das dimensoes (etapa 1 do modo duas_etapas), ou null
  var mostrarPesoDimensao = true;
  var selectedMeasure = "aritmetica"; // medida de tendencia central da agregacao
  var calculationDeadlineTimer = null;
  var modo = document.querySelector(".ami-main").dataset.modo;
  var ambientesSourceUrl = "/api/ahp/comparacao-colaborativa/ambientes";
  var hierarquizacoesSourceUrl = "/api/ahp/hierarquizacoes/portfolio";
  var $ = function (id) { return document.getElementById(id); };
  var environmentFilterColumns = [
    ["matriz_id", "ID Matriz"], ["matriz_nome", "Matriz"], ["status", "Situação"], ["nome", "Nome do julgamento"],
    ["id", "ID Julgamento"], ["hierarquizacao_id", "ID Rodada de análise"],
    ["hierarquizacao_codigo", "Código da rodada de análise"], ["hierarquizacao_nome", "Rodada de análise"], ["lista_colaboradores", "Lista de colaboradores"],
    ["valido_ate", "Prazo para respostas"], ["criadoEm", "Criado em"], ["atualizadoEm", "Atualizado em"]
  ];

  function appUrl(area, path) { return (area === "public" ? "/public" : "/restrict") + path; }
  function escapeHtml(value) { var node = document.createElement("span"); node.textContent = value == null ? "" : String(value); return node.innerHTML.replace(/"/g, "&quot;"); }
  function api(url, options) {
    return (window.SICARDBrowserLogs?.fetch || fetch)(url, Object.assign({ credentials: "same-origin", headers: { "Content-Type": "application/json" } }, options || {})).then(async function (response) {
      var body = response.status === 204 ? null : await response.json();
      if (!response.ok) {
        var erro = new Error(window.SicardApiErro ? window.SicardApiErro.formatar(body, { status: response.status, method: (options && options.method) || "GET", url: url })
        : (Array.isArray(body?.detail)
          ? body.detail.map(function (item) { return item.msg; }).join("; ")
          : body?.detail?.message || body?.detail || "Não foi possível concluir a operação (HTTP " + response.status + ")."));
        erro.status = response.status; erro.body = body; erro.method = (options && options.method) || "GET"; erro.url = url;
        throw erro;
      }
      return body;
    });
  }
  // Processo com etapas nomeadas: erro antes da gravacao encerra em erro; depois dela, ou com ressalvas, em parcial.
  async function processoEmEtapas(titulo, tarefas, corpo) {
    const proc = ProcessFeedback.iniciarCadastro({title: titulo, tasks: tarefas});
    const estado = {registrado: false, ressalvas: [], atual: null};
    const etapa = {
      iniciar(indice, descricao) { estado.atual = tarefas[indice]; proc.tarefaAtual(tarefas[indice], descricao); },
      concluir(indice, mensagem) { proc.concluirTarefa(tarefas[indice], mensagem); },
      registrado() { estado.registrado = true; },
      ressalva(mensagem) { estado.ressalvas.push(mensagem); }
    };
    try {
      const mensagem = await corpo(etapa);
      if (estado.ressalvas.length) proc.sucesso({...(typeof mensagem === "object" ? mensagem : {}), _status: "partial", title: titulo + " com ressalvas", message: estado.ressalvas.join(" ")});
      else proc.sucesso(typeof mensagem === "object" ? {title: titulo, ...mensagem} : {title: titulo, message: mensagem || "Operação concluída."});
    } catch (error) {
      if (estado.registrado) proc.sucesso({_status: "partial", title: "Operação registrada; etapa não concluída",
        message: `O servidor confirmou a operação, mas a etapa “${estado.atual}” falhou: ${error.message}. Recarregue antes de tentar novamente.`});
      else proc.erro({message: error.message, status: error.status, method: error.method, url: error.url, body: error.body});
    }
  }
  async function obterRelatorioPesosGlobais(analiseId, extensao) {
    extensao = extensao || "pdf";
    const url = "/api/ahp/comparacao-colaborativa/analises/" + encodeURIComponent(analiseId) + "/relatorio." + extensao;
    let resposta;
    try { resposta = await (window.SICARDBrowserLogs?.fetch || fetch)(url, {credentials: "same-origin"}); }
    catch (causa) { const erro = window.SicardApiErro.deRede(causa, {method: "GET", url}); erro.method = "GET"; erro.url = url; throw erro; }
    if (!resposta.ok) {
      const erro = await window.SicardApiErro.deResposta(resposta, {method: "GET", url});
      erro.method = "GET"; erro.url = url;
      throw erro;
    }
    return {blob: await resposta.blob(), nome: SicardNomeArquivo.daResposta(resposta, SicardNomeArquivo.gerar(analysisSource?.ambiente?.nome, extensao === "csv" ? "dados analise ahp" : "relatorio pesos globais", extensao))};
  }
  var relatorioEmCurso = false;
  function syncRelatorioButtons() {
    document.querySelectorAll("[data-relatorio-pesos], [data-csv-pesos]").forEach(function (botao) { botao.disabled = relatorioEmCurso || analysisSaving; });
  }
  async function baixarCsvAnalise(analiseId) {
    if (relatorioEmCurso || analysisSaving) return;
    relatorioEmCurso = true;
    syncRelatorioButtons();
    try {
      await processoEmEtapas("Baixar CSV da análise", ["Gerar o CSV no servidor"], async function (etapa) {
        etapa.iniciar(0, "Aguardando o CSV do servidor");
        const arquivo = await obterRelatorioPesosGlobais(analiseId, "csv");
        etapa.concluir(0);
        return {message: "Arquivo gerado: " + arquivo.nome, arquivoParaDownload: arquivo};
      });
    } finally { relatorioEmCurso = false; syncRelatorioButtons(); }
  }
  async function baixarRelatorioPesosGlobais(analiseId) {
    if (relatorioEmCurso || analysisSaving) return;
    relatorioEmCurso = true;
    syncRelatorioButtons();
    try {
      await processoEmEtapas("Baixar relatório dos pesos globais", ["Gerar o relatório no servidor"], async function (etapa) {
        etapa.iniciar(0, "Aguardando o PDF do servidor");
        const arquivo = await obterRelatorioPesosGlobais(analiseId);
        etapa.concluir(0);
        return {message: "Arquivo gerado: " + arquivo.nome, arquivoParaDownload: arquivo};
      });
    } finally { relatorioEmCurso = false; syncRelatorioButtons(); }
  }
  // Calculo dos pesos globais: validar -> calcular e gravar -> atualizar a tela (-> PDF, no calculo parcial).
  async function calcularPesosGlobais(config) {
    const url = "/api/ahp/comparacao-colaborativa/ambientes/" + encodeURIComponent(config.ambienteId);
    const tarefas = ["Validar os dados informados", "Calcular e gravar os pesos globais", "Atualizar a tela"];
    if (config.parcial) tarefas.push("Gerar o relatório no servidor");
    let salvo = null;
    analysisSaving = true;
    syncAnalysisMode();
    try {
      await processoEmEtapas(config.titulo, tarefas, async function (etapa) {
        etapa.iniciar(0);
        config.validar();
        etapa.concluir(0);
        etapa.iniciar(1, "Aguardando confirmação do servidor");
        const item = await api(url + config.rota, {method: "POST", body: JSON.stringify(config.payload())});
        salvo = item;
        etapa.registrado();
        etapa.concluir(1);
        etapa.iniciar(2);
        try {
          analiseGlobalExibida = item.id;
          renderAnalysisWorkspace(await api(url + "/espaco-analitico"), analysisScope);
          etapa.concluir(2);
        } catch (erro) { etapa.ressalva("Os pesos foram gravados, mas a tela não foi atualizada: " + erro.message + ". Recarregue a página."); }
        let arquivoParaDownload;
        if (config.parcial) {
          try {
            etapa.iniciar(3, "Aguardando o PDF do servidor");
            arquivoParaDownload = await obterRelatorioPesosGlobais(item.id);
            etapa.concluir(3);
          } catch (erro) { etapa.ressalva("Os pesos foram gravados, mas o relatório PDF não foi gerado: " + erro.message + ". Use “Baixar relatório (PDF)” nos pesos gravados."); }
        }
        return {message: config.parcial ? "Pesos globais parciais gravados e relatório PDF gerado." : "Pesos globais calculados e gravados.",
          arquivoParaDownload};
      });
    } finally { analysisSaving = false; syncAnalysisMode(); }
    return salvo;
  }
  async function executarOperacao(titulo, request, atualizar) {
    const tarefa = "Aguardando confirmação do servidor";
    const proc = ProcessFeedback.iniciarCadastro({title: titulo, tasks: [tarefa]});
    proc.tarefaAtual(tarefa);
    let confirmada = false;
    try {
      const resultado = await request();
      confirmada = true;
      proc.concluirTarefa(tarefa);
      await atualizar(resultado);
      proc.sucesso({title: titulo, message: "Operação confirmada pelo servidor."});
    } catch (error) {
      if (confirmada) proc.sucesso({_status: "partial", title: "Operação registrada; tela não atualizada",
        message: `O servidor confirmou a operação, mas a tela não foi atualizada: ${error.message}. Recarregue antes de tentar novamente.`});
      else proc.erro({message: error.message, status: error.status, method: error.method, url: error.url, body: error.body});
    }
  }
  function matrixRows(matrix) { return SLTMatrizesCriterios.rows(matrix); }
  function criterionDimension(row) {
    var key = Object.keys(row || {}).find(function (key) {
      return ["dimensao", "dimensao de criterio", "dimensao de criterios"].includes(key.normalize("NFD").replace(/[\u0300-\u036f]/g, "").trim().toLowerCase());
    });
    return key ? String(row[key] || "").trim() : "";
  }
  function dimensionGroups(matrix = criteriaMatrix) {
    var groups = new Map();
    matrixRows(matrix).forEach(function (row) {
      var dimension = criterionDimension(row);
      if (dimension) groups.set(dimension, (groups.get(dimension) || 0) + 1);
    });
    return groups;
  }
  function renderDimensionOptions() {
    var host = $("ami-dimension-options"), groups = dimensionGroups();
    var selected = Array.from(host.querySelectorAll("input:checked")).map(function (input) { return input.value; });
    host.replaceChildren();
    $("ami-collaborator-dimensions").classList.toggle("is-hidden", Boolean(activeSurfaceId) || julgaTodasDimensoes());
    if (!groups.size) { host.textContent = "Selecione uma matriz com ao menos dois critérios e suas dimensões informadas."; return; }
    groups.forEach(function (count, dimension) {
      var label = document.createElement("label"), input = document.createElement("input");
      input.type = "checkbox"; input.value = dimension; input.checked = selected.includes(dimension);
      input.disabled = environmentMode === "view";
      label.append(input, document.createTextNode(dimension + " · " + count + (count === 1 ? " critério" : " critérios")));
      host.append(label);
    });
  }
  function julgaTodasDimensoes() {
    return ["dimensoes", "duas_etapas"].includes($("ami-modo-comparacao").value);
  }
  function invitePayload(invite) {
    return { nome: invite.nome, email: invite.email,
      ...(invite.instituicao !== undefined ? { instituicao: String(invite.instituicao ?? "").trim() || null } : {}),
      ...(invite.dimensoes !== undefined ? { dimensoes: invite.dimensoes } : {}) };
  }
  function collaboratorList(judgment) {
    return (judgment.lista_colaboradores ?? judgment.convites ?? []).map(function (invite) {
      return typeof invite === "string" ? { email: invite, nome: null } : invitePayload(invite);
    }).filter(function (invite) { return invite.email; });
  }
  function normalizeCollaboratorName(value) {
    return String(value ?? "").normalize("NFC").trim().split(/\s+/).map(function (word, index) {
      var lower = word.toLocaleLowerCase("pt-BR");
      if (index && /^(da|das|de|do|dos|e)$/.test(lower)) return lower;
      if (/^\p{Lu}\p{Ll}/u.test(word)) return word;
      return lower.replace(/(^|[-'’])\p{L}/gu, function (part) { return part.toLocaleUpperCase("pt-BR"); });
    }).join(" ");
  }
  function applySurfaceContext() {
    if (!surfaceContext) return;
    activeSurfaceId = surfaceContext.id;
    syncMatrixContext();
    $("ami-hierarchy").value = surfaceContext.hierarquizacao_id;
    $("ami-hierarchy").disabled = true;
    if ($("ami-criteria-matrix")) $("ami-criteria-matrix").disabled = true;
    criteriaMatrix = { linhas: surfaceContext.criterios };
    criteriaMatrixFileBase64 = null;
    criteriaMatrixFileName = null;
    $("ami-hierarchy-summary").textContent = "Fase 2 · " + surfaceContext.nome;
    var returnLink = document.getElementById("ami-surface-return");
    if (!returnLink) {
      returnLink = document.createElement("a");
      returnLink.id = "ami-surface-return";
      returnLink.className = "btn btn-secondary";
      var label = document.createElement("span");
      label.textContent = "Retomar superfície de critérios";
      returnLink.append(label);
      $("ami-hierarchy-summary").after(returnLink);
    }
    returnLink.href = "/restrict/geoespacial/gerador-superficies-favorabilidade/?superficie_id=" + encodeURIComponent(surfaceContext.id);
    matrixSummary("Matriz fixa da superfície: " + surfaceContext.criterios.length + " critérios. O servidor utilizará o snapshot salvo.");
  }
  function loadRequestedSurface() {
    var params = new URLSearchParams(location.search), surfaceId = params.get("superficie_id");
    if (!surfaceId) {
      if (params.get("novo") === "1") {
        showCreateSection();
        if (params.get("modo_comparacao") === "dimensoes") {
          $("ami-modo-comparacao").value = "dimensoes";
          renderDimensionOptions();
          if (params.get("matriz_id")) return matrixPicker.choose(params.get("matriz_id"));
        }
      }
      return Promise.resolve();
    }
    return Promise.reject(new Error("Selecione uma matriz de critérios e premissas para o julgamento. Superfícies são configuradas separadamente."));
  }
  function matrixSummary(message, isError) {
    var node = $("ami-criteria-matrix-summary"); node.textContent = message || ""; node.classList.toggle("hidden", !message); node.classList.toggle("ahp-info-note--error", Boolean(isError));
    if (message && isError) Notify.warning("Matriz de critérios", message);
  }
  function syncMatrixContext() {
    $("ami-matrix-section").hidden = Boolean(activeSurfaceId);
    $("ami-surface-hierarchy-section").hidden = !activeSurfaceId;
    if (matrixPicker) matrixPicker.setDisabled(environmentMode !== "create" || Boolean(activeSurfaceId));
    renderDimensionOptions();
  }
  function selectedMatrixId(feedbackNode) {
    if (matrixPicker.pending()) { avisarFormulario("Aguarde o carregamento ou conclua o cadastro do arquivo da matriz.", feedbackNode); return null; }
    var record = matrixPicker.selected();
    if (!record || matrixRows(record.conteudo).length < 2) { avisarFormulario("Selecione uma matriz cadastrada com ao menos dois critérios.", feedbackNode); return null; }
    return record.id;
  }
  function avisarFormulario(message, node, field) {
    node.textContent = message;
    Notify.warning("Gestão de julgamentos AHP", message);
    if (field) field.focus();
  }
  function statusLabel(status) { return { ativa: "Aberto", consolidada: "Consolidado", encerrada: "Encerrado" }[status] || status; }
  function participacaoPublica(j) { return j.modo_participacao === "publico"; }
  function publicEnrollmentUrl(j) { return participacaoPublica(j) ? persistentPublicUrl(j) : ""; }
  function totalParticipantes(j) { return participacaoPublica(j) ? (j.total_inscritos || 0) : (j.convites || []).length; }
  function responsesUrl(j) { return appUrl("restrict", "/analise-multicriterio/central-respostas") + "?julgamento=" + encodeURIComponent(j.id); }
  function actionLinks(j) {
    return {
      workspace: appUrl("restrict", "/analise-multicriterio/julgamentos/" + encodeURIComponent(j.id) + "/"),
      public: persistentPublicUrl(j) || appUrl("public", "/analise-multicriterio/formulario-comparacao-pareada/" + encodeURIComponent(j.token) + "/"),
    };
  }
  function filterValue(j, column) {
    if (column === "url_publica") return publicEnrollmentUrl(j);
    if (column === "lista_colaboradores") return String(participacaoPublica(j) ? totalParticipantes(j) : collaboratorList(j).length);
    if (modo === "julgamentos") {
      var invited = totalParticipantes(j);
      var metrics = { enviadas: invited, recebidas: (j.total_respostas || 0) + (j.respostas_em_preenchimento || 0), preenchimento: j.respostas_em_preenchimento || 0, finalizadas: j.total_respostas || 0, consistentes: j.respostas_consistentes || 0 };
      if (column === "enviadas" && participacaoPublica(j)) return String(invited);
      if (Object.prototype.hasOwnProperty.call(metrics, column)) return metrics[column] + "/" + invited + " (" + (invited ? Math.round(metrics[column] / invited * 100) : 0) + "%)";
      if (column === "valido_ate" || column === "atualizadoEm") return deadlineLabel(j[column]);
    }
    var h = hierarquizacoes.find(function (item) { return item.id === (j.config_id || j.hierarquizacao_id); });
    return String(Object.assign({}, j, { status: statusLabel(j.status), hierarquizacao_nome: j.hierarquizacao_nome || h && h.nome })[column] ?? '');
  }
  var ordenarJulgamentos = SLTTable.sorting($('ami-judgments').closest('table'), function () {
    if (modo === 'julgamentos') return [null, j=>j.nome, j=>statusLabel(j.status), totalParticipantes,
      j=>(j.total_respostas||0)+(j.respostas_em_preenchimento||0), j=>j.respostas_em_preenchimento||0,
      j=>j.total_respostas||0, j=>j.respostas_consistentes||0, j=>j.valido_ate, j=>j.atualizadoEm];
    var resultado = j => j.analise_exibida || j.consolidacao;
    var contexto = j => j.matriz_nome || j.hierarquizacao_nome || j.hierarquizacao_codigo;
    var criterios = j => j.n_criterios;
    var gestao = modo === 'espaco';
    return [null, j=>j.nome, j=>statusLabel(j.status), ...(gestao ? [contexto, criterios, publicEnrollmentUrl] : [j=>j.id, j=>j.matriz_id||j.hierarquizacao_id, contexto]),
      j=>(j.total_respostas||0)/Math.max(1,totalParticipantes(j)), ...(gestao ? [totalParticipantes] : []), j=>j.valido_ate, j=>j.criadoEm, j=>j.atualizadoEm,
      ...(gestao ? [] : [criterios]),
      j=>participacaoPublica(j) ? 'Link público' : 'Individual por e-mail', ...['lambda_max','indice_consistencia','indice_aleatorio','razao_consistencia'].map(key=>j=>resultado(j)?.[key]),
      j=>JSON.stringify(resultado(j)?.matriz_consolidada), j=>JSON.stringify(resultado(j)?.pesos_consolidados)];
  }, function () { currentPage=1; render(); }, function () { return !editingId; });
  function filteredRows() {
    var column = $("ami-filter-coluna").value, value = $("ami-filter-valor").value;
    return ordenarJulgamentos((modo === 'julgamentos' ? respostasCentral : julgamentos).filter(function (j) {
      return SLTTable.matches('ami-filter', filterValue(j, column) === (value === '__empty__' ? '' : value), Boolean(column && value));
    }));
  }
  function syncEnvironmentFilterOptions() {
    var column = $("ami-filter-coluna").value;
    SLTTable.values($("ami-filter-valor"), modo === 'julgamentos' ? respostasCentral : julgamentos, function (j) { return filterValue(j, column); });
    $("ami-filter-valor").disabled = !column;
  }
  function setupEnvironmentFilters() {
    if (modo === "julgamentos") environmentFilterColumns = [["nome", "Nome do julgamento"], ["status", "Situação"], ["enviadas", "Convidados / inscritos"], ["recebidas", "Recebidas"], ["preenchimento", "Em preenchimento"], ["finalizadas", "Finalizadas"], ["consistentes", "Finalizadas com consistência"], ["valido_ate", "Prazo"], ["atualizadoEm", "Atualizado em"]];
    if (modo === "espaco") {
      environmentFilterColumns = environmentFilterColumns.filter(([column]) => !["id", "matriz_id", "hierarquizacao_id"].includes(column));
      environmentFilterColumns.push(["url_publica", "Link público"]);
    }
    $("ami-filter-coluna").insertAdjacentHTML("beforeend", environmentFilterColumns.map(function (entry) { return '<option value="' + entry[0] + '">' + entry[1] + '</option>'; }).join(''));
    function change() { currentPage = 1; selectedIds.clear(); editingId = null; render(); }
    $("ami-filter-coluna").onchange = function () { $("ami-filter-valor").value = ''; syncEnvironmentFilterOptions(); change(); };
    $("ami-filter-valor").onchange = change;
    SLTTable.bindFilter('ami-filter', change, function () { $("ami-filter-coluna").value = ''; $("ami-filter-valor").value = ''; syncEnvironmentFilterOptions(); });
  }
  function updateSelectedId() { selectedId = selectedIds.size === 1 ? Array.from(selectedIds)[0] : null; }
  function changeRowSelection(id, checked) {
    if (editingId) return;
    if (checked) selectedIds.add(id); else selectedIds.delete(id);
    updateSelectedId();
    render();
  }
  function syncSelectAll(rows) {
    var checkbox = $("ami-select-all-rows");
    if (!checkbox) return;
    var selectedCount = rows.filter(function (item) { return selectedIds.has(item.id); }).length;
    checkbox.checked = rows.length > 0 && selectedCount === rows.length;
    checkbox.indeterminate = selectedCount > 0 && selectedCount < rows.length;
    checkbox.disabled = Boolean(editingId) || rows.length === 0;
  }
  function render() {
    var rows = filteredRows();
    var source = modo === "julgamentos" ? respostasCentral : julgamentos;
    var validIds = new Set(source.map(function (item) { return item.id; }));
    selectedIds.forEach(function (id) { if (!validIds.has(id)) selectedIds.delete(id); });
    updateSelectedId();
    var pageCount = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
    currentPage = Math.min(currentPage, pageCount);
    var pageRows = rows.slice((currentPage - 1) * PAGE_SIZE, currentPage * PAGE_SIZE);
    if (modo === "julgamentos") {
      $("ami-count").textContent = rows.length + (rows.length === 1 ? " julgamento" : " julgamentos");
      renderAnalysisRounds(pageRows);
    } else {
      $("ami-count").textContent = rows.length + (rows.length === 1 ? " julgamento" : " julgamentos");
      window.renderTabelaColaborativa("ami-judgments", pageRows, {
        selectedId: selectedId, selectedIds: selectedIds, editingId: editingId, paginated: true,
        linksFor: actionLinks, onSelectionChange: changeRowSelection,
        ...(modo === "espaco" ? { publicUrlFor: publicEnrollmentUrl, onOpenCollaborators: openSavedCollaborators } : {}),
      });
    }
    syncPairwiseButtons();
    syncViewButton();
    syncSelectAll(rows);
    SLTTable.summary("ami-count", selectedIds.size, pageRows.length, source.length);
    var pagination = $("ami-judgments-pagination");
    pagination.querySelector("[data-page-label]").textContent = "Página " + currentPage + " de " + pageCount;
    pagination.querySelector("[data-page-first]").disabled = pagination.querySelector("[data-page-prev]").disabled = Boolean(editingId) || currentPage <= 1;
    pagination.querySelector("[data-page-last]").disabled = pagination.querySelector("[data-page-next]").disabled = Boolean(editingId) || currentPage >= pageCount;
  }
  function renderAnalysisRounds(rows) {
    $("ami-judgments").innerHTML = rows.map(function (j) { var selected = selectedIds.has(j.id), convidados = totalParticipantes(j), finalizadas = j.total_respostas || 0, preenchendo = j.respostas_em_preenchimento || 0, consistentes = j.respostas_consistentes || 0, recebidas = finalizadas + preenchendo; return '<tr class="collab-round-row ' + (selected ? "is-selected" : "") + '"><td class="col-select"><input type="checkbox" class="ami-row-select" data-analysis-round="' + escapeHtml(j.id) + '" ' + (selected ? "checked" : "") + '></td><td>' + escapeHtml(j.nome || "—") + '</td><td' + SicardAhpStatus.atributo(statusLabel(j.status)) + '>' + escapeHtml(statusLabel(j.status)) + '</td><td>' + (participacaoPublica(j) ? convidados : ratioLabel(convidados, convidados)) + '</td><td>' + ratioLabel(recebidas, convidados) + '</td><td>' + ratioLabel(preenchendo, convidados) + '</td><td>' + ratioLabel(finalizadas, convidados) + '</td><td>' + ratioLabel(consistentes, convidados) + '</td><td>' + escapeHtml(deadlineLabel(j.valido_ate)) + '</td><td>' + escapeHtml(deadlineLabel(j.atualizadoEm)) + '</td></tr>'; }).join("") || '<tr><td colspan="10" class="ami-empty">Nenhum julgamento encontrado.</td></tr>';
    $("ami-judgments").querySelectorAll("[data-analysis-round]").forEach(function (input) { input.addEventListener("change", function () { changeRowSelection(input.dataset.analysisRound, input.checked); }); });
  }
  function ratioLabel(realizado, total) { var percentage = total > 0 ? Math.round((realizado / total) * 100) : 0; return '<span class="ami-ratio"><strong>' + realizado + '/' + total + '</strong><small>' + percentage + '%</small></span>'; }
  function fmtNumber(value) { return value == null ? "—" : Number(value).toFixed(3); }
  // Uma cor por julgador, estavel entre tabela, grafico e legenda.
  function judgeColors(pairs) {
    var nomes = [], mapa = {};
    pairs.forEach(function (pair) { (pair.pontos || []).forEach(function (ponto) { if (!(ponto.resposta_id in mapa)) { mapa[ponto.resposta_id] = "var(--ami-chart-" + ((nomes.length % 8) + 1) + ")"; nomes.push({ id: ponto.resposta_id, nome: ponto.respondente, cor: mapa[ponto.resposta_id] }); } }); });
    return { mapa: mapa, lista: nomes };
  }
  // Barras dos indices atribuidos, ligadas linha a linha com a tabela ao lado:
  // cada grupo carrega o data-pair da linha correspondente, e o realce e
  // acionado pelos dois sentidos em renderPairsSection.
  // Pares que o julgador respondeu: em recortes de dimensoes distintos cada
  // julgador so recebe os pares dos seus criterios.
  function paresDoJulgador(pairs, julgadorId) {
    if (!julgadorId) return pairs;
    return pairs.filter(function (pair) { return (pair.pontos || []).some(function (ponto) { return String(ponto.resposta_id) === String(julgadorId); }); });
  }
  // Titulo do grafico, fora do cartao, no mesmo padrao dos rotulos das tabelas.
  function tituloGraficoPares(todosPares, destaque, ctx) {
    var escolhido = destaque ? judgeColors(todosPares).lista.filter(function (j) { return j.id === destaque; })[0] : null;
    return "Gr\u00e1fico dos \u00edndices por par de " + ctx.itens + (escolhido ? " \u00b7 " + escolhido.nome : "");
  }
  // `recorte` sao os pares da pagina corrente da tabela ao lado: o grafico
  // acompanha a paginacao, o filtro e a ordenacao da tabela.
  // Degraus da escala de Saaty na ordem da regua do formulario: 9 a esquerda (CT 1), 1/9 a direita (CT 2).
  var PASSOS_REGUA_SAATY = [9, 7, 5, 3, 1, 1 / 3, 1 / 5, 1 / 7, 1 / 9];
  function passoRotulo(passo) { return passo >= 1 ? String(passo) : fmtNumber(passo); }
  function indicePassoRegua(valor) {
    var melhor = 4, diferenca = Infinity;
    PASSOS_REGUA_SAATY.forEach(function (passo, indice) {
      var distancia = Math.abs(Math.log(passo) - Math.log(Number(valor) || 1));
      if (distancia < diferenca) { melhor = indice; diferenca = distancia; }
    });
    return melhor;
  }
  function analysisPairBars(todosPares, destaque, recorte, ctx, lotesPendentes) {
    var S = ctx.sigla;
    var cores = judgeColors(todosPares), pairs = recorte || paresDoJulgador(todosPares, destaque);
    if (!paresDoJulgador(todosPares, destaque).length) return '<p class="ami-empty">Sem respostas enviadas para o gr\u00e1fico.</p>';
    if (!pairs.length) return '<p class="ami-empty">Nenhum par nesta p\u00e1gina da tabela.</p>';
    var visiveis = destaque ? cores.lista.filter(function (j) { return j.id === destaque; }) : cores.lista;
    var codigos = new Map(judgeOptions().map(function (julgador) { return [julgador.id, julgador.codigo]; }));
    // Mesma orientacao da regua do formulario publico: o criterio 1 do par fica
    // a esquerda (9 ... 3), 1 no centro e o criterio 2 a direita (1/3 ... 1/9).
    // Cada degrau da escala vale 1/8 da meia-largura da trilha.
    var linhas = pairs.map(function (pair) {
      var trilhas = visiveis.map(function (julgador) {
        var ponto = (pair.pontos || []).filter(function (item) { return item.resposta_id === julgador.id; })[0];
        if (!ponto) return '';
        var valor = Number(ponto.valor) || 1, indice = indicePassoRegua(valor), rotulo = fmtNumber(valor), sentido = valor > 1.0005 ? "a" : valor < 0.9995 ? "b" : "";
        var codigoJulgador = codigos.get(String(julgador.id)) || "";
        var descricao = (codigoJulgador ? codigoJulgador + " · " : "") + julgador.nome + ": " + rotulo + (sentido === "a" ? " (" + S + " 1, " + pair.criterio_a + ", mais importante)" : sentido === "b" ? " (" + S + " 2, " + pair.criterio_b + ", mais importante)" : " (igual import\u00e2ncia)");
        // Mesma marcacao da regua do formulario publico (.saaty-scale), em miniatura.
        var graduacoes = PASSOS_REGUA_SAATY.map(function (passo, n) {
          return '<span class="saaty-tick' + (n === indice ? ' is-selected' : '') + '" style="left:' + (n / 8 * 100).toFixed(2) + '%"><span class="saaty-tick-mark"></span><span class="ami-pair-bars__tick-val">' + (n === indice ? rotulo : passoRotulo(passo)) + '</span></span>';
        }).join("");
        var regua = '<div class="saaty-scale ami-pair-bars__ruler" aria-valuemin="0" aria-valuemax="8" aria-valuenow="' + indice + '"><div class="saaty-arrow"></div><div class="saaty-rail">' + graduacoes + '<div class="saaty-handle" style="left:' + (indice / 8 * 100).toFixed(2) + '%"></div></div></div>';
        return '<div class="ami-pair-bars__line" data-judge="' + escapeHtml(julgador.id) + '" title="' + escapeHtml(descricao) + '" aria-label="' + escapeHtml(descricao) + '"><strong class="ami-pair-bars__judge-code" aria-hidden="true"' + (destaque ? '' : ' data-judge-open="' + escapeHtml(julgador.id) + '"') + '>' + codigoJulgador + '</strong><span class="ami-pair-bars__end is-a" aria-hidden="true">' + S + ' 1</span>' + regua + '<span class="ami-pair-bars__end is-b" aria-hidden="true">' + S + ' 2</span></div>';
      }).filter(Boolean);
      var rotulo = pair.criterio_a + " \u00d7 " + pair.criterio_b, codigo = codigoPar(pair, todosPares);
      return '<div class="ami-pair-bars__row" data-pair="' + pair.i + '-' + pair.j + '" role="button" tabindex="0" aria-label="' + escapeHtml("Selecionar " + codigo + ": " + rotulo) + '"><div class="ami-pair-bars__head">' + escapeHtml(codigo + " · " + rotulo) + '</div><div class="ami-pair-bars__plot">' + lotesDeLinhas(trilhas, lotesPendentes) + '</div></div>';
    }).join("");
    return '<figure class="ami-pair-bars" data-selecionavel><div class="ami-pair-bars__grid">' + linhas + '</div></figure>';
  }
  // Cada julgador ocupa cerca de 35 nos na regua; com dezenas de julgadores por par, montar todas as
  // linhas de uma vez criava dezenas de milhares de nos. As linhas vao em lotes e so os lotes proximos
  // da area visivel do cartao recebem conteudo (ativarLotesPares); os demais reservam a altura exata.
  var LINHAS_POR_LOTE_PARES = 8;
  function lotesDeLinhas(trilhas, pendentes) {
    if (!pendentes) return trilhas.join("");
    var html = "";
    for (var inicio = 0; inicio < trilhas.length; inicio += LINHAS_POR_LOTE_PARES) {
      var lote = trilhas.slice(inicio, inicio + LINHAS_POR_LOTE_PARES);
      pendentes.push(lote.join(""));
      html += '<div class="ami-pair-bars__lote" data-lote="' + (pendentes.length - 1) + '" data-linhas="' + lote.length + '"></div>';
    }
    return html;
  }
  var observadoresLotesPares = new WeakMap();
  function ativarLotesPares(plot, pendentes) {
    if (observadoresLotesPares.has(plot)) { observadoresLotesPares.get(plot).disconnect(); observadoresLotesPares.delete(plot); }
    var lotes = Array.prototype.slice.call(plot.querySelectorAll(".ami-pair-bars__lote[data-lote]"));
    if (!lotes.length) return;
    function preencher(lote) {
      if (!lote.dataset.lote) return;
      lote.innerHTML = pendentes[Number(lote.dataset.lote)];
      lote.removeAttribute("data-lote");
      lote.style.removeProperty("height");
    }
    preencher(lotes[0]);
    // Enquanto a area estiver oculta (primeira abertura), a linha nao tem altura: mede quando ganhar tamanho.
    (function medir() {
      if (!plot.isConnected || !lotes[1] || !lotes[1].dataset.lote) return;
      var linha = lotes[0].querySelector(".ami-pair-bars__line"), altura = linha ? linha.getBoundingClientRect().height : 0;
      var rolavel = /auto|scroll/.test(getComputedStyle(plot).overflowY);
      if (!altura && linha && typeof ResizeObserver === "function") {
        var espera = new ResizeObserver(function () {
          if (!linha.getBoundingClientRect().height) return;
          espera.disconnect(); medir();
        });
        espera.observe(linha);
        observadoresLotesPares.set(plot, espera);
        return;
      }
      if (!altura || !rolavel || typeof IntersectionObserver !== "function") { lotes.forEach(preencher); return; }
      var espaco = parseFloat(getComputedStyle(lotes[0]).rowGap) || 0;
      lotes.forEach(function (lote) {
        if (!lote.dataset.lote) return;
        var n = Number(lote.dataset.linhas);
        lote.style.height = (n * altura + Math.max(0, n - 1) * espaco) + "px";
      });
      var margem = 400, limite = plot.getBoundingClientRect().bottom + margem;
      var observador = new IntersectionObserver(function (entradas) {
        entradas.forEach(function (entrada) {
          if (entrada.isIntersecting) { observador.unobserve(entrada.target); preencher(entrada.target); }
        });
      }, { root: plot, rootMargin: margem + "px 0px" });
      observadoresLotesPares.set(plot, observador);
      // Os lotes ja visiveis sao preenchidos agora, sem esperar o observador, para nao piscar. As
      // posicoes sao lidas antes de qualquer preenchimento para nao forcar um layout por lote.
      var visiveis = new Set(lotes.filter(function (lote) { return lote.dataset.lote && lote.getBoundingClientRect().top < limite; }));
      lotes.forEach(function (lote) {
        if (!lote.dataset.lote) return;
        if (visiveis.has(lote)) preencher(lote);
        else observador.observe(lote);
      });
    })();
  }
  // Faixa fixa sob o canvas do grafico, no lugar da barra de botoes da tabela ao lado: a mesma
  // regua das miniaturas (sem valor selecionado), nomeada como a escala.
  function legendaEscalaSaaty(escalaId, S) {
    var graduacoes = PASSOS_REGUA_SAATY.map(function (passo, n) {
      var rotulo = passo >= 1 ? String(passo) : "1/" + Math.round(1 / passo);
      return '<span class="saaty-tick" style="left:' + (n / 8 * 100).toFixed(2) + '%"><span class="saaty-tick-mark"></span><span class="ami-pair-bars__tick-val">' + rotulo + '</span></span>';
    }).join("");
    var regua = '<div class="saaty-scale ami-pair-bars__ruler" aria-hidden="true"><div class="saaty-arrow"></div><div class="saaty-rail">' + graduacoes + '</div></div>';
    return '<div class="ami-chart-scale" id="' + escalaId + '" role="note" aria-label="Intensidade de import\u00e2ncia, escala de Saaty de 9 a ' + passoRotulo(PASSOS_REGUA_SAATY.at(-1)) + ', centrada em 1 (igual import\u00e2ncia). \u00c0 esquerda, o ' + S + ' 1 do par \u00e9 mais importante; \u00e0 direita, o ' + S + ' 2.">' +
      '<div class="ami-chart-scale__title ami-pair-bars__line" aria-hidden="true"><span></span><span class="ami-pair-bars__end is-a">' + S + ' 1</span><strong class="ami-chart-scale__name">Intensidade de import\u00e2ncia</strong><span class="ami-pair-bars__end is-b">' + S + ' 2</span></div>' +
      '<div class="ami-pair-bars__line ami-chart-scale__line"><span></span><span class="ami-pair-bars__end is-a" aria-hidden="true">' + S + ' 1</span>' + regua + '<span class="ami-pair-bars__end is-b" aria-hidden="true">' + S + ' 2</span></div></div>';
  }
  function analysisRangeBars(items) {
    if (!items.length) return '<p class="ami-empty">Sem respostas enviadas para o gr\u00e1fico.</p>';
    var maximo = Math.max.apply(null, items.map(function (item) { return Number(item.maximo) || 0; })) || 1;
    return '<figure class="ami-range-chart" role="img" aria-label="Peso m\u00e9dio por crit\u00e9rio com faixa entre m\u00ednimo e m\u00e1ximo">' + items.map(function (item) {
      var esquerda = (Number(item.minimo) || 0) / maximo * 100, direita = (Number(item.maximo) || 0) / maximo * 100, media = (Number(item.media) || 0) / maximo * 100;
      return '<div class="ami-range-chart__row"><span class="ami-range-chart__label" title="' + escapeHtml(item.criterio) + '">' + escapeHtml(item.criterio) + '</span><div class="ami-range-chart__track"><span class="ami-range-chart__span" style="left:' + esquerda.toFixed(2) + '%;width:' + Math.max(0.6, direita - esquerda).toFixed(2) + '%" title="Faixa: ' + escapeHtml(fmtNumber(item.minimo) + " a " + fmtNumber(item.maximo)) + '"></span><span class="ami-range-chart__mean" style="left:' + media.toFixed(2) + '%" title="M\u00e9dia: ' + escapeHtml(fmtNumber(item.media)) + '"></span></div><strong>' + fmtNumber(item.media) + '</strong></div>';
    }).join("") + '<figcaption>Barra clara: faixa entre o menor e o maior peso atribu\u00eddo. Tra\u00e7o: peso m\u00e9dio.</figcaption></figure>';
  }
  // Linhas sempre os mesmos pares; o que muda com a selecao sao as colunas:
  // todos os julgadores lado a lado, ou o valor de um deles. As descritivas
  // acompanham as duas leituras.
  function modaLabel(pair) { var modas = pair.modas || []; return modas.length ? modas.map(fmtNumber).join(", ") : "\u2014"; }
  // O codigo identifica o par na tabela e no grafico e nao muda com o filtro de
  // julgador: o mesmo par mantem o mesmo codigo em qualquer visao.
  function codigoPar(pair, todosPares) { return "Par " + (todosPares.indexOf(pair) + 1); }
  function nomeCurtoCriterio(nome) { var partes = String(nome || "").split(" \u2014 "); return partes[partes.length - 1].trim() || String(nome || ""); }
  function celulaCriterio(nome, escopo) {
    var prefixo = escopo ? escopo + " · " : "";
    return '<td class="ami-stats-table__name" title="' + escapeHtml(prefixo + nome) + '">' + escapeHtml(prefixo + nomeCurtoCriterio(nome)) + '</td>';
  }
  function celulaCodigo(codigo) { return '<td class="ami-stats-table__codigo"><strong>' + escapeHtml(codigo) + '</strong></td>'; }
  function pairsTable(todosPares, destaque, ctx) {
    var cores = judgeColors(todosPares), pairs = paresDoJulgador(todosPares, destaque);
    var descritivas = ["M\u00e9dia aritm\u00e9tica", "M\u00e9dia geom\u00e9trica", "Mediana", "Moda", "Valor aplicado"];
    var cabecalho, corpo;
    if (destaque) {
      // Um unico valor por par: nao ha o que descrever, entao a tabela fica so
      // com o indice atribuido e o grafico vai para o lado.
      cabecalho = ["Par de " + ctx.itens, "\u00cdndice atribu\u00eddo", "Valor aplicado"];
      corpo = pairs.map(function (pair) {
        var ponto = (pair.pontos || []).filter(function (item) { return item.resposta_id === destaque; })[0];
        return '<tr data-pair="' + pair.i + '-' + pair.j + '">' + celulaCodigo(codigoPar(pair, todosPares)) + celulaCriterio(pair.criterio_a, pair.escopo) + celulaCriterio(pair.criterio_b) + '<td><strong>' + fmtNumber(ponto?.valor) + '</strong></td><td data-ami-applied></td></tr>';
      });
    } else {
      cabecalho = ["Par de " + ctx.itens].concat(cores.lista.map(function (julgador) {
        return escapeHtml(codigoJulgador(julgador.id) + " · " + julgador.nome);
      })).concat(descritivas);
      corpo = pairs.map(function (pair) {
        var celulas = cores.lista.map(function (julgador) {
          var ponto = (pair.pontos || []).filter(function (item) { return item.resposta_id === julgador.id; })[0];
          if (!ponto) return '<td data-col-grupo="julgadores">\u2014</td>';
          var valor = fmtNumber(ponto.valor);
          return '<td class="ami-stats-table__valor" data-col-grupo="julgadores" title="' + escapeHtml(julgador.nome + ": " + valor) + '">' + valor + '</td>';
        }).join("");
        return '<tr data-pair="' + pair.i + '-' + pair.j + '">' + celulaCodigo(codigoPar(pair, todosPares)) + celulaCriterio(pair.criterio_a, pair.escopo) + celulaCriterio(pair.criterio_b) + celulas + '<td data-col-grupo="medidas">' + fmtNumber(pair.media) + '</td><td data-col-grupo="medidas">' + fmtNumber(pair.media_geometrica) + '</td><td data-col-grupo="medidas">' + fmtNumber(pair.mediana) + '</td><td data-col-grupo="medidas">' + modaLabel(pair) + '</td><td data-col-grupo="medidas" data-ami-applied></td></tr>';
      });
    }
    var totalJulgadores = destaque ? 0 : cores.lista.length;
    var titulos = cabecalho.slice(1).map(function (titulo, indice) {
      var grupo = destaque ? "" : ' data-col-grupo="' + (indice < totalJulgadores ? "julgadores" : "medidas") + '"';
      return '<th rowspan="2" scope="col"' + grupo + '>' + titulo + '</th>';
    }).join("");
    return '<table class="admin-table ami-stats-table ami-table--indices" data-grouped-headers="true"><thead><tr><th rowspan="2" scope="col">C\u00f3digo</th><th colspan="2" scope="colgroup">Par de ' + ctx.itens + '</th>' + titulos + '</tr><tr class="ami-pair-leaf-headers"><th scope="col">' + ctx.item + ' 1</th><th scope="col">' + ctx.item + ' 2</th></tr></thead><tbody>' + (corpo.join("") || '<tr><td colspan="' + (cabecalho.length + 2) + '">Sem respostas enviadas.</td></tr>') + '</tbody></table>';
  }
  // Grupos de colunas da tabela de pares: botoes redondos (padrao dos botoes do filtro) que ocultam e
  // mostram as colunas dos julgadores e as medidas de tendencia central, com a faixa de grupos no topo.
  var GRUPOS_COLUNAS_PARES = [
    { id: "julgadores", titulo: "Julgadores", simbolo: "J", cor: "#2e7d6b" },
    { id: "medidas", titulo: "Medidas de tend\u00eancia central", simbolo: "x\u0304", cor: "#8a5a00" }
  ];
  function agruparColunasPares(tabela, ocultos, grupos) {
    grupos = grupos || GRUPOS_COLUNAS_PARES;
    var barra = tabela && tabela.closest(".ami-filtered-table") && tabela.closest(".ami-filtered-table").querySelector(".admin-filter-bar");
    if (!barra || !tabela.querySelector("th[data-col-grupo]")) return;
    var gruposOcultosPares = ocultos || {};
    var caixa = document.createElement("div");
    caixa.className = "cg-botoes";
    caixa.setAttribute("role", "group");
    caixa.setAttribute("aria-label", "Grupos de colunas");
    function desenhar() {
      grupos.forEach(function (grupo) { tabela.classList.toggle("ami-oculta-" + grupo.id, Boolean(gruposOcultosPares[grupo.id])); });
      grupos.forEach(function (grupo) {
        tabela.tHead.querySelectorAll('th[data-col-grupo="' + grupo.id + '"]').forEach(function (th) { th.style.setProperty("background", grupo.cor, "important"); th.style.setProperty("color", "#ffffff", "important"); });
      });
      Array.prototype.forEach.call(caixa.children, function (botao) {
        var ativo = !gruposOcultosPares[botao.dataset.grupo];
        botao.classList.toggle("is-ativo", ativo);
        botao.setAttribute("aria-pressed", String(ativo));
      });
      if (window.SLTTableFit) window.SLTTableFit();
    }
    grupos.forEach(function (grupo) {
      var botao = document.createElement("button");
      botao.type = "button";
      botao.className = "cg-botao";
      botao.dataset.grupo = grupo.id;
      botao.title = grupo.titulo;
      botao.setAttribute("aria-label", grupo.titulo);
      botao.textContent = grupo.simbolo;
      botao.style.setProperty("--cg-cor", grupo.cor);
      botao.addEventListener("click", function () { gruposOcultosPares[grupo.id] = !gruposOcultosPares[grupo.id]; desenhar(); });
      caixa.appendChild(botao);
    });
    barra.appendChild(caixa);
    desenhar();
  }
  var CTX_CRITERIOS = { id: "criterios", itens: "crit\u00e9rios", item: "Crit\u00e9rio", sigla: "CT", ocultos: {},
    ids: { tabela: "ami-analysis-pairs", grafico: "ami-analysis-pairs-chart", plot: "ami-analysis-pairs-plot", escala: "ami-pairs-chart-scale", pag: "ami-pairs-chart-pagination", resumo: "ami-pairs-chart-summary", corpo: "ami-analysis-pairs-body" } };
  var CTX_DIMENSOES = { id: "dimensoes", itens: "dimens\u00f5es", item: "Dimens\u00e3o", sigla: "DM", ocultos: {},
    ids: { tabela: "ami-dim-pairs", grafico: "ami-dim-pairs-chart", plot: "ami-dim-pairs-plot", escala: "ami-dim-chart-scale", pag: "ami-dim-chart-pagination", resumo: "ami-dim-chart-summary", corpo: "ami-dim-pairs-body" } };
  function renderAppliedPairValues(foco, focosPorRecorte, ctx) {
    var tabela = $((ctx || CTX_CRITERIOS).ids.tabela).querySelector("table"), estado = tabela.analysisControls;
    estado.rows.forEach(function (linha) {
      var indices = linha.dataset.pair.split("-"), origem = indices[0].split(":");
      var resultado = origem.length === 1 ? foco : focosPorRecorte[Number(origem[0])];
      var i = Number(origem[origem.length - 1]), j = Number(indices[1]);
      var valor = resultado?.matriz[i]?.[j];
      linha.querySelector("[data-ami-applied]").textContent = fmtNumber(valor);
    });
    estado.options();
    estado.draw();
  }
  // A lista de julgadores vem das respostas enviadas daquele julgamento, e nao
  // de uma lista fixa: quem responde entra na lista sozinho.
  function judgeOptions() {
    return (analysisSource.respostas || []).filter(function (r) { return r.status === "enviada"; })
      .map(function (r) { return { id: String(r.id), codigo: codigoJulgador(r.id), nome: r.nome_completo, instituicao: r.instituicao }; });
  }
  function codigoJulgador(id) {
    var respostas = (analysisSource?.respostas || []), r = respostas.find(function (item) { return String(item.id) === String(id); });
    return r?.estatisticas?.exogeno?.codigo || "J" + (respostas.filter(function (item) {
      return item.status === "enviada" && !item.estatisticas?.exogeno;
    }).findIndex(function (item) { return String(item.id) === String(id); }) + 1);
  }
  function renderPairsSection() {
    var pairs = analysisWorkspace.estatisticas.por_par, julgadores = judgeOptions();
    if (selectedJudgeId && !julgadores.some(function (j) { return j.id === selectedJudgeId; })) selectedJudgeId = null;
    var select = $("ami-pairs-judge");
    select.innerHTML = '<option value="">Todos os julgadores</option>' + julgadores.map(function (j, indice) {
      return '<option value="' + escapeHtml(j.id) + '"' + (j.id === selectedJudgeId ? " selected" : "") + '>' + escapeHtml(j.codigo) + " \u00b7 " + escapeHtml(j.nome) + (j.instituicao ? " (" + escapeHtml(j.instituicao) + ")" : "") + '</option>';
    }).join("");
    if (!select.dataset.bound) {
      select.dataset.bound = "1";
      select.addEventListener("change", function () {
        selectedJudgeId = select.value || null;
        if (analysisMode === "edit") {
          var todos = analysisSource.ambiente.modo_comparacao === "duas_etapas"
            ? judgeOptions().map(function (j) { return j.id; })
            : respostasEnviadas(analysisWorkspace).map(function (r) { return String(r.id); });
          analysisResponseIds = new Set(selectedJudgeId ? [selectedJudgeId] : todos);
        }
        renderResponsesForConsolidation(analysisWorkspace);
        renderPairsSection();
      });
    }
    var visiveis = paresDoJulgador(pairs, selectedJudgeId).length;
    $("ami-pairs-judge-hint").textContent = (selectedJudgeId
      ? visiveis + (visiveis === 1 ? " par atribu\u00eddo a este julgador" : " pares atribu\u00eddos a este julgador") + " de " + pairs.length + " do julgamento"
      : julgadores.length + (julgadores.length === 1 ? " julgador com resposta enviada" : " julgadores com resposta enviada") + " \u00b7 " + pairs.length + (pairs.length === 1 ? " par de crit\u00e9rios" : " pares de crit\u00e9rios"));
    if (analysisDims) $("ami-pairs-judge-hint").textContent =
      (selectedJudgeId ? "Índices deste julgador" : julgadores.length + " julgadores com resposta enviada") +
      " · Pares de dimensões: " + paresDoJulgador(analysisDims.estatisticas.por_par, selectedJudgeId).length +
      " · Pares de critérios: " + visiveis;
    renderBlocoPares(CTX_CRITERIOS, pairs, analysisWorkspace.ambiente);
    $("ami-dim-pairs-group").hidden = !analysisDims;
    $("ami-criteria-pairs-title").hidden = !analysisDims;
    if (analysisDims) renderBlocoPares(CTX_DIMENSOES, analysisDims.estatisticas.por_par, analysisDims.ambiente);
    renderFioDerivado(analysisWorkspace);
  }
  function renderBlocoPares(ctx, pairs, ambiente) {
    var I = ctx.ids;
    $(I.tabela).innerHTML = pairsTable(pairs, selectedJudgeId, ctx);
    if (modo === "espaco") addTableLabel($(I.tabela).querySelector("table"), "Tabela dos índices de importância de Saaty por par de " + ctx.itens);
    $(I.grafico).innerHTML = '<div class="ami-chart-stack"><p class="ami-table-label ami-chart-label">' + escapeHtml(tituloGraficoPares(pairs, selectedJudgeId, ctx)) + '</p>' +
      '<div class="ami-chart-card" id="' + I.plot + '" role="region" aria-label="Pares de ' + ctx.itens + ' do gráfico" tabindex="0" data-mutacoes-sem-tabela></div>' + legendaEscalaSaaty(I.escala, ctx.sigla) +
      '<div class="admin-table-footer ami-chart-footer"><nav id="' + I.pag + '" class="admin-pagination" aria-label="Paginar pares do gr\u00e1fico"></nav><p id="' + I.resumo + '" class="admin-table-summary" aria-live="polite"></p></div></div>';
    SLTAnalysisTable($(I.tabela).querySelector("table"), ambiente);
    agruparColunasPares($(I.tabela).querySelector("table"), ctx.ocultos);
    ligarGraficoATabela(pairs, selectedJudgeId, ctx);
    espelharRotuloDaTabela($(I.tabela), $(I.grafico).querySelector(".ami-chart-label"));
    ligarRealcePares(ctx);
  }
  // O titulo do grafico e um rotulo igual ao da tabela ao lado, inclusive no
  // tamanho de fonte que table-labels.js ajusta depois de renderizar.
  var observadoresRotulo = new WeakMap();
  function espelharRotuloDaTabela(tabelaRaiz, rotulo) {
    var host = tabelaRaiz && (tabelaRaiz.closest(".ami-report-table") || tabelaRaiz.parentElement);
    if (!host || !rotulo) return;
    var agendado = 0;
    function aplicar() {
      agendado = 0;
      var origem = host.querySelector(".sicard-table-label, .ami-table-label");
      if (origem && origem !== rotulo) {
        var tamanho = origem.style.fontSize || getComputedStyle(origem).fontSize;
        if (rotulo.style.fontSize !== tamanho) rotulo.style.fontSize = tamanho;
      }
    }
    agendado = requestAnimationFrame(aplicar);
    // Coalescido por quadro: cada mutação do bloco disparava uma leitura de estilo calculado.
    if (observadoresRotulo.has(tabelaRaiz)) observadoresRotulo.get(tabelaRaiz).disconnect();
    var observadorRotulo = new MutationObserver(function () { if (!agendado) agendado = requestAnimationFrame(aplicar); });
    observadoresRotulo.set(tabelaRaiz, observadorRotulo);
    observadorRotulo.observe(host, { childList: true, subtree: true, attributes: true, attributeFilter: ["style"] });
  }
  // O grafico e uma segunda leitura da tabela: mostra os pares da pagina
  // corrente, na mesma ordem, e o seu paginador e o da tabela movem a mesma
  // pagina. O contador repete o da tabela.
  function ligarGraficoATabela(pairs, destaque, ctx) {
    var I = ctx.ids;
    var tabela = $(I.tabela).querySelector("table"), estado = tabela && tabela.analysisControls;
    if (!estado) return;
    var corpo = tabela.tBodies[0], plot = $(I.plot);
    var conteiner = tabela.closest(".ami-filtered-table") || corpo;
    var pilha = plot.closest(".ami-chart-stack"), faixa = $(I.escala);
    if (observadoresAlturaPares[ctx.id]) observadoresAlturaPares[ctx.id].disconnect();
    // O cartao ocupa a mesma faixa vertical do contêiner da tabela (filtro, cabeçalho e linhas) e a
    // legenda da escala ocupa a da barra de botões, compensando as diferenças de espaçamento entre os lados.
    function alinharCartao() {
      var lado = pilha && getComputedStyle(pilha).position === "absolute";
      var acoes = conteiner.closest(".ami-report-table")?.querySelector(".standard-table-actions");
      plot.style.marginTop = "0px";
      plot.style.height = conteiner.getBoundingClientRect().height + "px";
      if (!lado) { if (faixa) { faixa.style.height = ""; faixa.style.marginTop = ""; } return; }
      plot.style.marginTop = Math.round(conteiner.getBoundingClientRect().top - plot.getBoundingClientRect().top) + "px";
      if (!faixa || !acoes) return;
      // O titulo da faixa ocupa o intervalo entre a tabela e a barra de botoes; a regua alinha com a barra.
      var baseConteiner = conteiner.getBoundingClientRect().bottom;
      faixa.style.height = Math.round(acoes.getBoundingClientRect().bottom - baseConteiner) + "px";
      faixa.style.marginTop = "0px";
      faixa.style.marginTop = Math.round(baseConteiner - faixa.getBoundingClientRect().top) + "px";
    }
    var quadroAlinhamento = 0;
    var observador = observadoresAlturaPares[ctx.id] = new ResizeObserver(function () {
      // Adia ao proximo quadro: alterar a altura dentro do callback gera "ResizeObserver loop" no console.
      cancelAnimationFrame(quadroAlinhamento);
      quadroAlinhamento = requestAnimationFrame(alinharCartao);
    });
    observador.observe(conteiner, { box: "border-box" });
    if (pilha) observador.observe(pilha, { box: "border-box" });
    function desenhar() {
      var chaves = Array.prototype.map.call(corpo.rows, function (linha) { return linha.dataset.pair; }).filter(Boolean);
      var recorte = chaves.map(function (chave) { return pairs.filter(function (pair) { return pair.i + "-" + pair.j === chave; })[0]; }).filter(Boolean);
      var nav = $(I.pag), resumo = $(I.resumo);
      if (!plot || !nav || !resumo) return;
      var lotesPendentes = [];
      plot.innerHTML = analysisPairBars(pairs, destaque, recorte, ctx, lotesPendentes);
      ativarLotesPares(plot, lotesPendentes);
      SLTTable.paginate(nav.id, estado.filtered || [], estado.page, function (pagina) { estado.page = pagina; estado.draw(); });
      var selecionados = estado.rows.filter(function (linha) { return linha.querySelector("td:first-child input[type=checkbox]:checked"); }).length;
      SLTTable.summary(resumo.id, selecionados, recorte.length, estado.rows.length);
    }
    if (!estado.graficoLigado) {
      estado.graficoLigado = true;
      var original = estado.draw;
      estado.draw = function () { original(); desenhar(); };
    }
    desenhar();
  }
  // Selecao cruzada entre tabela e grafico: passar o cursor realca (is-hl) e
  // clicar fixa (is-sel) o mesmo par/criterio nos dois lados, e clicar de novo
  // desfaz. A delegacao fica na raiz da secao, que nao e recriada, e um
  // observador reaplica a selecao quando o conteudo e redesenhado (filtro,
  // paginacao ou troca de julgador).
  var selecaoCruzada = {};
  function marcarCruzado(raiz, atributo, chave, classe) {
    raiz.querySelectorAll("." + classe).forEach(function (el) { el.classList.remove(classe); });
    if (chave != null) raiz.querySelectorAll('[data-' + atributo + '="' + chave + '"]').forEach(function (el) {
      el.classList.add(classe);
      // Nas tabelas com dois pesos, a celula do peso leva junto o codigo e o nome do criterio da mesma linha.
      if (el.tagName === "TD" && el.parentElement) el.parentElement.querySelectorAll(".ami-stats-table__codigo, .ami-stats-table__name").forEach(function (irma) { irma.classList.add(classe); });
    });
    if (classe === "is-sel") raiz.querySelectorAll("[data-selecionavel]").forEach(function (el) { el.classList.toggle("has-sel", chave != null); });
  }
  // Ao selecionar numa das visoes, a linha ou o cartao correspondente na outra
  // e rolado para a area visivel do canvas.
  function levarContraparteAVista(raiz, alvo, atributo, chave) {
    var lado = raiz.children[0] && raiz.children[0].contains(alvo) ? raiz.children[1] : raiz.children[0];
    var contraparte = lado && lado.querySelector('[data-' + atributo + '="' + chave + '"]');
    if (contraparte) contraparte.scrollIntoView({ block: "nearest", inline: "nearest" });
  }
  function ligarSelecaoCruzada(raiz, atributo) {
    if (!raiz || raiz.dataset.selecaoCruzada) return;
    raiz.dataset.selecaoCruzada = atributo;
    var chaveEstado = (raiz.id || "") + atributo;
    function alvoDe(evento) { return evento.target.closest ? evento.target.closest('[data-' + atributo + ']') : null; }
    raiz.addEventListener("mouseover", function (evento) { var alvo = alvoDe(evento); marcarCruzado(raiz, atributo, alvo ? alvo.dataset[atributo] : null, "is-hl"); });
    raiz.addEventListener("mouseleave", function () { marcarCruzado(raiz, atributo, null, "is-hl"); });
    raiz.addEventListener("click", function (evento) {
      var alvo = alvoDe(evento);
      if (!alvo || evento.target.closest("input, button, a, label, select, [data-judge-open]")) return;
      var chave = alvo.dataset[atributo];
      selecaoCruzada[chaveEstado] = selecaoCruzada[chaveEstado] === chave ? null : chave;
      marcarCruzado(raiz, atributo, selecaoCruzada[chaveEstado], "is-sel");
      if (selecaoCruzada[chaveEstado] != null) levarContraparteAVista(raiz, alvo, atributo, chave);
    });
    raiz.addEventListener("keydown", function (evento) {
      var alvo = alvoDe(evento);
      if (alvo && alvo.getAttribute("role") === "button" && (evento.key === "Enter" || evento.key === " ")) { evento.preventDefault(); alvo.click(); }
    });
    new MutationObserver(function () { marcarCruzado(raiz, atributo, selecaoCruzada[chaveEstado], "is-sel"); }).observe(raiz, { childList: true, subtree: true });
  }
  function ligarRealcePares(ctx) {
    ligarSelecaoCruzada($(ctx.ids.corpo), "pair");
    var grafico = $(ctx.ids.grafico);
    if (grafico.dataset.legendaLigada) return;
    grafico.dataset.legendaLigada = "1";
    grafico.addEventListener("click", function (evento) {
      var item = evento.target.closest("[data-judge-open]");
      if (!item) return;
      selectedJudgeId = item.dataset.judgeOpen;
      if (analysisMode === "edit") analysisResponseIds = new Set([selectedJudgeId]);
      renderResponsesForConsolidation(analysisWorkspace); renderPairsSection();
    });
    grafico.addEventListener("keydown", function (evento) {
      var item = evento.target.closest("[data-judge-open]");
      if (item && (evento.key === "Enter" || evento.key === " ")) { evento.preventDefault(); item.click(); }
    });
  }
  function analysisMatrixTable(item) {
    var criteria = criteriosDoRegistro(analysisWorkspace, item), matrix = item.matriz_consolidada || [];
    if (!matrix.length) return '<p class="ami-empty">Matriz consolidada indisponível.</p>';
    return '<p class="sicard-table-label">Matriz consolidada</p><div class="matriz-table-wrap"><table class="admin-table matriz-view-table ami-stats-table ami-matrix"><thead><tr><th>Critério</th>' + criteria.map(function (criterion, index) { return '<th>' + escapeHtml(criterionName(criterion, index)) + '</th>'; }).join("") + '</tr></thead><tbody>' + matrix.map(function (row, rowIndex) { return '<tr><th scope="row">' + escapeHtml(criterionName(criteria[rowIndex], rowIndex)) + '</th>' + row.map(function (value) { return '<td>' + fmtNumber(value) + '</td>'; }).join("") + '</tr>'; }).join("") + '</tbody></table></div>';
  }
  // Motor AHP do cliente, espelhando api/services/ahp_engine.py: vetor de
  // prioridades pela media geometrica das linhas e metricas de consistencia.
  var RI_POR_N = { 1: 0, 2: 0, 3: 0.58, 4: 0.9, 5: 1.12, 6: 1.24, 7: 1.32, 8: 1.41, 9: 1.45, 10: 1.49 };
  function analisarMatriz(matriz) {
    var n = matriz.length;
    if (!n) return null;
    var geo = matriz.map(function (linha) { return Math.pow(linha.reduce(function (produto, valor) { return produto * Number(valor); }, 1), 1 / n); });
    var soma = geo.reduce(function (total, valor) { return total + valor; }, 0) || 1;
    var pesos = geo.map(function (valor) { return valor / soma; });
    if (n < 2) return { pesos: pesos, lambdaMax: n, ic: 0, ri: 0, rc: 0 };
    var lambdaMax = 0;
    for (var i = 0; i < n; i++) {
      var linha = 0;
      for (var j = 0; j < n; j++) linha += Number(matriz[i][j]) * pesos[j];
      lambdaMax += linha / pesos[i];
    }
    lambdaMax /= n;
    var ic = (lambdaMax - n) / (n - 1), ri = n <= 2 ? 0 : (RI_POR_N[n] || 1.49);
    return { pesos: pesos, lambdaMax: lambdaMax, ic: ic, ri: ri, rc: (n > 2 && ri > 0) ? ic / ri : 0 };
  }
  function mediana(valores) {
    var ordem = valores.slice().sort(function (a, b) { return a - b; }), meio = Math.floor(ordem.length / 2);
    return ordem.length % 2 ? ordem[meio] : (ordem[meio - 1] + ordem[meio]) / 2;
  }
  function modaParaMatriz(valores) {
    var frequencias = new Map();
    valores.forEach(function (valor) { frequencias.set(valor, (frequencias.get(valor) || 0) + 1); });
    var ocorrencias = Array.from(frequencias.entries());
    var maior = Math.max.apply(null, ocorrencias.map(function (entrada) { return entrada[1]; }));
    return mediana(ocorrencias.filter(function (entrada) { return entrada[1] === maior; }).map(function (entrada) { return entrada[0]; }));
  }
  var MEDIDAS = {
    geometrica: { rotulo: "m\u00e9dia geom\u00e9trica", calcula: function (valores) { return Math.exp(valores.reduce(function (soma, v) { return soma + Math.log(v); }, 0) / valores.length); } },
    aritmetica: { rotulo: "m\u00e9dia aritm\u00e9tica", calcula: function (valores) { return valores.reduce(function (soma, v) { return soma + v; }, 0) / valores.length; } },
    mediana: { rotulo: "mediana", calcula: mediana },
    moda: { rotulo: "moda", calcula: modaParaMatriz }
  };
  function respostasEnviadas(data) { return (data.respostas || []).filter(function (r) { return r.status === "enviada" && (r.matriz_comparacao || []).length; }); }
  function criteriosDoRegistro(data, registro) {
    var snapshot = (registro.estatisticas_analise || registro.estatisticas || {}).criterios_atribuidos;
    var recorte = (data.recortes || []).find(function (r) { return r.resposta_ids.includes(String(registro.id)); });
    return snapshot || (recorte && recorte.criterios) || data.ambiente.criterios || [];
  }
  function respostasMesmoRecorte(data, lista) {
    return lista.length < 2 || lista.every(function (r) {
      return JSON.stringify(criteriosDoRegistro(data, r)) === JSON.stringify(criteriosDoRegistro(data, lista[0]));
    });
  }
  // Na consulta (modo de visualizacao) nada e gravado: a agregacao usa todas as
  // respostas enviadas do recorte, sem a selecao nem a exclusao de inconsistentes
  // da consolidacao.
  function respostasDaAgregacao(data) {
    if (analysisMode !== "edit") return respostasEnviadas(data);
    var limite = Number($("ami-analysis-rc").value);
    return respostasEnviadas(data).filter(function (r) {
      return analysisResponseIds.has(String(r.id)) && (!$("ami-analysis-exclude-inconsistent").checked || (r.consistente && Number(r.razao_consistencia) <= limite));
    });
  }
  // Agrega o triangulo superior pela medida escolhida e espelha o reciproco: com
  // media aritmetica ou mediana, agregar as duas metades separadamente quebraria
  // a reciprocidade (a_ij x a_ji deixaria de ser 1).
  function matrizAgregada(enviadas, medida) {
    var n = enviadas[0].matriz_comparacao.length, calcula = (MEDIDAS[medida] || MEDIDAS.aritmetica).calcula;
    var matriz = [];
    for (var i = 0; i < n; i++) { matriz.push([]); for (var j = 0; j < n; j++) matriz[i].push(1); }
    for (var a = 0; a < n; a++) {
      for (var b = a + 1; b < n; b++) {
        var valores = enviadas.map(function (r) { return Number(r.matriz_comparacao[a][b]); });
        var valor = calcula(valores);
        matriz[a][b] = valor; matriz[b][a] = 1 / valor;
      }
    }
    return matriz;
  }
  // A matriz que alimenta as métricas e os pesos: a do julgador selecionado, a analise
  // registrada (so na consulta) ou a agregacao de todos pela medida escolhida.
  function analiseRegistrada(data) {
    if (data.recortesEmExibicao) return null;
    return analiseHomologada(data) || (data.analises || []).find(function (item) {
      return JSON.stringify(criteriosDoRegistro(data, item)) === JSON.stringify(data.ambiente.criterios);
    }) || null;
  }
  function matrizEmFoco(data) {
    var consulta = analysisMode !== "edit";
    if (selectedJudgeId && consulta) {
      var resposta = (data.respostas || []).filter(function (r) { return String(r.id) === selectedJudgeId; })[0];
      var matriz = resposta && resposta.matriz_comparacao;
      return matriz && matriz.length ? { matriz: matriz, criterios: criteriosDoRegistro(data, resposta), origem: "julgador", rotulo: resposta.nome_completo } : null;
    }
    if (consulta && selectedMeasure === "registrada") {
      var stored = analiseRegistrada(data), matrix = stored && stored.matriz_consolidada;
      return matrix && matrix.length ? { matriz: matrix, criterios: criteriosDoRegistro(data, stored), origem: "registrada", rotulo: stored.nome || "Análise registrada", registro: stored } : null;
    }
    var respostas = respostasDaAgregacao(data);
    if (!respostas.length || !respostasMesmoRecorte(data, respostas)) return null;
    var primeira = respostas[0], orig = selectedJudgeId ? "julgador" : "todos";
    var rotulo = selectedJudgeId ? primeira.nome_completo : MEDIDAS[selectedMeasure].rotulo;
    return { matriz: matrizAgregada(respostas, selectedMeasure), criterios: criteriosDoRegistro(data, primeira), origem: orig, rotulo: rotulo, respostas: respostas.length };
  }
  // Por que nao ha matriz: sem respostas, ou respostas de recortes distintos
  // (criterios diferentes nao formam uma matriz unica).
  function motivoSemMatriz(data) {
    if (selectedJudgeId && !respostasEnviadas(data).some(function (r) { return String(r.id) === selectedJudgeId; })) return "Este julgador não enviou uma resposta para este recorte.";
    var enviadas = respostasDaAgregacao(data);
    if (enviadas.length > 1 && !respostasMesmoRecorte(data, enviadas)) return "As respostas enviadas usam crit\u00e9rios de recortes diferentes e n\u00e3o formam uma matriz \u00fanica. Selecione um recorte de dimens\u00f5es ou um julgador.";
    return analysisMode === "edit" ? "Sem respostas inclu\u00eddas na an\u00e1lise." : "Sem respostas enviadas: ainda n\u00e3o h\u00e1 matriz.";
  }
  // A analise registrada so existe na consulta e depende do recorte exibido;
  // fora disso a medida volta a ser uma das medidas de tendencia central.
  function normalizarMedida(data) {
    if (selectedMeasure === "registrada" && analysisMode !== "edit" && analiseRegistrada(data)) return;
    if (!MEDIDAS[selectedMeasure]) selectedMeasure = "aritmetica";
  }
  function analiseHomologada(data) {
    return (data.analises || []).filter(function (item) { return item.id === data.analise_homologada_id || item.status === "homologada"; })[0] || null;
  }
  function julgadoresDoJulgamento(data) {
    var publico = participacaoPublica(data.ambiente), respostas = data.respostas || [];
    var porEmail = new Map(respostas.filter(function (r) { return !r.estatisticas?.exogeno; }).map(function (r) { return [r.email, r]; }));
    var indices = new Map(respostasEnviadas(data).map(function (r, i) { return [r.id, i]; }));
    var participantes = publico ? (data.inscritos || []) : (data.ambiente.convites || []);
    var lista = new Map(participantes.map(function (p) {
      var email = typeof p === "string" ? p : p.email;
      return [email, {email: email, nome: p.nome, instituicao: p.instituicao, inscritoEm: p.criado_em}];
    }));
    respostas.forEach(function (r) {
      if (r.estatisticas?.exogeno) return;
      if (!lista.has(r.email)) lista.set(r.email, {email: r.email});
    });
    respostas.filter(function (r) { return r.estatisticas?.exogeno; }).forEach(function (r) {
      lista.set(String(r.id), {email: r.email, resposta: r});
    });
    return Array.from(lista.values()).map(function (item) {
      var r = item.resposta || porEmail.get(item.email);
      item.resposta = r;
      item.nome = r?.nome_completo || item.nome;
      item.instituicao = r?.instituicao || item.instituicao;
      item.indice = indices.get(r?.id) ?? -1;
      item.situacao = !r ? (publico ? "Inscrito" : "Não iniciada")
        : r.status === "enviada" ? (publico ? "Enviado" : r.consistente ? "Consistente" : "Inconsistente")
        : publico ? ("Em preenchimento · " + (r.dimensoes_associadas || r.estatisticas?.julgamento_dimensoes?.resultado ? "Critérios" : "Dimensões"))
        : "Em preenchimento";
      if (r?.estatisticas?.exogeno) item.situacao = "Exógeno · " + r.estatisticas.exogeno.escopos.map(function (escopo) {
        return escopo === "dimensoes" ? "dimensões" : "critérios";
      }).join(" e ");
      return item;
    });
  }
  function renderJudges(data) {
    var vazio = '<td class="ami-cell-vazio"></td>';
    $("ami-analysis-judges").innerHTML = julgadoresDoJulgamento(data).map(function (julgador) {
      var r = julgador.resposta;
      var origem = r?.estatisticas?.exogeno;
      return '<tr' + (r ? '' : ' class="is-sem-resposta"') + '><td class="ami-stats-table__codigo">' + (r?.status === "enviada" ? '<strong>' + escapeHtml(codigoJulgador(r.id)) + '</strong>' : '\u2014') + '</td><td class="ami-stats-table__name"' + (origem ? ' title="' + escapeHtml("Origem: " + origem.origem_nome) + '"' : '') + '>' + escapeHtml(julgador.nome || "\u2014") + '</td><td class="ami-stats-table__name">' + escapeHtml(julgador.email) + '</td>' +
        '<td class="ami-stats-table__name">' + escapeHtml(julgador.instituicao || "\u2014") + '</td>' +
        '<td' + SicardAhpStatus.atributo(julgador.situacao) + '>' + escapeHtml(julgador.situacao) + '</td>' +
        (r && r.status === "enviada" ? '<td>' + fmtNumber(r.razao_consistencia) + '</td>' : vazio) +
        (r ? '<td>' + escapeHtml(deadlineLabel(r.iniciadoEm)) + '</td>' : vazio) +
        (r && r.enviadoEm ? '<td>' + escapeHtml(deadlineLabel(r.enviadoEm)) + '</td>' : vazio) + '</tr>';
    }).join("") || '<tr><td colspan="8" class="ami-empty">Nenhum colaborador registrado.</td></tr>';
    SLTAnalysisTable($("ami-analysis-judges").closest("table"), data.ambiente);
  }
  function abrirModalExogeno() {
    var modal = $("ami-exogenous-modal"), anterior = document.activeElement;
    modal.hidden = false;
    modal.classList.remove("is-hidden");
    $("ami-exogenous-close").focus();
    return new Promise(function (resolve) {
      function fechar(confirmado) {
        modal.hidden = true;
        modal.classList.add("is-hidden");
        modal.removeEventListener("keydown", teclado);
        modal.onclick = null;
        if (anterior && anterior.isConnected) anterior.focus();
        resolve(confirmado);
      }
      function teclado(event) {
        if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); fechar(false); }
        if (event.key === "Tab") {
          var focaveis = Array.from(modal.querySelectorAll('button:not(:disabled), select:not(:disabled), input:not(:disabled), [tabindex="0"]'))
            .filter(function (el) { return el.getClientRects().length; });
          var primeiro = focaveis[0], ultimo = focaveis[focaveis.length - 1];
          if (event.shiftKey && document.activeElement === primeiro) { event.preventDefault(); ultimo.focus(); }
          else if (!event.shiftKey && document.activeElement === ultimo) { event.preventDefault(); primeiro.focus(); }
        }
      }
      modal.addEventListener("keydown", teclado);
      modal.onclick = function (event) { if (event.target === modal) fechar(false); };
      $("ami-exogenous-close").onclick = $("ami-exogenous-cancel").onclick = function () { fechar(false); };
      $("ami-exogenous-confirm").onclick = function () { if (!this.disabled) fechar(true); };
    });
  }
  async function associarGruposExogenos(dados) {
    var host = $("ami-exogenous-comparison"), seletores = [];
    $("ami-exogenous-title").textContent = "Associar grupos de comparação";
    $("ami-exogenous-description").textContent = "Julgamento exógeno: " + dados.origem_nome +
      ". Informe o que cada grupo representa nesta análise. Esta associação não altera o julgamento de origem.";
    host.replaceChildren();
    dados.grupos.forEach(function (grupo) {
      var label = document.createElement("label");
      label.className = "c-form-group";
      var titulo = document.createElement("span");
      titulo.textContent = grupo.nome;
      var select = document.createElement("select");
      select.className = "c-form-control";
      select.add(new Option("Não utilizar este grupo", ""));
      dados.escopos.forEach(function (escopo) {
        select.add(new Option(escopo === "dimensoes" ? "Dimensões do julgamento atual" : "Critérios do julgamento atual", escopo));
      });
      var itens = document.createElement("small");
      itens.textContent = grupo.itens.join("; ");
      label.append(titulo, select, itens);
      host.appendChild(label);
      seletores.push({grupo: grupo.id, select: select});
      select.onchange = atualizar;
    });
    function atualizar() {
      var escolhidos = seletores.map(function (s) { return s.select.value; }).filter(Boolean);
      var duplicado = new Set(escolhidos).size !== escolhidos.length;
      $("ami-exogenous-confirm").disabled = !escolhidos.length || duplicado;
      $("ami-exogenous-conclusion").textContent = duplicado
        ? "Associe apenas um grupo exógeno a cada escopo."
        : "Cada grupo pode representar dimensões OU critérios. Selecione a associação antes de comparar.";
    }
    $("ami-exogenous-confirm").textContent = "Comparar grupos";
    atualizar();
    if (!(await abrirModalExogeno())) return null;
    var associacao = {};
    seletores.forEach(function (s) { if (s.select.value) associacao[s.select.value] = s.grupo; });
    return associacao;
  }
  function confirmarComparacaoExogena(previa) {
    var comparacao = previa.comparacao, host = $("ami-exogenous-comparison");
    $("ami-exogenous-title").textContent = "Comparação dos julgamentos";
    $("ami-exogenous-description").textContent = "Julgamento atual: " + comparacao.atual_nome +
      ". Julgamento exógeno: " + comparacao.exogeno_nome + ". A ordem das linhas não altera a correspondência.";
    host.replaceChildren();
    ["dimensoes", "criterios"].forEach(function (escopo) {
      var dados = comparacao[escopo], titulo = escopo === "dimensoes" ? "dimensões" : "critérios";
      var secao = document.createElement("section");
      secao.className = "standard-table-section";
      secao.innerHTML = '<h3 class="ami-table-label">Tabela de comparação de ' + titulo + '</h3>' +
        '<div class="hier-table-shell ami-table-shell" tabindex="0" role="region" aria-label="Comparação de ' + titulo + '">' +
        '<table class="admin-table hier-register-table"><thead><tr><th scope="col">Julgamento atual</th>' +
        '<th scope="col">Julgamento exógeno</th></tr></thead><tbody>' +
        dados.linhas.map(function (linha) {
          return "<tr><td>" + escapeHtml(linha.atual || "—") + "</td><td>" +
            escapeHtml(linha.exogeno || "—") + "</td></tr>";
        }).join("") + '</tbody></table></div><p class="ami-modal-description"></p>';
      secao.querySelector("p").textContent = "Conclusão — " + titulo + ": " + dados.conclusao;
      host.appendChild(secao);
    });
    $("ami-exogenous-conclusion").textContent = previa.confirmacao
      ? "Deseja incluir os índices de importância de " + previa.quantidade +
        " julgador(es)? Somente os escopos compatíveis serão utilizados; a origem constará no PDF."
      : (previa.correspondencia.dimensoes || previa.correspondencia.criterios
        ? "Há escopo compatível, mas nenhuma nova resposta disponível para inclusão. Nenhum índice será adicionado."
        : "Julgamentos incompatíveis para inclusão: nenhum escopo admite a transferência dos índices.");
    $("ami-exogenous-confirm").disabled = !previa.confirmacao;
    $("ami-exogenous-confirm").textContent = "Incluir julgadores";
    var confirmacao = abrirModalExogeno();
    host.querySelectorAll("table").forEach(function (table) { SLTAnalysisTable(table, {nome: comparacao.atual_nome}); });
    return confirmacao;
  }
  function renderExogenousControls() {
    var select = $("ami-exogenous-source"), enabled = $("ami-exogenous-enabled");
    if (!select) return;
    var ambienteId = analysisSource.ambiente.id;
    if (select.dataset.ambiente !== ambienteId) {
      select.dataset.ambiente = ambienteId;
      enabled.checked = false;
      select.replaceChildren(new Option("Selecione um julgamento", ""));
      (modo === "julgamentos" ? respostasCentral : julgamentos).filter(function (j) { return j.id !== ambienteId; }).forEach(function (j) {
        select.add(new Option(j.nome || j.id, j.id));
      });
    }
    enabled.onchange = function () { select.disabled = !enabled.checked || analysisMode !== "edit"; };
    select.onchange = async function () {
      if (!select.value || analysisSaving || analysisMode !== "edit") return;
      var origemId = select.value, feedback = $("ami-exogenous-feedback"), incluido = false;
      var url = ambientesSourceUrl + "/" + encodeURIComponent(ambienteId) + "/julgadores-exogenos";
      analysisSaving = true;
      syncAnalysisMode();
      feedback.textContent = "Carregando os grupos de comparação do julgamento exógeno…";
      try {
        var grupos = await api(url, {method: "POST", body: JSON.stringify({origem_id: origemId, consultar_grupos: true})});
        if (analysisSource.ambiente.id !== ambienteId) return;
        var associacao = await associarGruposExogenos(grupos);
        if (!associacao) {
          feedback.textContent = "Associação cancelada; nenhum índice foi adicionado.";
          return;
        }
        feedback.textContent = "Comparando os grupos associados a dimensões e critérios…";
        var previa = await api(url, {method: "POST", body: JSON.stringify({origem_id: origemId, associacao: associacao})});
        if (analysisSource.ambiente.id !== ambienteId) return;
        var compatibilidade = "Dimensões: " + (!associacao.dimensoes ? "não associadas" : previa.correspondencia.dimensoes ? "100%" : "incompatíveis") +
          "; critérios: " + (!associacao.criterios ? "não associados" : previa.correspondencia.criterios ? "100%" : "incompatíveis") + ".";
        feedback.textContent = compatibilidade;
        if (!(await confirmarComparacaoExogena(previa))) {
          feedback.textContent += " Inclusão cancelada; nenhum índice foi adicionado.";
          return;
        }
        await api(url, {method: "POST", body: JSON.stringify({origem_id: origemId, associacao: associacao, confirmacao: previa.confirmacao})});
        incluido = true;
        var data = await api(ambientesSourceUrl + "/" + encodeURIComponent(ambienteId) + "/espaco-analitico");
        if (analysisSource.ambiente.id !== ambienteId) return;
        analysisWorkspace = null;
        renderAnalysisWorkspace(data, analysisScope);
        feedback.textContent = previa.quantidade + " julgador(es) exógeno(s) incluído(s). JE identifica a origem externa; confira os escopos nas tabelas.";
      } catch (erro) {
        feedback.textContent = (incluido ? "Inclusão gravada, mas a tela não foi atualizada. Recarregue antes de continuar. " : "Inclusão não realizada. ") + erro.message;
        ProcessFeedback.erro({title: incluido ? "Atualização pendente" : "Falha na inclusão", message: feedback.textContent});
      } finally {
        analysisSaving = false;
        select.value = "";
        syncAnalysisMode();
        if (select.getClientRects().length) select.focus();
      }
    };
  }
  function renderResponsesForConsolidation(data) {
    renderTabelaDeRespostas("ami-analysis-responses", data);
    if ($("ami-global-responses")) renderTabelaDeRespostas("ami-global-responses", data);
  }
  // A selecao de julgadores e a mesma da subsecao 2.5 (analysisResponseIds): as duas tabelas a refletem.
  function renderTabelaDeRespostas(corpoId, data) {
    if (analysisSource.ambiente.modo_comparacao === "duas_etapas") data = analysisSource;
    var vazio = '<td class="ami-cell-vazio"></td>';
    $(corpoId).innerHTML = julgadoresDoJulgamento(data).map(function (julgador) {
      var r = julgador.resposta, enviada = r && r.status === "enviada";
      return '<tr' + (enviada ? '' : ' class="is-sem-resposta"') + '><td><input type="checkbox" ' + (enviada ? 'data-analysis-response="' + escapeHtml(r.id) + '" ' + (analysisResponseIds.has(String(r.id)) ? 'checked' : '') + (analysisMode !== 'edit' ? ' disabled' : '') :       'disabled title="Sem resposta enviada"') + ' aria-label="Incluir resposta de ' + escapeHtml(julgador.nome || "colaborador") + '"></td>' +
        '<td class="ami-stats-table__codigo">' + (enviada ? '<strong>' + escapeHtml(codigoJulgador(r.id)) + '</strong>' : '\u2014') + '</td>' +
        '<td class="ami-stats-table__name">' + escapeHtml(julgador.nome || "\u2014") + '</td>' +
        '<td class="ami-stats-table__name">' + escapeHtml(julgador.email) + '</td>' +
        '<td class="ami-stats-table__name">' + escapeHtml(julgador.instituicao || "\u2014") + '</td><td' +
        SicardAhpStatus.atributo(julgador.situacao) + '>' + escapeHtml(julgador.situacao) + '</td>' +
        (enviada ? '<td>' + fmtNumber(r.razao_consistencia) + '</td>' : vazio) +
        (r ? '<td>' + escapeHtml(deadlineLabel(r.iniciadoEm)) + '</td>' : vazio) +
        (enviada ? '<td>' + escapeHtml(deadlineLabel(r.enviadoEm)) + '</td>' : vazio) + '</tr>';
    }).join("") || '<tr><td colspan="9" class="ami-empty">Nenhum colaborador registrado.</td></tr>';
    SLTAnalysisTable($(corpoId).closest("table"), data.ambiente);
  }
  function renderMeasureSelector(data) {
    // A medida fica sempre disponivel: com um julgador selecionado ela incide
    // so sobre a resposta dele, e o resultado e a matriz desse julgador.
    var seletor = $("ami-analysis-measure"), registrada = analysisMode === "edit" ? null : analiseRegistrada(data);
    var medidas = '<option value="aritmetica">M\u00e9dia aritm\u00e9tica</option><option value="geometrica">M\u00e9dia geom\u00e9trica</option><option value="mediana">Mediana</option><option value="moda">Moda</option>';
    seletor.innerHTML = (registrada ? '<option value="registrada">An\u00e1lise registrada \u2014 ' + escapeHtml(registrada.nome || registrada.codigo || "sem nome") + '</option>' : '') + medidas;
    seletor.value = selectedMeasure;
    var seletorGlobal = $("ami-linked-measure");
    if (seletorGlobal) {
      seletorGlobal.innerHTML = medidas;
      seletorGlobal.value = MEDIDAS[selectedMeasure] ? selectedMeasure : "aritmetica";
      if (!seletorGlobal.dataset.bound) {
        seletorGlobal.dataset.bound = "1";
        seletorGlobal.addEventListener("change", function () { selectedMeasure = seletorGlobal.value; renderFioDerivado(analysisWorkspace); });
      }
    }
    $("ami-analysis-moda-hint").hidden = selectedMeasure !== "moda";
    $("ami-analysis-consolidation-measure").textContent = seletor.selectedOptions[0].textContent;
    if (!seletor.dataset.bound) {
      seletor.dataset.bound = "1";
      seletor.addEventListener("change", function () { selectedMeasure = seletor.value; renderFioDerivado(analysisWorkspace); });
    }
  }
  function renderConsolidatedMatrix(data, foco, calculadas, host, hint, tituloFixo) {
    var criterios = (foco ? foco.criterios : data.ambiente.criterios || []).map(criterionName);
    hint.innerHTML = !foco
      ? escapeHtml(motivoSemMatriz(data))
      : foco.origem === "julgador"
        ? 'Matriz do julgador <strong>' + escapeHtml(foco.rotulo) + '</strong>, selecionado na se\u00e7\u00e3o de \u00edndices por par, exatamente como ele a preencheu: a medida de tend\u00eancia central incide sobre uma \u00fanica resposta e devolve os pr\u00f3prios \u00edndices atribu\u00eddos. Cada c\u00e9lula responde: quantas vezes o crit\u00e9rio da linha importa mais que o da coluna. Escolha "Todos os julgadores" para agregar as respostas pela medida.'
        : foco.origem === "registrada"
          ? 'Matriz da an\u00e1lise registrada <strong>' + escapeHtml(foco.rotulo) + '</strong>. Para recalcular com todas as respostas enviadas, escolha uma medida de tend\u00eancia central.'
          : analysisMode !== "edit"
            ? 'Agrega\u00e7\u00e3o das <strong>' + foco.respostas + '</strong> respostas enviadas, par a par, pela <strong>' + escapeHtml(foco.rotulo) + '</strong> dos \u00edndices. C\u00e1lculo de consulta, sem exclus\u00e3o de respostas inconsistentes e sem grava\u00e7\u00e3o; a an\u00e1lise registrada est\u00e1 na subse\u00e7\u00e3o 6.'
            : 'Agrega\u00e7\u00e3o dos julgamentos dos julgadores selecionados, par a par, pela <strong>' + escapeHtml(foco.rotulo) + '</strong> dos \u00edndices.' +
              ' Pr\u00e9via das respostas selecionadas na subse\u00e7\u00e3o 5. O resultado homologado est\u00e1 identificado na subse\u00e7\u00e3o 6.';
    if (!foco) { host.replaceChildren(); return; }
    var titulo = tituloFixo || (data.dimensao ? "Matriz da dimensão " + data.dimensao : data.rotuloRecorte
      ? "Matriz de comparação pareada · " + data.rotuloRecorte : "Matriz de comparação pareada do julgamento");
    host.innerHTML = consistencyMetricsHtml(data, foco, calculadas) + tableLabelHtml(titulo) + '<div class="matriz-table-wrap"><table class="admin-table ami-stats-table ami-matrix" data-table-sort="off"><thead><tr><th>Crit\u00e9rio</th>' +
      criterios.map(function (nome) { return '<th>' + escapeHtml(nome) + '</th>'; }).join("") + '</tr></thead><tbody>' +
      foco.matriz.map(function (linha, i) {
        return '<tr><td class="ami-stats-table__name">' + escapeHtml(criterios[i]) + '</td>' +
          linha.map(function (valor, j) { return '<td' + (i === j ? ' class="is-diagonal"' : '') + ' title="' + escapeHtml(criterios[i] + " \u00d7 " + criterios[j]) + '">' + fmtNumber(valor) + '</td>'; }).join("") + '</tr>';
      }).join("") + '</tbody></table></div>';
    var tabela = host.querySelector("table");
    tabela.dataset.tableTitle = titulo;
    if (data.rotuloRecorte) tabela.dataset.produtoExportacao = "Matriz de comparação pareada " + data.rotuloRecorte;
    SLTAnalysisTable(tabela, data.ambiente);
  }
  function metricasArmazenadas(registro) {
    var chaves = ["lambda_max", "indice_consistencia", "indice_aleatorio", "razao_consistencia"];
    if (!registro || chaves.some(function (chave) { return registro[chave] == null; })) return null;
    return { lambdaMax: registro.lambda_max, ic: registro.indice_consistencia, ri: registro.indice_aleatorio, rc: registro.razao_consistencia };
  }
  function consistencyMetricsHtml(data, foco, calculadas) {
    var armazenadas = metricasArmazenadas(foco.registro);
    if (foco.origem === "registrada" && !armazenadas) {
      return '<p class="ami-subsection-hint">Métricas não registradas para esta análise.</p>';
    }
    var resultado = armazenadas || calculadas;
    var limite = foco.registro?.rc_maximo ?? (Number($("ami-analysis-rc").value) || 0.1);
    var superficie = Boolean(data.ambiente.superficie_id);
    if (superficie) limite = Math.min(limite, 0.1);
    var aprovado = superficie ? resultado.rc <= limite : resultado.rc < limite, n = foco.matriz.length;
    // λmax e IC são outra escala da mesma medida (IC = RC × IA; λmax = n + IC × (n − 1)): seguem a RC,
    // com o limite equivalente ao da RC informado na nota.
    var situacaoRc = aprovado ? "ok" : "nok", limiteIc = limite * resultado.ri, seloRc = aprovado ? "dentro do limite" : "acima do limite";
    var cartas = [
      {
        rotulo: "Autovalor principal", sigla: "λmax", valor: fmtNumber(resultado.lambdaMax), situacao: situacaoRc, selo: seloRc,
        nota: "ideal para " + n + " crit\u00e9rios: " + fmtNumber(n) + " \u00b7 limite equivalente ao da RC: " + fmtNumber(n + limiteIc * Math.max(0, n - 1))
      },
      {
        rotulo: "Índice de consistência", sigla: "IC", valor: fmtNumber(resultado.ic), situacao: situacaoRc, selo: seloRc,
        nota: "ideal: 0 \u00b7 limite equivalente ao da RC: " + fmtNumber(limiteIc)
      },
      {
        rotulo: "Índice aleatório", sigla: "IA", valor: fmtNumber(resultado.ri), situacao: "neutro", selo: "refer\u00eancia",
        nota: "r\u00e9gua fixa para " + n + " crit\u00e9rios"
      },
      {
        rotulo: "Razão de consistência", sigla: "RC", valor: fmtNumber(resultado.rc), situacao: situacaoRc, selo: seloRc,
        nota: "limite adotado: " + fmtNumber(limite)
      }
    ];
    var icones = { ok: "fa-circle-check", atencao: "fa-triangle-exclamation", nok: "fa-circle-xmark", neutro: "fa-circle-info" };
    return '<div class="ami-metric-grid ami-metric-grid--compact" role="group" aria-label="Métricas de consistência da matriz">' + cartas.map(function (carta) {
      var descricao = carta.rotulo + ' (' + carta.sigla + ') · ' + carta.selo + ' · ' + carta.nota;
      return '<div class="ami-metric-card is-' + carta.situacao + '" role="group" aria-label="' + escapeHtml(descricao) + '" title="' + escapeHtml(descricao) + '">' +
        '<span class="ami-metric-card__label" aria-hidden="true"><i class="fa-solid ' + icones[carta.situacao] + '"></i> ' + carta.rotulo + ' <span class="ami-metric-card__sigla">(' + carta.sigla + ')</span></span>' +
        '<div class="ami-metric-card__result"><strong class="ami-metric-card__value">' + carta.valor + '</strong></div></div>';
    }).join("") + '</div>';
  }
  function renderWeights(data, foco, calculadas, host, hint, prefixo, opc) {
    opc = opc || {};
    var sigla = opc.sigla || "CT", item = opc.item || "crit\u00e9rio";
    var armazenados = foco?.registro?.pesos_consolidados;
    var pesos = armazenados?.length ? armazenados : calculadas?.pesos || [];
    var criterios = (foco ? foco.criterios : data.ambiente.criterios || []).map(criterionName);
    hint.innerHTML = !foco ? escapeHtml(motivoSemMatriz(data)) : foco.origem === "julgador"
      ? 'Pesos derivados da matriz de <strong>' + escapeHtml(foco.rotulo) + '</strong>, sem agrega\u00e7\u00e3o \u2014 \u00e9 o julgamento de uma pessoa s\u00f3.'
      : foco.origem === "registrada"
        ? 'Pesos gravados na an\u00e1lise registrada <strong>' + escapeHtml(foco.rotulo) + '</strong>.'
        : analysisMode !== "edit"
          ? 'Pesos calculados a partir da matriz agregada de todas as respostas enviadas, pela <strong>' + escapeHtml(foco.rotulo) + '</strong> dos \u00edndices.'
          : 'Pesos consolidados a partir dos \u00edndices dos julgadores selecionados, agregados pela <strong>' + escapeHtml(foco.rotulo) + '</strong>.';
    if (pesos.length) hint.innerHTML += ' Cada ' + item + ' tem um c\u00f3digo (' + sigla + '1, ' + sigla + '2\u2026), usado tamb\u00e9m na rosca ao lado; clicar numa linha ou numa fatia seleciona o ' + item + ' nos dois lados.';
    if (opc.pesoDimensao != null && pesos.length) hint.innerHTML += ' <strong>Peso bruto:</strong> compara os crit\u00e9rios s\u00f3 dentro desta dimens\u00e3o (soma 1). <strong>Peso ponderado:</strong> peso bruto \u00d7 peso da dimens\u00e3o (' + fmtNumber(opc.pesoDimensao) + '), comparando este crit\u00e9rio com todos os crit\u00e9rios de todas as dimens\u00f5es (a soma desta dimens\u00e3o \u00e9 ' + fmtNumber(opc.pesoDimensao) + '; a da matriz inteira \u00e9 1).';
    var tabela = host.querySelector("table"), grafico = host.querySelector(".ami-analysis-chart");
    var recorte = data.dimensao ? " da dimensão " + data.dimensao : data.rotuloRecorte ? " · " + data.rotuloRecorte : "";
    var tituloTabela = opc.tituloTabela || ((data.dimensao ? "Tabela de pesos" : "Tabela dos pesos de cada critério") + recorte);
    var tituloGrafico = opc.tituloGrafico || ((data.dimensao ? "Gráfico de pesos" : "Participação de cada critério nos pesos") + recorte);
    var comPonderado = opc.pesoDimensao != null;
    tabela.dataset.tableTitle = tituloTabela;
    tabela.dataset.produtoExportacao = data.rotuloRecorte ? "Pesos dos critérios " + data.rotuloRecorte : "";
    tabela.tHead.innerHTML = '<tr><th>C\u00f3digo</th><th>' + (opc.item ? "Dimens\u00e3o" : "Crit\u00e9rio") + '</th>' +
      (opc.item ? '<th>Peso da dimens\u00e3o</th>' : comPonderado ? '<th title="Peso do crit\u00e9rio dentro da dimens\u00e3o (soma 1 na dimens\u00e3o)">Peso bruto</th><th data-col-grupo="ponderado" title="Peso bruto \u00d7 peso da dimens\u00e3o (soma 1 na matriz inteira)">Peso ponderado</th>' : '<th>Peso</th>') + '</tr>';
    tabela.tBodies[0].innerHTML = criterios.map(function (nome, indice) {
      var peso = pesos.length ? Number(pesos[indice]) : null;
      var chave = (prefixo || "") + indice;
      var attrLinha = comPonderado ? "" : ' data-criterio="' + chave + '"', attrBruto = comPonderado ? ' data-criterio="' + chave + ':b"' : "";
      return '<tr' + attrLinha + '><td class="ami-stats-table__codigo"' + attrBruto + '><strong>' + sigla + (indice + 1) + '</strong></td><td class="ami-stats-table__name"' + attrBruto + ' title="' + escapeHtml(nome) + '">' + escapeHtml(nome) + '</td><td' + attrBruto + '><strong>' + (peso != null ? fmtNumber(peso) : "\u2014") + '</strong></td>' +
        (comPonderado ? '<td data-col-grupo="ponderado" data-criterio="' + chave + ':p"><strong>' + (peso != null ? fmtNumber(peso * opc.pesoDimensao) : "\u2014") + '</strong></td>' : '') + '</tr>';
    }).join("") || '<tr><td colspan="' + (comPonderado ? 4 : 3) + '" class="ami-empty">Sem respostas enviadas.</td></tr>';
    var corGrafico = !pesos.length ? '<p class="ami-empty">Sem respostas enviadas.</p>'
      : opc.pesoDimensao != null ? roscaDupla(criterios, pesos, opc.pesoDimensao, prefixo || "", tituloGrafico)
      : weightsDonut(criterios, pesos, prefixo || "", tituloGrafico, sigla);
    grafico.innerHTML = '<div class="ami-chart-stack"><p class="ami-table-label ami-chart-label">' + escapeHtml(tituloGrafico) + '</p>' +
      '<div class="ami-chart-card">' + corGrafico + '</div>' +
      (opc.pesoDimensao != null && pesos.length ? '<p class="ami-subsection-hint ami-chart-nota"><strong>Outros:</strong> parcela da matriz que pertence aos crit\u00e9rios das demais dimens\u00f5es (' + fmtNumber(1 - opc.pesoDimensao) + '). No anel ponderado, o c\u00edrculo completo \u00e9 1 (100%) e os crit\u00e9rios desta dimens\u00e3o ocupam apenas o peso dela (' + fmtNumber(opc.pesoDimensao) + ').</p>' : '') + '</div>';
    addTableLabel(tabela, tituloTabela);
    SLTAnalysisTable(tabela, data.ambiente);
    if (comPonderado) alternadorPesoDimensao(tabela, opc);
    espelharRotuloDaTabela(tabela.parentElement, grafico.querySelector(".ami-chart-label"));
    ligarSelecaoCruzada(host, "criterio");
  }
  // Seletor, na barra de filtros da tabela de cada dimensao, que mostra ou oculta a coluna dos pesos
  // ponderados, isto e, o peso do criterio multiplicado pelo peso da dimensao.
  var pesoDimensaoLigado = {};
  function alternadorPesoDimensao(tabela, opc) {
    var barra = tabela.closest(".ami-filtered-table")?.querySelector(".admin-filter-bar");
    if (!barra) return;
    var rotulo = document.createElement("label"), caixa = document.createElement("input");
    rotulo.className = "ami-peso-dimensao";
    caixa.type = "checkbox";
    rotulo.title = "Mostra a coluna de pesos ponderados: peso do critério × peso da dimensão";
    function aplicar() {
      pesoDimensaoLigado[opc.chaveDimensao] = caixa.checked;
      tabela.classList.toggle("ami-oculta-ponderado", !caixa.checked);
      if (window.SLTTableFit) window.SLTTableFit();
    }
    caixa.checked = pesoDimensaoLigado[opc.chaveDimensao] !== false;
    caixa.addEventListener("change", aplicar);
    rotulo.append(caixa, document.createTextNode(" Peso da dimens\u00e3o: "));
    var valor = document.createElement("strong");
    valor.textContent = (opc.pesoDimensao * 100).toLocaleString("pt-BR", { maximumFractionDigits: 2 }) + "%";
    rotulo.append(valor);
    barra.appendChild(rotulo);
    aplicar();
  }
  // Rosca dupla: o anel interno traz o peso de cada dimensao e o externo, o peso global de cada critério
  // (peso do critério × peso da dimensão), cada um com sua rampa de cores e a sua legenda.
  function roscaDupla(criterios, pesos, pesoDimensao, prefixo, titulo) {
    var total = pesos.reduce(function (soma, valor) { return soma + Number(valor); }, 0) || 1;
    var n = criterios.length;
    // Cada criterio tem um matiz proprio (mesmo nas duas roscas); o anel interno e um pouco mais escuro, para manter tons parecidos.
    var matizes = [212, 28, 150, 340, 265, 48, 188, 10];
    function rampa(anel, i) { return "hsl(" + matizes[i % matizes.length] + " " + (anel === "b" ? "55% 40%" : "58% 52%") + ")"; }
    var internos = criterios.map(function (nome, i) {
      return { chave: prefixo + i + ":b", codigo: "CT" + (i + 1), nome: nome, valor: Number(pesos[i]) / total, cor: rampa("b", i) };
    });
    var externos = criterios.map(function (nome, i) {
      return { chave: prefixo + i + ":p", codigo: "CT" + (i + 1), nome: nome, valor: Number(pesos[i]) / total * pesoDimensao, cor: rampa("p", i) };
    });
    var totalExterno = 1;
    // O anel ponderado usa a matriz inteira como 100%: so os criterios desta dimensao ficam coloridos e o restante fica cinza.
    function anel(itens, raio, total, comResto) {
      var inicio = 0;
      var fatias = itens.map(function (item) {
        var parte = item.valor / total * 100, rotulo = item.codigo + " \u00b7 " + item.nome + " \u2014 " + parte.toFixed(1) + "%";
        var fatia = '<circle class="ami-donut-chart__slice" data-criterio="' + item.chave + '" cx="50" cy="50" r="' + raio + '" pathLength="100" style="stroke:' + item.cor + '" stroke-dasharray="' + parte.toFixed(3) + " " + (100 - parte).toFixed(3) + '" stroke-dashoffset="' + (-inicio).toFixed(3) + '" transform="rotate(-90 50 50)" role="button" tabindex="0" aria-label="' + escapeHtml(rotulo) + '"><title>' + escapeHtml(rotulo) + '</title></circle>';
        inicio += parte; return fatia;
      }).join("");
      if (comResto && inicio < 99.999) {
        var resto = 100 - inicio, rotuloResto = "Demais crit\u00e9rios da matriz \u2014 " + resto.toFixed(1) + "%";
        fatias += '<circle class="ami-donut-chart__slice ami-donut-chart__slice--resto" cx="50" cy="50" r="' + raio + '" pathLength="100" style="stroke:#d3dbe2;pointer-events:none" stroke-dasharray="' + resto.toFixed(3) + " " + (100 - resto).toFixed(3) + '" stroke-dashoffset="' + (-inicio).toFixed(3) + '" transform="rotate(-90 50 50)"><title>' + rotuloResto + '</title></circle>';
      }
      return fatias;
    }
    function legenda(itens, total, cabecalho, resto) {
      var linhas = itens.map(function (item) {
        return '<li data-criterio="' + item.chave + '" role="button" tabindex="0" title="' + escapeHtml(item.codigo + " \u00b7 " + item.nome) + '"><span class="ami-donut-chart__swatch" style="background:' + item.cor + '"></span><span>' + item.codigo + '</span><strong>' + (item.valor / total * 100).toFixed(1) + '%</strong></li>';
      }).join("");
      if (resto) linhas += '<li title="Demais crit\u00e9rios da matriz"><span class="ami-donut-chart__swatch" style="background:#d3dbe2"></span><span>Outros</span><strong>' + (100 - itens.reduce(function (s, it) { return s + it.valor; }, 0) / total * 100).toFixed(1) + '%</strong></li>';
      return '<div class="ami-donut-chart__coluna"><strong>' + cabecalho + '</strong><ul>' + linhas + '</ul></div>';
    }
    return '<figure class="ami-donut-chart ami-donut-chart--dupla" data-selecionavel aria-label="' + escapeHtml(titulo) + '"><div class="ami-donut-chart__plot"><svg viewBox="0 0 100 100" aria-hidden="false">' +
      anel(externos, 43, totalExterno, true) + anel(internos, 27, 1) + '</svg><span><strong>' + n + '</strong>' + (n === 1 ? 'crit\u00e9rio' : 'crit\u00e9rios') + '</span></div>' +
      '<figcaption>' + legenda(internos, 1, "Peso bruto") + legenda(externos, 1, "Peso ponderado", true) + '</figcaption></figure>';
  }
  // Os pesos somam 100%, entao cabem numa rosca: cada fatia e um criterio,
  // identificado pelo codigo CT da tabela ao lado. A rosca e um SVG para que cada
  // fatia possa ser realcada e clicada.
  function weightsDonut(criterios, pesos, prefixo, titulo, sigla) {
    sigla = sigla || "CT";
    var total = pesos.reduce(function (soma, peso) { return soma + Number(peso); }, 0) || 1, inicio = 0;
    var cores = criterios.map(function (nome, indice) { return indice < 8 ? "var(--ami-chart-" + (indice + 1) + ")" : "hsl(" + ((indice * 47) % 360) + " 55% 45%)"; });
    var fatias = pesos.map(function (peso, indice) {
      var parte = Number(peso) / total * 100, rotulo = sigla + (indice + 1) + " \u00b7 " + criterios[indice] + " \u2014 " + parte.toFixed(1) + "%";
      var fatia = '<circle class="ami-donut-chart__slice" data-criterio="' + prefixo + indice + '" cx="50" cy="50" r="36" pathLength="100" style="stroke:' + cores[indice] + '" stroke-dasharray="' + parte.toFixed(3) + " " + (100 - parte).toFixed(3) + '" stroke-dashoffset="' + (-inicio).toFixed(3) + '" transform="rotate(-90 50 50)" role="button" tabindex="0" aria-label="' + escapeHtml(rotulo) + '"><title>' + escapeHtml(rotulo) + '</title></circle>';
      inicio += parte; return fatia;
    }).join("");
    var legenda = criterios.map(function (nome, indice) {
      return '<li data-criterio="' + prefixo + indice + '" role="button" tabindex="0" title="' + escapeHtml(sigla + (indice + 1) + " \u00b7 " + nome) + '"><span class="ami-donut-chart__swatch" style="background:' + cores[indice] + '"></span><span>' + sigla + (indice + 1) + '</span><strong>' + (Number(pesos[indice]) / total * 100).toFixed(1) + '%</strong></li>';
    }).join("");
    return '<figure class="ami-donut-chart" data-selecionavel aria-label="' + escapeHtml(titulo) + '"><div class="ami-donut-chart__plot"><svg viewBox="0 0 100 100" aria-hidden="false">' + fatias + '</svg><span><strong>100%</strong>' + criterios.length + (sigla === "DM" ? (criterios.length === 1 ? ' dimensão' : ' dimensões') : criterios.length === 1 ? ' critério' : ' critérios') + '</span></div><figcaption><ul>' + legenda + '</ul></figcaption></figure>';
  }
  // Tudo que deriva da matriz acompanha a selecao do julgador e da medida.
  function syncAnalysisCalculate() {
    var respostas = analysisMode === "edit" && analysisWorkspace ? respostasDaAgregacao(analysisWorkspace) : [];
    var mesmoRecorte = respostasMesmoRecorte(analysisWorkspace, respostas);
    var selecioneDimensao = exigeRecorteParaConsolidar(analysisWorkspace);
    $("ami-analysis-calculate").disabled = analysisMode !== "edit" || analysisSaving || !respostas.length || !mesmoRecorte || selecioneDimensao;
    var message = "Para consolidar, selecione um recorte de dimensões e inclua as respostas desejadas.";
    if (analysisMode === "edit" && (!mesmoRecorte || selecioneDimensao)) $("ami-analysis-feedback").textContent = message;
    else if ($("ami-analysis-feedback").textContent === message) $("ami-analysis-feedback").textContent = "";
  }
  function syncAnalysisMode() {
    var readonly = analysisMode !== "edit";
    $("ami-analysis-workspace").dataset.mode = analysisMode;
    ["ami-analysis-name", "ami-analysis-rc", "ami-analysis-exclude-inconsistent"].forEach(function(id){$(id).disabled = readonly || analysisSaving;});
    // A medida de tendencia central e so de leitura: na consulta nada e gravado,
    // entao ela segue liberada para recalcular a matriz, as metricas e os pesos.
    $("ami-analysis-measure").disabled = analysisSaving;
    $("ami-analysis-mode").textContent = readonly ? "Visualização somente leitura — dados registrados." : "Edição das respostas colaborativas — configure a análise e salve as alterações.";
    $("ami-analysis-consolidations").querySelectorAll('[data-homologate-analysis]').forEach(function(button){
      var item=(analysisWorkspace.analises||[]).find(function(a){return a.id===button.dataset.homologateAnalysis;});
      button.disabled=readonly || analysisSaving || !item || !item.consistente;
    });
    $("ami-global-fields").disabled = readonly || analysisSaving;
    $("ami-linked-analysis-fields").disabled = readonly || analysisSaving || !analysisSource?.respostas?.some(function (r) { return r.status === "enviada"; });
    if ($("ami-exogenous-fields")) {
      $("ami-exogenous-fields").disabled = readonly || analysisSaving;
      $("ami-exogenous-source").disabled = readonly || analysisSaving || !$("ami-exogenous-enabled").checked;
    }
    var homologarPesos = $("ami-global-results").querySelector("[data-homologate-analysis]");
    if (homologarPesos) homologarPesos.disabled = readonly || analysisSaving;
    syncRelatorioButtons();
    $("ami-global-results").querySelectorAll("table").forEach(function (tabelaPesos) {
      if (tabelaPesos.analysisControls) tabelaPesos.analysisControls.draw();
    });
    syncAnalysisCalculate();
  }
  function montarDadosDimensoes(data) {
    var d = data.dimensoes;
    if (!d || (d.dimensoes || []).length < 2 || !(d.respostas || []).length) return null;
    var criterios = d.dimensoes.map(function (nome) { return { criterio: nome }; });
    return {
      dimensoes: d.dimensoes,
      ambiente: Object.assign({}, data.ambiente, { criterios: criterios, n_criterios: criterios.length, superficie_id: null }),
      respostas: d.respostas.map(function (r) { return Object.assign({}, r, { status: "enviada", consistente: true }); }),
      estatisticas: d.estatisticas, analises: []
    };
  }
  // Matriz das dimensoes em foco: segue o julgador, a selecao de respostas e a medida de tendencia central.
  function focoDimensoes() {
    if (!analysisDims) return null;
    var ids = analysisMode === "edit" ? analysisResponseIds : new Set(analysisDims.respostas.map(function (r) { return String(r.id); }));
    if (selectedJudgeId) ids = new Set([selectedJudgeId]);
    var respostas = analysisDims.respostas.filter(function (r) { return ids.has(String(r.id)); });
    if (!respostas.length) return null;
    var medida = MEDIDAS[selectedMeasure] ? selectedMeasure : "aritmetica";
    return { matriz: matrizAgregada(respostas, medida), criterios: analysisDims.ambiente.criterios, origem: selectedJudgeId ? "julgador" : "todos",
      rotulo: selectedJudgeId ? respostas[0].nome_completo : MEDIDAS[medida].rotulo, respostas: respostas.length };
  }
  function renderDimensoes() {
    var temDim = Boolean(analysisDims);
    ["ami-dim-matrix-title", "ami-dim-matrix-hint", "ami-dim-matrix", "ami-criteria-matrix-title", "ami-dim-weights-title", "ami-dim-weights-hint", "ami-dim-weights-body", "ami-criteria-weights-title"].forEach(function (id) { $(id).hidden = !temDim; });
    if (!temDim) return null;
    var foco = focoDimensoes(), calculo = foco && analisarMatriz(foco.matriz);
    renderConsolidatedMatrix(analysisDims, foco, calculo, $("ami-dim-matrix"), $("ami-dim-matrix-hint"), "Matriz de comparação pareada das dimensões");
    var pesos = calculo ? calculo.pesos : null;
    renderWeights(analysisDims, foco, calculo, $("ami-dim-weights-main"), $("ami-dim-weights-hint"), "d:", {
      sigla: "DM", item: "dimens\u00e3o", tituloTabela: "Tabela dos pesos das dimensões (peso da dimensão)",
      tituloGrafico: "Participação de cada dimensão nos pesos"
    });
    return pesos;
  }
  function renderFioDerivado(data) {
    normalizarMedida(data);
    syncAnalysisCalculate();
    renderMeasureSelector(data);
    var matriz = $("ami-analysis-matrix"), pesos = $("ami-analysis-weights-main"), gruposPesos = $("ami-analysis-group-weights");
    var dicaMatriz = $("ami-analysis-matrix-hint"), dicaPesos = $("ami-analysis-weights-hint");
    $("ami-analysis-matrix-intro").textContent = ["por_grupo", "duas_etapas"].includes(data.ambiente.modo_comparacao)
      ? "Cada tabela mostra as comparações entre os critérios de uma dimensão."
      : "Consulte como os valores de importância relativa foram organizados na matriz em exibição.";
    var recortes = data.recortesEmExibicao;
    pesos.classList.toggle("is-hidden", Boolean(recortes));
    gruposPesos.hidden = !recortes;
    gruposPesos.replaceChildren();
    if (analysisDims) renderAppliedPairValues(focoDimensoes(), null, CTX_DIMENSOES);
    if (!recortes) {
      var foco = matrizEmFoco(data), calculadas = foco && analisarMatriz(foco.matriz);
      renderAppliedPairValues(foco);
      renderConsolidatedMatrix(data, foco, calculadas, matriz, dicaMatriz);
      var pesosDimensoes = renderDimensoes();
      var indiceDimensao = analysisDims && data.dimensao ? analysisDims.dimensoes.indexOf(data.dimensao) : -1;
      var opcoes = pesosDimensoes && indiceDimensao >= 0 && calculadas ? { pesoDimensao: pesosDimensoes[indiceDimensao], chaveDimensao: data.dimensao } : undefined;
      renderWeights(data, foco, calculadas, pesos, dicaPesos, undefined, opcoes);
      return;
    }

    [dicaMatriz, dicaPesos].forEach(function (dica) { dica.textContent = ""; });
    matriz.replaceChildren();
    var pesosPorDimensao = analysisDims && focoDimensoes() ? analisarMatriz(focoDimensoes().matriz).pesos : null;
    var focos = recortes.map(function (recorte, indice) {
      var resultado = matrizEmFoco(recorte);
      var calculo = resultado && analisarMatriz(resultado.matriz);
      var tituloRecorte = recorte.dimensao ? "Dimensão " + recorte.dimensao : recorte.rotuloRecorte;
      var painelMatriz = painelDoRecorte(matriz, tituloRecorte);
      var painelPesos = painelDoRecorte(gruposPesos, tituloRecorte);
      var gradePesos = $("ami-analysis-weights-template").content.firstElementChild.cloneNode(true);
      painelPesos.body.append(gradePesos);
      var indiceDimensao = analysisDims && recorte.dimensao ? analysisDims.dimensoes.indexOf(recorte.dimensao) : -1;
      var pesoDimensao = pesosPorDimensao && indiceDimensao >= 0 ? pesosPorDimensao[indiceDimensao] : null;
      renderConsolidatedMatrix(recorte, resultado, calculo, painelMatriz.body, painelMatriz.hint);
      renderWeights(recorte, resultado, calculo, gradePesos, painelPesos.hint, indice + ":", { pesoDimensao: pesoDimensao, chaveDimensao: recorte.dimensao });
      return resultado;
    });
    renderAppliedPairValues(null, focos);
    renderDimensoes();
  }
  function painelDoRecorte(host, rotulo) {
    var painel = document.createElement("div"), titulo = document.createElement("h4");
    var hint = document.createElement("p"), body = document.createElement("div");
    painel.className = "ami-analysis-group";
    titulo.textContent = rotulo;
    hint.className = "ami-subsection-hint";
    painel.append(titulo, hint, body);
    host.append(painel);
    return { body: body, hint: hint };
  }
  // --- Modal de acompanhamento do processo de consolidacao -----------------
  var ETAPAS_CONSOLIDACAO = [
    { id: "selecao", titulo: "Conferir a sele\u00e7\u00e3o de respostas", detalhe: "Verifica quais julgadores entram na consolida\u00e7\u00e3o." },
    { id: "envio", titulo: "Agregar os \u00edndices e calcular", detalhe: "O servidor agrega os julgamentos par a par e resolve a matriz." },
    { id: "gravacao", titulo: "Gravar a an\u00e1lise consolidada", detalhe: "Registra a matriz, os pesos e as m\u00e9tricas no julgamento." },
    { id: "recarga", titulo: "Atualizar o espa\u00e7o anal\u00edtico", detalhe: "Recarrega as se\u00e7\u00f5es com o resultado rec\u00e9m-gravado." }
  ];
  var estadoEtapas = {};
  var processoConsolidacao = null;
  function abrirModalProcesso(subtitulo) {
    estadoEtapas = {};
    ETAPAS_CONSOLIDACAO.forEach(function (etapa) { estadoEtapas[etapa.id] = "pendente"; });
    processoConsolidacao = ProcessFeedback.iniciarCadastro({title: "Consolidar respostas", subtitle: subtitulo,
      tasks: ETAPAS_CONSOLIDACAO.map(function (etapa) { return etapa.titulo; })});
  }
  function marcarEtapa(id, situacao, mensagem) {
    estadoEtapas[id] = situacao;
    var etapa = ETAPAS_CONSOLIDACAO.find(function (item) { return item.id === id; });
    if (situacao === "andamento") processoConsolidacao.tarefaAtual(etapa.titulo, mensagem || etapa.detalhe);
    if (situacao === "ok") processoConsolidacao.concluirTarefa(etapa.titulo, mensagem);
  }
  // --- Modal de veredito, em semaforo ---------------------------------------
  function mostrarResultado(cor, titulo, texto, campos) {
    var dados = {title: titulo, message: texto,
      summary: (campos || []).map(function (campo) { return {label: campo[0], value: campo[1]}; }),
      details: (campos || []).map(function (campo) { return campo.join(": "); }).join("\n")};
    if (cor === "vermelha") processoConsolidacao.erro(dados);
    else processoConsolidacao.sucesso(Object.assign(dados, {_status: cor === "amarela" ? "partial" : undefined}));
  }
  // Consolidacao completa: cada etapa alimenta o modal de processo e o desfecho
  // vai para o semaforo.
  function consolidarRespostas() {
    if (!analysisWorkspace || analysisSaving || analysisMode !== "edit" || exigeRecorteParaConsolidar(analysisWorkspace)) return;
    var respostas = respostasDaAgregacao(analysisWorkspace);
    if (!respostasMesmoRecorte(analysisWorkspace, respostas)) return;
    var ambienteId = analysisWorkspace.ambiente.id;
    var selecionadas = respostas.map(function (resposta) { return String(resposta.id); });
    var enviadas = respostasEnviadas(analysisWorkspace).length;
    var limite = Number($("ami-analysis-rc").value);
    if (!$("ami-analysis-rc").reportValidity()) return;
    var nome = $("ami-analysis-name").value.trim();
    $("ami-analysis-feedback").textContent = "";
    abrirModalProcesso(nome || "An\u00e1lise consolidada");
    marcarEtapa("selecao", "andamento");
    if (!selecionadas.length) {
      marcarEtapa("selecao", "erro", "Nenhuma resposta selecionada.");
      mostrarResultado("vermelha", "Consolida\u00e7\u00e3o n\u00e3o realizada", "Selecione ao menos uma resposta enviada para consolidar.", [["Respostas enviadas", String(enviadas)], ["Selecionadas", "0"]]);
      return;
    }
    marcarEtapa("selecao", "ok", selecionadas.length + " de " + enviadas + " respostas enviadas entram na consolida\u00e7\u00e3o.");
    marcarEtapa("envio", "andamento");
    var criada = null; analysisSaving = true; $("ami-analysis-calculate").disabled = true;
    api("/api/ahp/comparacao-colaborativa/ambientes/" + encodeURIComponent(ambienteId) + "/analises", {
      method: "POST",
      body: JSON.stringify({ nome: nome, metodo_agregacao: selectedMeasure, resposta_ids: selecionadas, rc_maximo: limite,
        excluir_inconsistentes: $("ami-analysis-exclude-inconsistent").checked, dimensao: analysisWorkspace.dimensao })
    }).then(function (analise) {
      criada = analise;
      marcarEtapa("envio", "ok", "Matriz calculada com o m\u00e9todo selecionado.");
      marcarEtapa("gravacao", "ok", "An\u00e1lise " + (analise.codigo || "") + " gravada no julgamento.");
      marcarEtapa("recarga", "andamento");
      return api("/api/ahp/comparacao-colaborativa/ambientes/" + encodeURIComponent(ambienteId) + "/espaco-analitico");
    }).then(function (data) {
      marcarEtapa("recarga", "ok", "Se\u00e7\u00f5es 1 a 7 atualizadas.");
      renderAnalysisWorkspace(data, analysisScope);
      var incluidas = criada.respostas_incluidas || selecionadas.length;
      var campos = [
        ["An\u00e1lise", (criada.nome || "") + (criada.codigo ? " (" + criada.codigo + ")" : "")],
        ["Respostas inclu\u00eddas", incluidas + " de " + enviadas + " enviadas"],
        ["Raz\u00e3o de consist\u00eancia (RC)", fmtNumber(criada.razao_consistencia) + " \u00b7 limite " + fmtNumber(limite)],
        ["\u03bbmax / IC / IA", fmtNumber(criada.lambda_max) + " / " + fmtNumber(criada.indice_consistencia) + " / " + fmtNumber(criada.indice_aleatorio)]
      ];
      var parcial = JSON.stringify(analysisWorkspace.ambiente.criterios) !== JSON.stringify(analysisSource.ambiente.criterios);
      if (!criada.consistente) {
        mostrarResultado("vermelha", "An\u00e1lise gravada, mas inconsistente",
          "O RC ficou acima do limite adotado: os pesos desta an\u00e1lise n\u00e3o devem ser homologados. Reveja os pares mais destoantes na subse\u00e7\u00e3o 2 ou exclua a resposta inconsistente.", campos);
      } else if (incluidas < enviadas) {
        mostrarResultado("amarela", "An\u00e1lise gravada com ressalva",
          "O resultado é consistente, mas nem todas as respostas deste recorte entraram na consolidação. Confira se a exclusão foi proposital." +
          (parcial ? " Os pesos são locais e não substituem os pesos da matriz inteira." : " Confira a seleção antes de homologar."), campos);
      } else {
        mostrarResultado("verde", "An\u00e1lise consolidada com sucesso",
          parcial ? "Todas as respostas deste recorte entraram e o resultado é consistente. Os pesos locais foram gravados e não substituem os pesos da matriz inteira."
            : "Todas as respostas enviadas entraram e o resultado é consistente. A análise já pode ser homologada em Análises consolidadas e pesos finais.", campos);
      }
    }).catch(function (erro) {
      var pendente = ETAPAS_CONSOLIDACAO.filter(function (etapa) { return estadoEtapas[etapa.id] === "andamento"; })[0];
      if (pendente) marcarEtapa(pendente.id, "erro", erro.message);
      $("ami-analysis-feedback").textContent = erro.message;
      mostrarResultado(criada ? "amarela" : "vermelha", criada ? "Análise gravada; tela não atualizada" : "Consolida\u00e7\u00e3o n\u00e3o conclu\u00edda",
        criada ? "A análise foi gravada. Recarregue o espaço analítico antes de tentar novamente. " + erro.message : erro.message,
        [["Etapa", pendente ? pendente.titulo : "\u2014"], ["Selecionadas", String(selecionadas.length)]]);
    }).finally(function () { analysisSaving = false; syncAnalysisCalculate(); });
  }
  function rotuloDoRecorte(recorte) {
    return recorte.dimensao || Array.from(new Set(recorte.criterios.map(criterionDimension).filter(Boolean))).join(" · ") || "Matriz integral";
  }
  function dadosDoRecorte(data, recorte) {
    var ids = new Set(recorte.resposta_ids.map(String));
    var criterios = JSON.stringify(recorte.criterios);
    return Object.assign({}, data, {
      ambiente: Object.assign({}, data.ambiente, {
        criterios: recorte.criterios,
        n_criterios: recorte.criterios.length,
        convites: (data.ambiente.convites || []).filter(function (convite) {
          if (recorte.dimensao) return !convite.dimensoes || convite.dimensoes.includes(recorte.dimensao);
          return JSON.stringify(data.ambiente.criterios.filter(function (row) { return !convite.dimensoes || convite.dimensoes.includes(criterionDimension(row)); })) === criterios;
        })
      }),
      respostas: recorte.respostas || data.respostas.filter(function (r) { return ids.has(String(r.id)); }),
      dimensao: recorte.dimensao,
      rotuloRecorte: rotuloDoRecorte(recorte),
      estatisticas: recorte.estatisticas,
      analises: data.analises.filter(function (a) {
        return !["pesos_por_dimensao", "media_pesos_individuais"].includes(a.metodo_agregacao) &&
          JSON.stringify((a.estatisticas_analise || {}).criterios_atribuidos || data.ambiente.criterios) === criterios;
      })
    });
  }
  function exigeRecorteParaConsolidar(data) {
    return data?.ambiente.modo_comparacao === "por_grupo" && !data.dimensao;
  }
  function renderAnalysisWorkspace(data, scope) {
    selecaoCruzada = {};
    analysisSource = data;
    if (scope == null) {
      analysisScope = -1;
      analysisWorkspace = null;
    } else analysisScope = scope;
    var recortes = analysisSource.recortes || [], picker = $("ami-analysis-scope");
    var emDuasEtapas = analysisSource.ambiente.modo_comparacao === "duas_etapas";
    var porGrupo = emDuasEtapas || analysisSource.ambiente.modo_comparacao === "por_grupo";
    picker.replaceChildren();
    picker.add(new Option("Todas", "-1"));
    recortes.forEach(function (recorte, index) {
      var quantidade = recorte.criterios.length;
      picker.add(new Option(rotuloDoRecorte(recorte) + " · " + quantidade + (quantidade === 1 ? " critério" : " critérios"), String(index)));
    });
    if (analysisScope >= recortes.length) analysisScope = -1;
    picker.value = String(analysisScope);
    picker.onchange = function () {
      if (analysisSaving) { picker.value = String(analysisScope); return; }
      analysisWorkspace = null;
      renderAnalysisWorkspace(analysisSource, Number(picker.value));
    };
    var recorte = recortes[analysisScope];
    var exibirRecortes = !recorte && recortes.length > 0 && (porGrupo || recortes.length > 1 ||
      JSON.stringify(recortes[0].criterios) !== JSON.stringify(data.ambiente.criterios));
    $("ami-analysis-scope-hint").hidden = !exibirRecortes;
    if (recorte) data = dadosDoRecorte(analysisSource, recorte);
    if (exibirRecortes) data = Object.assign({}, analysisSource, {
      recortesEmExibicao: recortes.map(function (r) { return dadosDoRecorte(analysisSource, r); }),
      estatisticas: { por_par: recortes.flatMap(function (r, index) {
        var escopo = rotuloDoRecorte(r);
        return r.estatisticas.por_par.map(function (pair) {
          return Object.assign({}, pair, { i: index + ":" + pair.i, escopo: escopo });
        });
      }) }
    });
    var same = analysisWorkspace && analysisWorkspace.ambiente.id === data.ambiente.id;
    analysisDims = montarDadosDimensoes(analysisSource);
    var validResponses = (emDuasEtapas ? analysisSource.respostas.filter(function (r) { return r.status === "enviada"; }) : respostasEnviadas(data)).map(function (r) { return String(r.id); });
    analysisResponseIds = new Set(same ? validResponses.filter(function (id) { return analysisResponseIds.has(id); }) : validResponses);
    analysisWorkspace = data; selectedJudgeId = null; var a = data.ambiente;
    if (!same) {
      var medidaAtual = scope != null && MEDIDAS[selectedMeasure] ? selectedMeasure : null;
      var saved = analiseHomologada(data) || (data.analises || [])[0];
      $("ami-analysis-name").value = saved ? saved.nome : (analysisMode === "edit" ? "Análise com as respostas selecionadas" : "");
      $("ami-analysis-rc").value = saved ? (saved.rc_maximo ?? 0.1) : (analysisMode === "edit" ? "0.10" : "");
      $("ami-analysis-exclude-inconsistent").checked = saved ? Boolean(saved.excluir_inconsistentes) : analysisMode === "edit";
      selectedMeasure = saved ? ({aij_media_aritmetica:"aritmetica",aij_media_geometrica:"geometrica",aij_mediana:"mediana",aij_moda:"moda"}[saved.metodo_agregacao] || "aritmetica") : "aritmetica";
      if (analysisMode !== "edit" && analiseRegistrada(data)) selectedMeasure = "registrada";
      if (medidaAtual) selectedMeasure = medidaAtual;
      if (analysisMode === "view") analysisResponseIds = new Set(saved ? (saved.resposta_ids || []).map(String) : []);
    }
    $("ami-analysis-context").textContent = (a.matriz_nome || a.hierarquizacao_nome || a.hierarquizacao_codigo || a.nome || "Julgamento avulso") + " · " + a.n_criterios + " critérios";
    renderAnalysisParticipation(analysisSource);
    renderResponsesForConsolidation(data);
    // O fio: julgadores -> indices -> matriz -> metricas -> pesos.
    renderJudges(analysisSource);
    renderExogenousControls();
    renderPairsSection();
    renderConsolidatedAnalyses(porGrupo ? data.analises.filter(function (item) {
      return item.metodo_agregacao !== "pesos_por_dimensao" && item.metodo_agregacao !== "media_pesos_individuais";
    }) : data.analises, data.analise_homologada_id);
    $("ami-analysis-local-consolidation").classList.toggle("is-hidden", emDuasEtapas);
    $("ami-analysis-local-results").classList.toggle("is-hidden", data.ambiente.modo_comparacao !== "por_grupo");
    renderGlobalWeights(analysisSource);
    renumerarSecoesAnaliticas();
    syncAnalysisMode();
    var workspace = $("ami-analysis-workspace"), summary = $("ami-analysis-summary");
    workspace.classList.remove("is-hidden");
    if (summary) summary.classList.remove("is-hidden");
    if (scope == null) (summary ? $("ami-analysis-title") : workspace).scrollIntoView({behavior:"smooth",block:"start"});
  }
  function renderAnalysisParticipation(data) {
    var p = data.participacao;
    var cards = [
      [participacaoPublica(data.ambiente) ? "Inscritos" : "Convidados", p.convidados, "", "fa-users", participacaoPublica(data.ambiente) ? "Inscrito" : "Convite enviado"],
      ["Não iniciados", p.nao_iniciados, "", "fa-hourglass-start", "Não iniciada"],
      ["Em preenchimento", p.em_preenchimento, "", "fa-pen-to-square", "Em preenchimento"],
      ["Enviadas", p.enviadas, "", "fa-paper-plane", "Resposta enviada"],
      ["Consistentes", p.consistentes, "", "fa-circle-check", "Consistente"],
      ["Inconsistentes", p.inconsistentes, "", "fa-circle-exclamation", "Inconsistente"]
    ];
    $("ami-analysis-participation").innerHTML = $("ami-analysis-summary") ? cards.map(statusCardHtml).join("") : cards.map(function (card) {
      return '<div class="ahp-metric-card"><div class="ahp-metric-card__label">' + card[0] + '</div><div class="ahp-metric-card__value">' + card[1] + '</div></div>';
    }).join("");
  }
  // Com os pesos homologados, o julgamento cumpriu o seu papel: as tres fases
  // do processo global de hierarquizacao ja podem ser executadas.
  var FASES_HIERARQUIZACAO = [
    { href: "/restrict/hierarquizacao/fase-1/", numero: "1", nome: "Elegibilidade territorial", resumo: "cruza cada demanda com as áreas homologadas de restrição e risco" },
    { href: "/restrict/hierarquizacao/fase-2/", numero: "2", nome: "Favorabilidade territorial", resumo: "extrai o índice da superfície homologada no ponto de cada demanda" },
    { href: "/restrict/hierarquizacao/fase-3/", numero: "3", nome: "Análise multicritério por atributos", resumo: "combina os atributos do objeto de demanda com o risco herdado e fecha a síntese" }
  ];
  function analiseHomologadaAviso() {
    if (analysisWorkspace && analysisWorkspace.ambiente.modo_comparacao === "dimensoes") {
      return '<p class="form-help">Pesos das dimensões homologados. Eles podem ser usados para calcular os pesos globais de um julgamento por grupo da mesma matriz.</p>';
    }
    if (analysisWorkspace && analysisWorkspace.ambiente.superficie_id) {
      return '<div class="ami-homologada"><p><strong>Análise homologada da superfície da Fase 2.</strong></p><p>Os pesos correspondem exclusivamente aos critérios snapshot desta superfície, não aos critérios globais da rodada de análise.</p><a href="/restrict/hierarquizacao/fase-2/" class="btn btn-secondary"><span>Favorabilidade territorial</span></a></div>';
    }
    return '<div class="ami-homologada"><p class="ami-homologada__titulo"><i class="fa-solid fa-circle-check" aria-hidden="true"></i> <strong>Análise homologada</strong></p>' +
      '<p class="ami-homologada__texto">Na Fase 3, o gestor pode escolher os pesos homologados para os critérios correspondentes. Cada fase mantém seus requisitos de execução.</p>' +
      '<ol class="ami-homologada__fases">' + FASES_HIERARQUIZACAO.map(function (fase) {
        return '<li><a href="' + fase.href + '"><span class="ami-homologada__num">' + fase.numero + '</span><span><strong>' + fase.nome + '</strong><small>' + fase.resumo + '</small></span><i class="fa-solid fa-arrow-right" aria-hidden="true"></i></a></li>';
      }).join("") + '</ol></div>';
  }
  // A numeração acompanha apenas as seções visíveis, mantendo o prefixo "2." do template quando existir.
  function renumerarSecoesAnaliticas() {
    var secoes = Array.from($("ami-analysis-workspace").querySelectorAll(".ahp-section-body > .ahp-subcard"))
      .filter(function (secao) { return !secao.hidden && !secao.classList.contains("is-hidden"); });
    secoes.forEach(function (secao, indice) {
      var numero = secao.querySelector(".ahp-subsection-title > .ahp-subsection-num");
      if (!numero) return;
      var prefixo = numero.textContent.indexOf(".") >= 0 ? numero.textContent.split(".")[0] + "." : "";
      numero.textContent = prefixo + (indice + 1);
    });
  }
  function configurarTipoCalculo(prefixo, ambiente) {
    clearTimeout(calculationDeadlineTimer);
    var limite = new Date(ambiente.valido_ate).getTime(), agora = Date.now();
    var final = $(prefixo + "-final");
    final.disabled = !Number.isFinite(limite) || agora < limite;
    if (final.disabled) final.checked = false;
    $(prefixo + "-tipo-hint").textContent = !Number.isFinite(limite)
      ? "Prazo de preenchimento inválido. Recarregue o julgamento."
      : agora < limite
        ? "Obrigatório: escolha Parcial. A opção Final será liberada em " + new Date(limite).toLocaleString("pt-BR") + "."
        : "Obrigatório: escolha Final ou Parcial. O prazo de preenchimento terminou; respostas incompletas não impedem o cálculo final.";
    if (Number.isFinite(limite) && agora < limite) {
      calculationDeadlineTimer = setTimeout(function () {
        if (analysisWorkspace?.ambiente.id === ambiente.id) configurarTipoCalculo(prefixo, ambiente);
      }, Math.min(limite - agora, 2147483647));
    }
  }
  function validarTipoCalculo(prefixo, ambiente) {
    configurarTipoCalculo(prefixo, ambiente);
    if (!$(prefixo + "-final").checked && !$(prefixo + "-parcial").checked) {
      throw new Error("Escolha o tipo de cálculo: Final ou Parcial.");
    }
  }
  function renderGlobalWeights(data) {
    clearTimeout(calculationDeadlineTimer);
    var panel = $("ami-global-weights"), form = $("ami-global-form"), fields = $("ami-global-dimensions");
    var emDuasEtapas = data.ambiente.modo_comparacao === "duas_etapas";
    panel.hidden = !emDuasEtapas && data.ambiente.modo_comparacao !== "por_grupo";
    $("ami-global-results-section").hidden = false;
    if (panel.hidden) { renderGlobalResults(data); return; }
    $("ami-global-title").textContent = emDuasEtapas ? "Consolidação das respostas" : "Composição dos pesos globais";
    $("ami-global-group-intro").hidden = emDuasEtapas;
    $("ami-global-linked-intro").hidden = !emDuasEtapas;
    form.hidden = emDuasEtapas || analysisMode !== "edit";
    $("ami-linked-analysis-form").hidden = !emDuasEtapas || analysisMode !== "edit";
    if (emDuasEtapas) {
      var linkedForm = $("ami-linked-analysis-form");
      if (linkedForm.dataset.ambiente !== data.ambiente.id) linkedForm.reset();
      linkedForm.dataset.ambiente = data.ambiente.id;
      configurarTipoCalculo("ami-linked", data.ambiente);
      var participacao = data.participacao;
      var exogenas = data.respostas.filter(function (r) { return r.estatisticas?.exogeno; }).length;
      $("ami-linked-analysis-summary").textContent = participacao.enviadas + (participacao.enviadas === 1 ? " resposta enviada" : " respostas enviadas") +
        " do próprio julgamento e " + exogenas + (exogenas === 1 ? " observação exógena" : " observações exógenas") +
        ". Em cada escopo, todas as observações têm o mesmo peso.";
      var salvarRanking = async function () {
        if (analysisSaving || analysisMode !== "edit") return null;
        var parcial = $("ami-linked-parcial").checked;
        var selecionadas = analysisSource.respostas.filter(function (r) { return r.status === "enviada"; }).map(function (r) { return String(r.id); })
          .filter(function (id) { return analysisResponseIds.has(id); });
        return calcularPesosGlobais({
          ambienteId: data.ambiente.id, parcial: parcial, rota: "/analises",
          titulo: parcial ? "Calcular pesos globais parciais" : "Calcular pesos globais finais",
          validar: function () {
            validarTipoCalculo("ami-linked", data.ambiente);
            if (!selecionadas.length) throw new Error("Selecione ao menos um julgador para calcular os pesos globais.");
          },
          payload: function () {
            return {nome: $("ami-linked-analysis-name").value.trim(), metodo_agregacao: selectedMeasure,
              base_pesos: $("ami-linked-base").value, parcial: parcial, resposta_ids: selecionadas};
          }
        });
      };
      $("ami-linked-analysis-form").onsubmit = function (event) { event.preventDefault(); salvarRanking(); };
      renderGlobalResults(data);
      return;
    }
    var same = form.dataset.ambiente === data.ambiente.id;
    var previous = new Map(Array.from(fields.querySelectorAll("[data-global-percent]"), input => [input.dataset.globalPercent, input.value]));
    var previousLocal = new Map(Array.from(fields.querySelectorAll("[data-global-local]"), select => [select.dataset.globalLocal, select.value]));
    var source = $("ami-global-source"), ahp = $("ami-global-ahp"), selectedAhp = same ? ahp.value : "";
    if (!same) {
      form.reset();
    }
    form.dataset.ambiente = data.ambiente.id;
    configurarTipoCalculo("ami-global", data.ambiente);
    ahp.replaceChildren(new Option("Selecione um julgamento homologado", ""));
    (data.fontes_pesos_dimensoes || []).forEach(function (item) {
      ahp.add(new Option(item.nome + " · " + item.codigo, item.analise_id));
    });
    if (Array.from(ahp.options).some(option => option.value === selectedAhp)) ahp.value = selectedAhp;
    var link = $("ami-global-new-ahp");
    link.hidden = !data.ambiente.matriz_id;
    link.href = appUrl("restrict", "/analise-multicriterio/central-julgamentos?") + new URLSearchParams({
      novo: "1", modo_comparacao: "dimensoes", matriz_id: data.ambiente.matriz_id || ""
    });
    fields.innerHTML = (data.recortes || []).map(function (grupo) {
      var nome = escapeHtml(grupo.dimensao);
      var locais = data.analises.filter(a => a.consistente && a.estatisticas_analise?.dimensao === grupo.dimensao &&
        ["calculada", "homologada"].includes(a.status));
      var local = grupo.criterios.length === 1 ? '<p class="form-help">Critério único: peso local de 100%.</p>'
        : '<label class="c-form-group">Análise local de ' + nome + '<select class="c-form-control" required data-global-local="' + nome + '">' +
          '<option value="">' + (locais.length ? 'Selecione a análise local' : 'Salve uma análise consistente neste grupo') + '</option>' +
          locais.map(a => '<option value="' + escapeHtml(a.id) + '">' + escapeHtml(a.nome + " · " + a.codigo) + '</option>').join("") +
          '</select></label>';
      return '<div class="ahp-collab-grid2"><label class="c-form-group">Peso de ' + nome + ' (%)' +
        '<input type="number" class="c-form-control" min="0" max="100" step="any" required data-global-percent="' + nome + '"></label>' + local + '</div>';
    }).join("");
    if (same) {
      fields.querySelectorAll("[data-global-percent]").forEach(input => { input.value = previous.get(input.dataset.globalPercent) || ""; });
      fields.querySelectorAll("[data-global-local]").forEach(select => {
        var value = previousLocal.get(select.dataset.globalLocal);
        if (Array.from(select.options).some(option => option.value === value)) select.value = value;
      });
    }
    function syncSource() {
      var manual = source.value === "manual";
      var total = 0;
      fields.querySelectorAll("[data-global-percent]").forEach(function (input) {
        input.parentElement.classList.toggle("is-hidden", !manual);
        input.disabled = !manual;
        total += Number(input.value);
      });
      $("ami-global-ahp-field").classList.toggle("is-hidden", manual);
      ahp.required = !manual;
      $("ami-global-total").textContent = manual ? "Total informado: " + total.toLocaleString("pt-BR", {maximumFractionDigits: 8}) +       "%. O total deve ser 100%."
              : ahp.options.length <= 1 ? "Nenhum julgamento das dimensões desta matriz está homologado." : "";
    }
    form.oninput = syncSource;
    syncSource();
    form.onsubmit = async function (event) {
      event.preventDefault();
      if (analysisSaving || analysisMode !== "edit") return;
      var percentuais = Object.fromEntries(Array.from(fields.querySelectorAll("[data-global-percent]"),
        input => [input.dataset.globalPercent, input.valueAsNumber]));
      var manual = source.value === "manual";
      calcularPesosGlobais({
        ambienteId: data.ambiente.id, parcial: $("ami-global-parcial").checked, rota: "/pesos-globais",
        titulo: $("ami-global-parcial").checked ? "Calcular pesos globais parciais" : "Calcular pesos globais finais",
        validar: function () {
          validarTipoCalculo("ami-global", data.ambiente);
          if (manual && Math.abs(Object.values(percentuais).reduce((a, b) => a + b, 0) - 100) > 1e-8) {
            throw new Error("A soma dos percentuais das dimensões deve ser 100%.");
          }
        },
        payload: function () {
          return {
            nome: $("ami-global-name").value.trim(),
            base_pesos: $("ami-global-base").value,
            parcial: $("ami-global-parcial").checked,
            analises_locais: Object.fromEntries(Array.from(fields.querySelectorAll("[data-global-local]"),
              select => [select.dataset.globalLocal, select.value])),
            ...(manual ? {percentuais_dimensoes: percentuais} : {analise_dimensoes_id: ahp.value})
          };
        }
      });
    };
    renderGlobalResults(data);
  }
  // A rosca e a tabela compartilham a selecao por data-criterio.
  var ocultosPesosGlobais = {};
  function renderTabelaPesosGlobais(host, item, dados, percentual) {
    var linhas = item.pesos_criterios || [], bruto = (item.base_pesos || dados.base_pesos) === "brutos";
    var somenteDimensoes = analysisSource.ambiente.modo_comparacao === "dimensoes";
    if (!linhas.length) {
      var criterios = criteriosDoRegistro(analysisWorkspace, item);
      linhas = (item.pesos_consolidados || []).map(function (peso, indice) {
        return {criterio_indice: indice, codigo: (somenteDimensoes ? "DM" : "CT") + (indice + 1),
          criterio: criterionName(criterios[indice], indice), dimensao: criterionDimension(criterios[indice]),
          peso_global: peso};
      }).sort(function (a, b) { return b.peso_global - a.peso_global; }).map(function (linha, indice) {
        return Object.assign({}, linha, {ranking: indice + 1});
      });
    }
    if (somenteDimensoes) linhas = linhas.map(function (linha) {
      return Object.assign({}, linha, {codigo: "DM" + (linha.criterio_indice + 1)});
    });
    var temLocais = linhas.some(function (linha) { return linha.peso_local !== null && linha.peso_local !== undefined; });
    var porIndice = linhas.slice().sort(function (a, b) { return a.criterio_indice - b.criterio_indice; });
    var nomes = porIndice.map(function (linha) { return linha.criterio; }), pesos = porIndice.map(function (linha) { return Number(linha.peso_global); });
    var colunas = [["Ranking"], ["C\u00f3digo"], ["Crit\u00e9rio"], ["Dimens\u00e3o", "dimensao"]];
    if (temLocais && !bruto) colunas.push(["Peso da dimens\u00e3o", "dimensao", "Peso da dimens\u00e3o usado na combina\u00e7\u00e3o (soma 1)"]);
    if (temLocais) colunas.push([bruto ? "Peso do crit\u00e9rio (local, bruto)" : "Peso do crit\u00e9rio (local)", "local", "Peso do crit\u00e9rio dentro da pr\u00f3pria dimens\u00e3o (soma 1 na dimens\u00e3o)"]);
    else colunas.push(["Menor peso global individual", "local"], ["Maior peso global individual", "local"]);
    colunas.push([bruto ? "Peso global (bruto \u00f7 n\u00ba de dimens\u00f5es)" : temLocais ? "Peso global (ponderado)" : "Peso global", "", bruto ? "Peso do crit\u00e9rio dividido pelo n\u00famero de dimens\u00f5es (soma 1 na matriz inteira)" : "Peso da dimens\u00e3o \u00d7 peso do crit\u00e9rio (soma 1 na matriz inteira)"]);
    var grupos = [{ id: "dimensao", titulo: "Dimens\u00e3o e peso da dimens\u00e3o", simbolo: "D", cor: "#2e7d6b" },
      temLocais ? { id: "local", titulo: "Peso do crit\u00e9rio (local)", simbolo: "L", cor: "#8a5a00" }
        : { id: "local", titulo: "Faixa dos pesos globais individuais", simbolo: "F", cor: "#8a5a00" }];
    var tituloTabela = "Tabela dos pesos globais dos crit\u00e9rios", tituloGrafico = "Participa\u00e7\u00e3o de cada crit\u00e9rio nos pesos globais";
    if (somenteDimensoes) {
      colunas[2][0] = "Dimens\u00e3o";
      tituloTabela = "Tabela dos pesos globais das dimens\u00f5es";
      tituloGrafico = "Participa\u00e7\u00e3o de cada dimens\u00e3o nos pesos globais";
    }
    host.innerHTML = $("ami-analysis-weights-template").content.firstElementChild.outerHTML;
    var grade = host.firstElementChild, tabela = grade.querySelector("table"), grafico = grade.querySelector(".ami-analysis-chart");
    grade.prepend(grafico);
    tabela.dataset.tableTitle = tituloTabela;
    tabela.dataset.produtoExportacao = "pesos globais " + item.nome;
    tabela.tHead.innerHTML = '<tr>' + colunas.map(function (coluna) {
      return '<th' + (coluna[1] ? ' data-col-grupo="' + coluna[1] + '"' : '') + (coluna[2] ? ' title="' + escapeHtml(coluna[2]) + '"' : '') + '>' + coluna[0] + '</th>';
    }).join("") + '</tr>';
    tabela.tBodies[0].innerHTML = linhas.map(function (linha) {
      var celula = function (valor, grupo) { return '<td' + (grupo ? ' data-col-grupo="' + grupo + '"' : '') + '>' + valor + '</td>'; };
      return '<tr data-criterio="' + linha.criterio_indice + '"><td><strong>' + linha.ranking + '\u00ba</strong></td><td class="ami-stats-table__codigo"><strong>' + escapeHtml(linha.codigo) + '</strong></td>' +
        '<td class="ami-stats-table__name" title="' + escapeHtml(linha.criterio) + '">' + escapeHtml(linha.criterio) + '</td>' +
        '<td class="ami-stats-table__name" data-col-grupo="dimensao">' + escapeHtml(linha.dimensao || "\u2014") + '</td>' +
        (temLocais && !bruto ? celula(percentual(linha.peso_dimensao), "dimensao") : "") +
        (temLocais ? celula(percentual(linha.peso_local), "local") : celula(linha.peso_global_minimo == null ? "\u2014" : percentual(linha.peso_global_minimo), "local") + celula(linha.peso_global_maximo == null ? "\u2014" : percentual(linha.peso_global_maximo), "local")) +
        '<td><strong>' + percentual(linha.peso_global) + '</strong></td></tr>';
    }).join("");
    grafico.innerHTML = '<div class="ami-chart-stack"><p class="ami-table-label ami-chart-label">' + escapeHtml(tituloGrafico) + '</p>' +
      '<div class="ami-chart-card">' + weightsDonut(nomes, pesos, "", tituloGrafico, somenteDimensoes ? "DM" : "CT") + '</div></div>';
    addTableLabel(tabela, tituloTabela);
    SLTAnalysisTable(tabela, analysisSource && analysisSource.ambiente);
    agruparColunasPares(tabela, ocultosPesosGlobais, grupos);
    espelharRotuloDaTabela(tabela.parentElement, grafico.querySelector(".ami-chart-label"));
    ligarSelecaoCruzada(grade, "criterio");
  }
  function adicionarControlesPesosGlobais(tabela, itens) {
    var estado = tabela.analysisControls, acoes = tabela.closest(".ami-report-table").querySelector(".admin-actions");
    var selecionadas = function () {
      var ids = new Set(estado.rows.filter(function (linha) {
        return linha.querySelector("td:first-child input:checked");
      }).map(function (linha) { return linha.dataset.analiseGlobal; }));
      return itens.filter(function (item) { return ids.has(String(item.id)); });
    };
    var excluir = document.createElement("button");
    excluir.type = "button";
    excluir.className = "admin-icon-btn delete";
    excluir.setAttribute("aria-label", "Excluir selecionados");
    excluir.innerHTML = '<i class="fas fa-xmark" aria-hidden="true"></i>';
    acoes.prepend(excluir);
    var desenhar = estado.draw;
    estado.draw = function () {
      desenhar();
      var marcadas = selecionadas();
      var homologada = marcadas.some(function (item) { return item.status === "homologada"; });
      excluir.disabled = !marcadas.length || analysisMode !== "edit" || analysisSaving || homologada;
      excluir.title = homologada ? "Uma an\u00e1lise homologada n\u00e3o pode ser exclu\u00edda. Homologue outra antes." : "Excluir selecionados";
    };
    excluir.onclick = function () { excluirAnalisesPesosGlobais(selecionadas()); };
    estado.draw();
  }
  async function excluirAnalisesPesosGlobais(itens) {
    var ambienteId = analysisWorkspace.ambiente.id;
    if (analysisSaving || analysisMode !== "edit" || !itens.length) return;
    analysisSaving = true;
    syncAnalysisMode();
    try {
      if (!(await ProcessFeedback.confirmar({title: "Excluir pesos globais",
        message: "Deseja excluir definitivamente " + itens.length + " an\u00e1lise(s) e seus par\u00e2metros de c\u00e1lculo? " +
          itens.map(function (item) { return "\u201c" + item.nome + "\u201d (" + item.codigo + ")"; }).join("; "),
        warning: "As respostas dos colaboradores s\u00e3o preservadas. Somente o c\u00e1lculo \u00e9 exclu\u00eddo, e esta a\u00e7\u00e3o n\u00e3o pode ser desfeita.",
        danger: true, confirmLabel: "Excluir"}))) return;
      var url = "/api/ahp/comparacao-colaborativa/ambientes/" + encodeURIComponent(ambienteId);
      await executarOperacao("Excluir pesos globais", function () {
        return api(url + "/analises", {method: "DELETE", body: JSON.stringify({ids: itens.map(function (item) { return item.id; })})});
      }, async function () {
        var atualizado = await api(url + "/espaco-analitico");
        if (analysisWorkspace.ambiente.id === ambienteId) renderAnalysisWorkspace(atualizado, analysisScope);
      });
    } finally { analysisSaving = false; syncAnalysisMode(); }
  }
  var analiseGlobalExibida = null, ocultosAnalisesGlobais = {};
  var NOMES_MEDIDA = {aritmetica: "Média aritmética", geometrica: "Média geométrica", mediana: "Mediana", moda: "Moda",
    aij_media_aritmetica: "Média aritmética", aij_media_geometrica: "Média geométrica", aij_mediana: "Mediana", aij_moda: "Moda"};
  function colunasAnaliseGlobal(item, modoComparacao) {
    var e = item.estatisticas_analise || {}, coletivo = item.metodo_agregacao === "media_pesos_individuais";
    var medida = coletivo ? (NOMES_MEDIDA[item.medida_tendencia_central || e.medida_tendencia_central] || "Média dos pesos individuais")
      : item.metodo_agregacao === "pesos_por_dimensao" ? "Composição por dimensão" : NOMES_MEDIDA[item.metodo_agregacao] || item.metodo_agregacao;
    var base = item.base_pesos || e.base_pesos;
    var rcCriterios = Object.values(e.rc_por_dimensao || {});
    var rcDim = coletivo ? e.rc_dimensoes : modoComparacao === "dimensoes" ? item.razao_consistencia : null;
    var rcCrit = coletivo ? (rcCriterios.length ? Math.max.apply(null, rcCriterios) : null)
      : ["dimensoes", "por_grupo", "duas_etapas"].includes(modoComparacao) ? null : item.razao_consistencia;
    var calculado = item.calculado_em || e.calculado_em || item.criadoEm;
    var situacao = item.status === "homologada" ? "Homologada" : "Calculada";
    var consistencia = item.consistente ? "Consistente" : "Inconsistente";
    return [
      {texto: item.nome, classe: "ami-stats-table__name"}, {texto: item.codigo},
      {texto: situacao, status: item.status === "homologada" ? "sucesso" : "espera"},
      {texto: item.parcial ? "Parcial" : "Final", grupo: "calculo"}, {texto: medida, grupo: "calculo"},
      {texto: base === "brutos" ? "Brutos" : base === "ponderados" ? "Ponderados" : "\u2014", grupo: "calculo"},
      {texto: calculado ? new Date(calculado).toLocaleString("pt-BR") : "\u2014", grupo: "calculo"},
      {texto: item.criado_por_nome ? item.criado_por_nome + (item.criado_por_tipo ? " (" + item.criado_por_tipo + ")" : "") : "\u2014",
        grupo: "calculo", classe: "ami-stats-table__name"},
      {texto: String(item.respostas_incluidas ?? "\u2014"), grupo: "consistencia"},
      {texto: rcDim == null ? "\u2014" : fmtNumber(rcDim), grupo: "consistencia"},
      {texto: rcCrit == null ? "\u2014" : fmtNumber(rcCrit), grupo: "consistencia"},
      {texto: consistencia, grupo: "consistencia", status: item.consistente ? "sucesso" : "falha"}
    ];
  }
  function renderGlobalResults(data) {
    var host = $("ami-global-results");
    var simples = !["duas_etapas", "por_grupo"].includes(data.ambiente.modo_comparacao);
    var itens = data.analises.filter(a => simples || ["pesos_por_dimensao", "media_pesos_individuais"].includes(a.metodo_agregacao));
    host.replaceChildren();
    if (!itens.length) { analiseGlobalExibida = null; host.innerHTML = '<p class="ami-empty">Nenhuma análise consolidada.</p>'; return; }
    var cabecalhos = [["Nome da análise"], ["Código"], ["Situação"], ["Tipo de cálculo", "calculo"], ["Medida de agregação", "calculo"],
      ["Base dos pesos", "calculo"], ["Calculado em", "calculo"], ["Criado por", "calculo"], ["Respostas incluídas", "consistencia"],
      ["RC das dimensões", "consistencia"], ["Maior RC dos critérios", "consistencia"], ["Consistência", "consistencia"]];
    host.innerHTML = '<div class="ami-global-analises"><div class="matriz-table-wrap"><table class="admin-table ami-stats-table ami-table--analises-globais">' +
      '<thead><tr>' + cabecalhos.map(function (c) { return '<th' + (c[1] ? ' data-col-grupo="' + c[1] + '"' : '') + '>' + c[0] + '</th>'; }).join("") + '</tr></thead><tbody>' +
      itens.map(function (item) {
        return '<tr data-analise-global="' + escapeHtml(item.id) + '">' + colunasAnaliseGlobal(item, data.ambiente.modo_comparacao).map(function (c) {
          return '<td' + (c.grupo ? ' data-col-grupo="' + c.grupo + '"' : '') + (c.classe ? ' class="' + c.classe + '" title="' + escapeHtml(c.texto) + '"' : '') +
            (c.status ? ' data-ami-status="' + c.status + '"' : '') + '>' + escapeHtml(c.texto) + '</td>';
        }).join("") + '</tr>';
      }).join("") + '</tbody></table></div></div>' +
      '<p class="form-help ami-global-result-hint">Selecione uma análise na tabela e clique em Visualizar para carregar o gráfico e a tabela dos pesos.</p><div id="ami-global-result-detail"></div>';
    var tabela = host.querySelector("table"), detalhe = $("ami-global-result-detail"), dica = host.querySelector(".ami-global-result-hint");
    var tituloTabela = data.ambiente.modo_comparacao === "dimensoes" ? "Tabela das análises dos pesos das dimensões" : "Tabela das análises dos pesos globais";
    tabela.dataset.tableTitle = tituloTabela;
    tabela.dataset.produtoExportacao = "analises dos pesos globais";
    addTableLabel(tabela, tituloTabela);
    SLTAnalysisTable(tabela, data.ambiente);
    adicionarControlesPesosGlobais(tabela, itens);
    agruparColunasPares(tabela, ocultosAnalisesGlobais, [
      { id: "calculo", titulo: "Parâmetros do cálculo", simbolo: "P", cor: "#2e7d6b" },
      { id: "consistencia", titulo: "Respostas e consistência", simbolo: "C", cor: "#8a5a00" }]);
    var estado = tabela.analysisControls, acoes = tabela.closest(".ami-report-table").querySelector(".admin-actions");
    var ver = document.createElement("button");
    ver.type = "button";
    ver.className = "admin-icon-btn view";
    ver.title = "Visualizar a análise selecionada";
    ver.setAttribute("aria-label", "Visualizar a análise selecionada");
    ver.innerHTML = '<i class="fa-solid fa-eye" aria-hidden="true"></i>';
    acoes.prepend(ver);
    var marcadas = function () { return estado.rows.filter(function (linha) { return linha.querySelector("td:first-child input:checked"); }); };
    var desenhar = estado.draw;
    estado.draw = function () {
      desenhar();
      ver.disabled = marcadas().length !== 1;
      ver.title = ver.disabled ? "Selecione uma única análise para visualizar" : "Visualizar a análise selecionada";
    };
    function mostrar(item) {
      analiseGlobalExibida = item.id;
      dica.classList.add("is-hidden");
      var estatisticas = item.estatisticas_analise || {};
      var dados = Object.assign({}, estatisticas, {parcial: item.parcial, base_pesos: item.base_pesos || estatisticas.base_pesos, medida_tendencia_central: item.medida_tendencia_central || estatisticas.medida_tendencia_central, respostas_recebidas: item.respostas_recebidas ?? estatisticas.respostas_recebidas, convidados: item.convidados ?? estatisticas.convidados, calculado_em: item.calculado_em || estatisticas.calculado_em});
      var percentual = valor => Number(valor).toLocaleString("pt-BR", {style: "percent", maximumFractionDigits: 4});
      var coletivo = item.metodo_agregacao === "media_pesos_individuais";
      var porMedida = Boolean(coletivo && dados.pesos_locais && dados.medida_tendencia_central);
      var nomesMedida = {aritmetica: "média aritmética", geometrica: "média geométrica", mediana: "mediana", moda: "moda"};
      var base = dados.base_pesos === "brutos" ? "Pesos globais calculados só com o peso do critério (bruto, sem o peso da dimensão)"
        : "Pesos globais = peso da dimensão × peso do critério";
      var fonte = porMedida ? "Calculado com " + item.respostas_incluidas + " respostas, pela " + (nomesMedida[dados.medida_tendencia_central] || dados.medida_tendencia_central) + " dos índices." +
        (dados.observacoes_dimensoes != null ? " Observações: " + dados.observacoes_dimensoes + " de dimensões e " + dados.observacoes_criterios + " de critérios." : "")
        : coletivo ? "Média dos pesos globais de " + item.respostas_incluidas + " respostas completas e validadas."
        : dados.analise_dimensoes_id ? "Julgamento homologado das dimensões" : "Percentuais definidos pelo gestor";
      if (simples) {
        fonte = "Matriz consolidada a partir de " + item.respostas_incluidas + " respostas.";
        base = "Pesos obtidos diretamente da matriz consolidada, sem combinação entre dimensões e critérios";
      }
      var selo = "";
      if (dados.parcial) {
        selo = '<p class="form-help"><strong>Cálculo parcial:</strong> ' + dados.respostas_recebidas + " de " + dados.convidados +
          " participantes responderam até " + (dados.calculado_em ? new Date(dados.calculado_em).toLocaleString("pt-BR") : "o momento do cálculo") +
          ". Não pode ser homologado.</p>";
      } else {
        selo = '<p class="form-help"><strong>Cálculo final.</strong>' +
          (dados.prazo_encerrado ? " Prazo de preenchimento encerrado. Participantes sem resposta não impedem o cálculo final." : "") + "</p>";
      }
      detalhe.innerHTML = '<div class="ami-global-resultado"></div><p class="form-help">' + fonte + '</p><p class="form-help">' + base +
        (porMedida && dados.medida_tendencia_central ? " · medida: " + (nomesMedida[dados.medida_tendencia_central] || dados.medida_tendencia_central) : "") + '.</p>' + selo +
        (item.status === "homologada" ? analiseHomologadaAviso() :
          item.status === "calculada" && item.consistente && analysisMode === "edit" && !dados.parcial
            ? '<button type="button" class="btn btn-success" data-homologate-analysis="' + escapeHtml(item.id) + '">Homologar pesos globais</button>' : "") +
        (porMedida || simples ? ' <button type="button" class="btn btn-secondary" data-relatorio-pesos="' + escapeHtml(item.id) + '"><i class="fa-solid fa-file-pdf" aria-hidden="true"></i> <span>Baixar relatório (PDF)</span></button>' : "") +
        ' <button type="button" class="btn btn-secondary" data-csv-pesos><i class="fa-solid fa-file-csv" aria-hidden="true"></i> <span>Baixar CSV</span></button>';
      renderTabelaPesosGlobais(detalhe.querySelector(".ami-global-resultado"), item, dados, percentual);
      var csv = detalhe.querySelector("[data-csv-pesos]");
      csv.disabled = relatorioEmCurso || analysisSaving;
      csv.onclick = function () {
        if (porMedida || simples) { baixarCsvAnalise(item.id); return; }
        var estado = detalhe.querySelector("table").analysisControls;
        estado.exportCsv(estado.rows);
      };
      var relatorio = detalhe.querySelector("[data-relatorio-pesos]");
      if (relatorio) { relatorio.disabled = relatorioEmCurso || analysisSaving; relatorio.onclick = function () { baixarRelatorioPesosGlobais(item.id); }; }
      var button = detalhe.querySelector("[data-homologate-analysis]");
      if (button) {
        button.disabled = analysisSaving;
        button.onclick = function () { homologateAnalysis(button, "Confirmar esta composição como referência dos pesos globais dos critérios?"); };
      }
      estado.draw();
    }
    ver.onclick = function () {
      var linha = marcadas()[0];
      var item = linha && itens.find(function (a) { return a.id === linha.dataset.analiseGlobal; });
      if (!item) return;
      mostrar(item);
      detalhe.scrollIntoView({behavior: "smooth", block: "start"});
    };
    var anterior = itens.find(function (a) { return a.id === analiseGlobalExibida; });
    if (anterior) {
      var caixa = estado.rows.find(function (l) { return l.dataset.analiseGlobal === anterior.id; }).querySelector("td:first-child input");
      caixa.checked = true;
      mostrar(anterior);
    } else {
      analiseGlobalExibida = null;
      estado.draw();
    }
  }
  function renderConsolidatedAnalyses(items, homologadaId) {
    $("ami-analysis-consolidations").innerHTML = items.map(function (item) {
      var criteria = criteriosDoRegistro(analysisWorkspace, item);
      var official = item.id === homologadaId || item.status === "homologada";
      var local = JSON.stringify(criteria) !== JSON.stringify(analysisSource.ambiente.criterios);
      var dimensions = Array.from(new Set(criteria.map(criterionDimension).filter(Boolean))).join(" · ");
      var action = local ? '<p class="form-help">Pesos locais deste recorte. Não substituem os pesos da matriz inteira.</p>'
        : official ? analiseHomologadaAviso()
        : '<button type="button" class="btn btn-success" data-homologate-analysis="' + escapeHtml(item.id) + '" ' + (!item.consistente ? "disabled" : "") + '>Homologar análise</button>';
      var situacao = item.consistente ? "ok" : "nok";
      var cards = [[item.respostas_incluidas, "Respostas"], [fmtNumber(item.razao_consistencia), "RC"], [item.consistente ? "Dentro do limite" : "Acima do limite", "Consistência"]].map(function (card) {
        return '<div class="ami-metric-card is-' + situacao + '"><strong class="ami-metric-card__value">' + card[0] + '</strong><span>' + card[1] + '</span></div>';
      }).join("");
      return '<p class="ami-consolidated-identification">' + escapeHtml(item.nome) + (item.codigo ? ' · ' + escapeHtml(item.codigo) : '') + (dimensions ? ' · ' + escapeHtml(dimensions) : '') +
        '</p><div class="ami-kpis">' + cards + '</div><div class="ahp-collab-grid2 ami-consolidated-tables" data-equal-table-height><div><p class="sicard-table-label">Tabela dos pesos finais</p><div class="matriz-table-wrap"><table class="admin-table ami-stats-table"><thead><tr><th>Critério</th><th>Peso final</th></tr></thead><tbody>' +
        item.pesos_consolidados.map(function (w,i) { return '<tr><td>' + escapeHtml(criterionName(criteria[i], i)) + '</td><td>' + fmtNumber(w) + '</td></tr>'; }).join("") +
        '</tbody></table></div></div><div>' + analysisMatrixTable(item) + '</div></div>' + action +
        ' <button type="button" class="btn btn-secondary" data-relatorio-pesos="' + escapeHtml(item.id) + '"><i class="fa-solid fa-file-pdf" aria-hidden="true"></i> <span>Baixar relatório (PDF)</span></button>';
    }).join("") || '<p class="ami-empty">Nenhuma análise consolidada.</p>';
    $("ami-analysis-consolidations").querySelectorAll("table").forEach(SLTAnalysisTable);
    $("ami-analysis-consolidations").querySelectorAll("[data-relatorio-pesos]").forEach(function (button) {
      button.onclick = function () { baixarRelatorioPesosGlobais(button.dataset.relatorioPesos); };
    });
    $("ami-analysis-consolidations").querySelectorAll("[data-homologate-analysis]").forEach(function (button) {
      var message = analysisWorkspace.ambiente.modo_comparacao === "dimensoes"
        ? "Confirmar estes pesos como referência das dimensões desta matriz?"
        : "Confirmar esta análise como referência de pesos da rodada de análise?";
      button.addEventListener("click", function () { homologateAnalysis(button, message); });
    });
  }
  async function homologateAnalysis(button, message) {
      var ambienteId = analysisWorkspace.ambiente.id;
      if (button.disabled || analysisSaving || analysisMode !== "edit") return;
      analysisSaving = true;
      button.disabled = true;
      try {
        if (!(await ProcessFeedback.confirmar({title: "Homologar análise",
          message: message, confirmLabel: "Homologar"}))) return;
        await executarOperacao("Homologar análise", function () {
          return api("/api/ahp/comparacao-colaborativa/analises/" + button.dataset.homologateAnalysis + "/homologar", {method:"POST"});
        }, async function () {
          const data = await api("/api/ahp/comparacao-colaborativa/ambientes/" + encodeURIComponent(ambienteId) + "/espaco-analitico");
          if (analysisWorkspace.ambiente.id === ambienteId) renderAnalysisWorkspace(data, analysisScope);
        });
      } finally { analysisSaving = false; syncAnalysisMode(); }
  }
  function openAnalysisWorkspace(ambienteId, mode) {
    ambienteId = typeof ambienteId === "string" ? ambienteId : selectedId;
    if (!ambienteId || analysisSaving || analysisLoading) return;
    var request = ++analysisRequest;
    $("ami-analysis-workspace").inert = true;
    $("ami-analysis-feedback").textContent = "Carregando análise…";
    analysisLoading = true; syncViewButton();
    // O aviso só aparece se a carga passar de 250 ms, para não piscar em respostas rápidas.
    var aviso = null, temporizador = setTimeout(function () {
      aviso = Notify.loading("Respostas dos especialistas aos julgamentos AHP", "Carregando o espaço analítico…");
    }, 250);
    api("/api/ahp/comparacao-colaborativa/ambientes/" + encodeURIComponent(ambienteId) + "/espaco-analitico").then(function (data) {
      if (request !== analysisRequest) return;
      analysisMode = mode === "edit" ? "edit" : "view";
      analysisWorkspace = null;
      $("ami-analysis-feedback").textContent=""; renderAnalysisWorkspace(data);
    }).catch(function (e) {
      if (request === analysisRequest) {
        $("ami-analysis-feedback").textContent="";
        StatusFeedback.erro({title: "Não foi possível carregar o espaço analítico", message: e.message, status: e.status, method: e.method, url: e.url, body: e.body});
      }
    }).finally(function(){
      clearTimeout(temporizador); if (aviso) aviso.remove();
      analysisLoading = false; syncViewButton();
      if(request===analysisRequest)$("ami-analysis-workspace").inert=false;
    });
  }
  function setEnvironmentMode(mode) {
    environmentMode = mode;
    window.SICARDDivulgacao?.modo(mode);
    $("ami-create-status").hidden = mode === "create";
    SICARDEmailConvites.modo(mode);
    draftEditing = mode === "create";
    draftSnapshot = [];
    draftPage = 1;
    draftSelected.clear();
    $("ami-emails-filter-coluna").value = "";
    $("ami-emails-filter-valor").value = "";
    SLTTable.inversion($("ami-emails-filter-inverter"), false);
    var creating = mode === "create", editing = mode === "edit", readonly = mode === "view";
    if ($("ami-monitor-open-responses")) $("ami-open-public-responses").classList.toggle("is-hidden", editing);
    syncParticipationForm();
    ["ami-judgment-name", "ami-deadline", "ami-collaborator-name", "ami-emails", "ami-collaborator-instituicao", "ami-add-emails", "ami-select-all", "ami-delete-emails", "ami-criteria-matrix"].forEach(function (id) { if ($(id)) $(id).disabled = readonly; });
    $("ami-hierarchy").disabled = readonly || Boolean(activeSurfaceId);
    syncMatrixContext();
    if ($("ami-criteria-matrix") && activeSurfaceId) $("ami-criteria-matrix").disabled = true;
    $("ami-email-list").querySelectorAll("input").forEach(function (input) { input.disabled = readonly; });
    var submit = $("ami-create-form").querySelector('button[type="submit"]'); if (submit) submit.classList.toggle("is-hidden", !creating);
    syncEnvironmentEditButton();
    $("ami-environment-save").classList.toggle("is-hidden", !editing);
    $("ami-create-cancel").innerHTML = readonly ? '<i class="fas fa-xmark c-btn__icon"></i>Fechar visualização' : editing ? '<i class="fas fa-rotate-left c-btn__icon"></i>Cancelar edição' : "Cancelar";
    $("ami-create-section").classList.toggle("is-readonly", readonly);
    renderDraftEmails();
  }
  function isPublicDraft() { return $("ami-modo-participacao").value === "publico"; }
  function syncParticipationForm() {
    var publico = isPublicDraft(), creating = environmentMode === "create";
    $("ami-modo-participacao").disabled = !creating || Boolean(activeSurfaceId);
    if (publico) $("ami-modo-comparacao").value = "duas_etapas";
    $("ami-modo-comparacao").disabled = !creating || publico;
    $("ami-invited-participation").classList.toggle("is-hidden", publico);
    $("ami-public-participation-help").classList.toggle("is-hidden", !publico);
  }
  function showCreateSection() { if (environmentSaving || surfaceLoading) return; environmentId = null; activeSurfaceId = null; $("ami-create-form").reset(); setEnvironmentMode("create"); if (matrixPicker) matrixPicker.reset(); draftEmails = []; criteriaMatrix = null; criteriaMatrixFileBase64 = null; criteriaMatrixFileName = null; renderDraftEmails(); matrixSummary(""); $("ami-hierarchy-summary").textContent = ""; $("ami-create-status").className = "ami-empty"; $("ami-email-draft-card").classList.add("is-hidden"); $("ami-public-link-card").classList.add("is-hidden"); applySurfaceContext(); syncParticipationForm(); $("ami-create-section").classList.remove("is-hidden"); $("ami-deadline").focus(); $("ami-create-section").querySelector(".ami-environment-title").scrollIntoView({ behavior: "smooth", block: "start" }); }
  function hideCreateSection() { $("ami-create-section").classList.add("is-hidden"); $("ami-create-feedback").textContent = ""; setEnvironmentMode("create"); }
  function dateInputValue(value) { if (!value) return ""; var date = new Date(value), parts = new Intl.DateTimeFormat("en-CA", { timeZone: "America/Sao_Paulo", year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(date).reduce(function (result, part) { result[part.type] = part.value; return result; }, {}); return parts.year + "-" + parts.month + "-" + parts.day; }
  // item: [rótulo, valor, ajuda, ícone, rótulo de status]. Com status, o ícone usa a cor da paleta de status do AHP.
  function statusCardHtml(item) {
    var tom = item[4] && window.SicardAhpStatus ? SicardAhpStatus.atributo(item[4]) : "";
    return '<article class="ami-status-card"><span><i class="fas ' + item[3] + '"' + tom + ' aria-hidden="true"></i> ' + item[0] + '</span><strong>' + escapeHtml(item[1]) + '</strong>' + (item[2] ? '<small>' + item[2] + '</small>' : '') + '</article>';
  }
  function viewSelectedEnvironment() {
    var judgment = julgamentos.find(function (j) { return j.id === environmentId; }) || selectedRecord(); if (!judgment || modo !== "espaco") return;
    environmentId = judgment.id;
    activeSurfaceId = judgment.superficie_id || null;
    matrixPicker.reset();
    if (!activeSurfaceId && judgment.matriz_id) matrixPicker.choose(judgment.matriz_id);
    $("ami-judgment-name").value = judgment.nome || "Julgamento " + judgment.id;
    $("ami-deadline").value = dateInputValue(judgment.valido_ate);
    var option = Array.from($("ami-hierarchy").options).find(function (item) { return item.dataset.hierarquizacaoId === String(judgment.hierarquizacao_id || ""); });
    $("ami-hierarchy").value = option ? option.value : "";
    $("ami-hierarchy-summary").textContent = judgment.hierarquizacao_nome || judgment.hierarquizacao_codigo || "Configuração vinculada ao julgamento";
    criteriaMatrix = { linhas: judgment.criterios || [] };
    criteriaMatrixFileBase64 = null; criteriaMatrixFileName = judgment.arquivo_matriz_nome || null;
    matrixSummary((judgment.criterios || []).length + " critério(s) armazenado(s) neste julgamento" + (criteriaMatrixFileName ? " · " + criteriaMatrixFileName : "") + ".");
    draftEmails = collaboratorList(judgment);
    $("ami-modo-participacao").value = judgment.modo_participacao || "convite";
    $("ami-modo-comparacao").value = judgment.modo_comparacao || "todos";
    renderDimensionOptions();
    renderDraftEmails(); setEnvironmentMode("view");
    $("ami-create-status").className = "ami-status-cards";
    $("ami-create-status").innerHTML = [
      ["Situação", statusLabel(judgment.status), "Estado atual do julgamento", "fa-circle-info", statusLabel(judgment.status)],
      ["Data limite", deadlineLabel(judgment.valido_ate), "Prazo para envio das respostas", "fa-calendar-days"],
      ["Participação", String(judgment.total_respostas || 0) + " de " + String(totalParticipantes(judgment)), participacaoPublica(judgment) ? "Respostas recebidas / inscritos" : "Respostas recebidas / colaboradores convidados", "fa-users"]
    ].map(statusCardHtml).join("");
    renderParticipationAccess(judgment); $("ami-create-feedback").textContent = "Visualização somente leitura do registro selecionado.";
    $("ami-create-section").classList.remove("is-hidden"); $("ami-create-section").querySelector(".ami-environment-title").scrollIntoView({ behavior: "smooth", block: "start" });
  }
  function editSelectedEnvironment() {
    if (modo !== "espaco" || selectedIds.size !== 1 || !selectedRecord() || editingId) return;
    var judgment = selectedRecord();
    environmentId = judgment.id; viewSelectedEnvironment();
    setEnvironmentMode("edit");
    if (participacaoPublica(judgment)) SICARDEmailConvites.mostrarPublico(judgment, render);
    $("ami-create-feedback").textContent = isPublicDraft() ? "Edite o nome e a data limite. Ao salvar um prazo futuro, a coleta será reaberta com o mesmo link." : "Edite o nome, a data limite e os colaboradores. A matriz é imutável: para utilizar outra, crie um novo julgamento. Ao salvar um prazo futuro, a coleta será reaberta e os convites poderão ser reenviados.";
    $("ami-deadline").focus();
  }
  function saveSelectedEnvironment() {
    var judgment = julgamentos.find(function (j) { return j.id === environmentId; }), feedbackNode = $("ami-create-feedback");
    if (!judgment || environmentMode !== "edit" || environmentSaving) return;
    if (!$("ami-judgment-name").value.trim()) { avisarFormulario("Informe o nome do julgamento.", feedbackNode, $("ami-judgment-name")); return; }
    if (!isPublicDraft() && draftEditing) { avisarFormulario("Confirme a lista de colaboradores antes de salvar o julgamento.", feedbackNode, $("ami-confirm-emails")); return; }
    if (!isPublicDraft() && !draftEmails.length) { avisarFormulario("Adicione ao menos um colaborador à lista.", feedbackNode, $("ami-emails")); return; }
    if (!$("ami-deadline").value) { avisarFormulario("Informe a data limite da coleta.", feedbackNode, $("ami-deadline")); return; }
    if (Date.parse(deadlineEndOfDay()) <= Date.now()) { avisarFormulario("A data limite já venceu. Escolha uma nova data para reabrir o período de colaboração.", feedbackNode, $("ami-deadline")); return; }
    feedbackNode.textContent = "Salvando alterações…";
    environmentSaving = true; $("ami-environment-save").disabled = true;
    var updatePayload = { nome: $("ami-judgment-name").value.trim(), valido_ate: deadlineEndOfDay() };
    if (!isPublicDraft()) updatePayload.convites = draftEmails.map(invitePayload);
    if ($("ami-deadline").value === dateInputValue(judgment.valido_ate) && judgment.status === "ativa") delete updatePayload.valido_ate;
    if (judgment.status !== "ativa") updatePayload.reabrir = true;
    executarOperacao("Salvar julgamento", function () {
      return api("/api/ahp/comparacao-colaborativa/ambientes/" + encodeURIComponent(judgment.id), { method: "PATCH", body: JSON.stringify(updatePayload) });
    }, function (updated) {
      var index = julgamentos.findIndex(function (item) { return item.id === updated.id; });
      if (index >= 0) julgamentos[index] = updated;
      selectedIds.clear(); selectedIds.add(updated.id); updateSelectedId(); render(); viewSelectedEnvironment();
      $("ami-create-feedback").textContent = "Alterações salvas no banco com sucesso.";
    }).finally(function () { environmentSaving = false; updateDraftControls(); });
  }
  function parseEmails(value) { return Array.from(new Set(value.split(/[\n,;]+/).map(function (v) { return v.trim().toLowerCase(); }).filter(Boolean))); }
  function deadlineLabel(value) { if (!value) return ""; return new Date(value).toLocaleDateString("pt-BR", { timeZone: "America/Sao_Paulo" }); }
  function endOfDayIso(value) { if (!value) return null; var parts = value.split("-").map(Number); return new Date(parts[0], parts[1] - 1, parts[2], 23, 59, 59, 0).toISOString(); }
  function formatDeadline() { var value = $("ami-deadline").value; return value ? deadlineLabel(endOfDayIso(value)) : "Defina a data limite"; }
  function deadlineEndOfDay() { return endOfDayIso($("ami-deadline").value); }
  function persistentPublicUrl(judgment) {
    if (!judgment || !judgment.url_publica) return "";
    try { var url = new URL(String(judgment.url_publica), location.origin); return /^https?:$/.test(url.protocol) && /\/public\/analise-multicriterio\/(?:(?:formulario-comparacao-pareada|participar)\/)?[^/]+\/?$/.test(url.pathname) ? url.href : ""; }
    catch (_error) { return ""; }
  }
  function renderEmailRecipients(judgment) {
    var recipient = $("ami-email-preview-recipient"), previous = recipient.value;
    recipient.replaceChildren();
    (judgment.convites || []).forEach(function (invite) { recipient.add(new Option((invite.nome || invite.email) + " · " + invite.email, invite.email)); });
    if (Array.from(recipient.options).some(function (option) { return option.value === previous; })) recipient.value = previous;
  }
  function renderEmailDraft(judgment) {
    renderEmailRecipients(judgment);
    var card = $("ami-email-draft-card"), url = persistentPublicUrl(judgment);
    card.classList.remove("is-hidden");
    SICARDEmailConvites.mostrar(judgment, url);
  }
  function renderParticipationAccess(judgment) {
    var publico = participacaoPublica(judgment);
    if ($("ami-monitor-open-responses")) $("ami-monitor-open-responses").href = responsesUrl(judgment);
    $("ami-public-link-card").classList.toggle("is-hidden", !publico);
    $("ami-email-draft-card").classList.toggle("is-hidden", publico);
    if (publico) {
      var url = actionLinks(judgment).public;
      $("ami-public-link").value = url;
      $("ami-open-public-link").href = url;
      $("ami-open-public-responses").href = responsesUrl(judgment);
      if ($("ami-open-reminders")) $("ami-open-reminders").href = appUrl("restrict", "/analise-multicriterio/central-lembretes?") + new URLSearchParams({julgamento: judgment.id});
      window.SICARDDivulgacao?.abrir(judgment, $("ami-public-link").value, api);
    } else {
      window.SICARDDivulgacao?.fechar();
      renderEmailDraft(judgment);
    }
  }
  function renderDraftEmails() {
    $("ami-collaborator-list-section").hidden = isPublicDraft() || !draftEmails.length;
    var column = $("ami-emails-filter-coluna").value, valueSelect = $("ami-emails-filter-valor");
    var rows = draftEmails.map(function (item, index) { return { item: item, index: index }; });
    var existentes = new Set(draftEmails);
    draftSelected.forEach(function (item) { if (!existentes.has(item)) draftSelected.delete(item); });
    SLTTable.values(valueSelect, rows, function (row) { return draftValue(row, column); });
    valueSelect.disabled = !column;
    rows = sortDrafts(rows.filter(draftMatchesFilter));
    var result = SLTTable.paginate('ami-emails-pagination', rows, draftPage, function (page) { draftPage = page; renderDraftEmails(); });
    draftPage = result.page; draftVisibleCount = result.rows.length;
    $("ami-email-list").innerHTML = result.rows.length ? result.rows.map(function (row) {
      var convite = row.item, index = row.index;
      return '<tr><td class="col-select ahp-collab-chk-col"><input type="checkbox" data-draft-index="' + index + '" aria-label="Selecionar ' + escapeHtml(convite.email) + '"' + (draftSelected.has(convite) ? ' checked' : '') + '></td><td>' + escapeHtml(draftValue(row, 'nome')) + '</td><td>' + escapeHtml(convite.email) + '</td><td>' + escapeHtml(draftValue(row, 'instituicao')) + '</td><td>' + escapeHtml(draftValue(row, 'dimensoes')) + '</td><td>' + escapeHtml(formatDeadline()) + '</td></tr>';
    }).join("") : '<tr><td colspan="6" class="ami-empty">Nenhum colaborador encontrado.</td></tr>';
    $("ami-email-list").querySelectorAll("[data-draft-index]").forEach(function (checkbox) {
      checkbox.addEventListener("change", function () {
        var item = draftEmails[Number(checkbox.dataset.draftIndex)];
        if (checkbox.checked) draftSelected.add(item); else draftSelected.delete(item);
        updateDraftControls();
      });
    });
    if (draftEditing && environmentMode !== "view") {
      $("ami-email-list").querySelectorAll("tr").forEach(function (row) {
        var checkbox = row.querySelector('[data-draft-index]');
        if (!checkbox) return;
        var index = Number(checkbox.dataset.draftIndex);
        if (!draftEmails[index]) return;
        Object.entries({nome: "Nome", email: "E-mail", instituicao: "Instituição"}).forEach(function ([key, label], column) {
          var input = document.createElement("input");
          input.type = key === "email" ? "email" : "text";
          input.maxLength = {nome: 200, email: 320, instituicao: 300}[key];
          input.value = draftEmails[index][key] || "";
          input.className = "ami-collaborator-cell";
          input.setAttribute("aria-label", label + " do colaborador " + (index + 1));
          input.addEventListener("input", function () { draftEmails[index][key] = input.value; });
          row.cells[column + 1].replaceChildren(input);
        });
      });
    }
    updateDraftControls();
  }
  function draftValue(row, column) {
    if (column === 'nome') return row.item.nome || 'Colaborador ' + (row.index + 1);
    if (column === 'email') return row.item.email;
    if (column === 'instituicao') return row.item.instituicao || "\u2014";
    if (column === 'prazo') return formatDeadline();
    if (column === 'dimensoes') return row.item.dimensoes ? row.item.dimensoes.join(" · ") || "Sem atribuição" : "Todos";
    return '';
  }
  function draftMatchesFilter(row) {
    var column = $("ami-emails-filter-coluna").value, value = $("ami-emails-filter-valor").value;
    return SLTTable.matches('ami-emails-filter', draftValue(row, column) === value, Boolean(column && value));
  }
  function draftsFiltrados() {
    return draftEmails.filter(function (item, index) { return draftMatchesFilter({ item: item, index: index }); });
  }
  function updateDraftControls() {
    syncEnvironmentEditButton();
    var publico = isPublicDraft(), editing = !publico && draftEditing && environmentMode !== "view";
    $("ami-cancel-emails").disabled = !editing;
    ["ami-collaborator-name", "ami-emails", "ami-collaborator-instituicao", "ami-add-emails", "ami-import-collaborators"].forEach(function (id) { $(id).disabled = publico || environmentMode === "view" || environmentSaving; });
    $("ami-open-collaborators").disabled = environmentSaving || !draftEmails.length;
    $("ami-dimension-options").querySelectorAll("input").forEach(function (input) { input.disabled = environmentMode === "view" || environmentSaving; });
    $("ami-confirm-emails").disabled = !editing || !draftEmails.length;
    $("ami-edit-emails").disabled = editing || environmentMode === "view";
    $("ami-delete-emails").disabled = !editing || !draftSelected.size;
    var boxes = $("ami-email-list").querySelectorAll("[data-draft-index]");
    boxes.forEach(function (box) { box.disabled = !editing; });
    var filtrados = draftsFiltrados();
    $("ami-select-all").disabled = !editing || !filtrados.length;
    $("ami-select-all").checked = filtrados.length > 0 && filtrados.every(function (item) { return draftSelected.has(item); });
    $("ami-select-all").indeterminate = !$("ami-select-all").checked && filtrados.some(function (item) { return draftSelected.has(item); });
    SLTTable.summary('ami-emails-count', draftSelected.size, draftVisibleCount, draftEmails.length);
    $("ami-create-form").querySelector('button[type="submit"]').disabled = environmentSaving || (!publico && !draftEmails.length);
    $("ami-environment-save").disabled = environmentSaving || (!publico && (draftEditing || !draftEmails.length));
  }
  function addDraftEmails() {
    if (environmentMode === "view" || environmentSaving) return;
    var nome = normalizeCollaboratorName($("ami-collaborator-name").value);
    var email = $("ami-emails").value.trim().toLowerCase();
    if (!nome) { avisarFormulario("Informe o nome do colaborador.", $("ami-create-feedback"), $("ami-collaborator-name")); return; }
    if (!/^[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+$/.test(email) || !$("ami-emails").validity.valid) {
      avisarFormulario("Informe um e-mail válido para o colaborador.", $("ami-create-feedback"), $("ami-emails")); return;
    }
    if (draftEmails.some(function (item) { return item.email.toLowerCase() === email; })) {
      avisarFormulario("Este e-mail já está na lista de colaboradores.", $("ami-create-feedback"), $("ami-emails")); return;
    }
    if (!draftEditing) { draftSnapshot = draftEmails.map(function (item) { return Object.assign({}, item); }); draftEditing = true; }
    var dimensions = Array.from($("ami-dimension-options").querySelectorAll("input:checked")).map(function (input) { return input.value; });
    if (!activeSurfaceId && !collaboratorHasPairs(dimensionGroups(), dimensions)) {
      avisarFormulario(collaboratorScopeError(nome), $("ami-create-feedback")); return;
    }
    var instituicao = $("ami-collaborator-instituicao").value.trim();
    draftEmails.push({nome: nome, email: email, ...(instituicao ? {instituicao} : {}), ...(!activeSurfaceId ? {dimensoes: dimensions} : {})});
    $("ami-collaborator-name").value = "";
    $("ami-emails").value = "";
    $("ami-collaborator-instituicao").value = "";
    $("ami-create-feedback").textContent = "";
    $("ami-emails-feedback").textContent = "Colaborador adicionado. Confirme a lista ao terminar.";
    renderDraftEmails();
    $("ami-collaborator-name").focus();
  }
  function normalizeImportHeader(value) {
    return String(value == null ? "" : value).normalize("NFD").replace(/[\u0300-\u036f]/g, "").trim().toLowerCase().replace(/[^a-z0-9]+/g, " ");
  }
  function importRowsFromGrid(grid, firstRow) {
    var rows = (grid || []).map(function (cells, index) { return { cells: cells, linha: index + firstRow }; })
      .filter(function (row) { return Array.isArray(row.cells) && row.cells.some(function (cell) { return String(cell == null ? "" : cell).trim(); }); });
    if (!rows.length) throw new Error("O arquivo está vazio.");
    var headers = rows[0].cells.map(normalizeImportHeader);
    var nameAliases = ["nome", "nome do colaborador", "colaborador", "nome completo", "nome do participante", "destinatario", "nome do destinatario"],
      emailAliases = ["email", "e mail", "e mail valido", "email valido", "email do colaborador", "e mail do colaborador", "e mail colaborador", "e mail do destinatario"];
    var nameIndex = headers.findIndex(function (header) { return nameAliases.includes(header); });
    var emailIndex = headers.findIndex(function (header) { return emailAliases.includes(header); });
    var hasHeader = nameIndex >= 0 && emailIndex >= 0;
    if (!hasHeader) { nameIndex = 0; emailIndex = 1; }
    var instituicaoIndex = hasHeader ? headers.findIndex(function (header) {
      return ["instituicao", "instituicao vinculada", "instituicao do colaborador", "organizacao", "orgao"].includes(header);
    }) : 2;
    return rows.slice(hasHeader ? 1 : 0).map(function (row) {
      return { nome: String(row.cells[nameIndex] ?? "").trim(), email: String(row.cells[emailIndex] ?? "").trim().toLowerCase(),
        instituicao: String(row.cells[instituicaoIndex] ?? "").trim(), linha: row.linha };
    }).filter(function (item) { return item.nome || item.email; });
  }
  function collaboratorsFromGrid(grid, firstRow = 1) {
    var rows = importRowsFromGrid(grid, firstRow), invalid = rows.filter(function (item) { return !item.nome || !/^[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+$/.test(item.email); });
    if (!rows.length) throw new Error("Nenhum colaborador foi encontrado no arquivo.");
    if (invalid.length) throw new Error("Informe um nome e o e-mail correspondente nas linhas " + invalid.slice(0, 8).map(function (item) { return item.linha; }).join(", ") + (invalid.length > 8 ? "…" : "") + ".");
    if (rows.some(function (item) { return item.instituicao.length > 300; })) throw new Error("A instituição deve ter até 300 caracteres.");
    return rows.map(function (item) { return { nome: item.nome, email: item.email, ...(item.instituicao ? {instituicao: item.instituicao} : {}) }; });
  }
  function spreadsheetImportSources(workbook) {
    var parser = new DOMParser(), decoder = new TextDecoder();
    function part(path) {
      var content = workbook.files?.[path]?.content;
      return content && parser.parseFromString(decoder.decode(content), "application/xml");
    }
    function relatedParts(path, type) {
      var slash = path.lastIndexOf("/") + 1;
      var relationships = part(path.slice(0, slash) + "_rels/" + path.slice(slash) + ".rels");
      return new Map(Array.from(relationships?.getElementsByTagNameNS("*", "Relationship") || [])
        .filter(function (element) { return element.getAttribute("Type")?.endsWith("/" + type) && element.getAttribute("TargetMode") !== "External"; })
        .map(function (element) {
          var base = new URL(path, "https://xlsx.invalid/");
          return [element.getAttribute("Id"), new URL(element.getAttribute("Target"), base).pathname.slice(1)];
        }));
    }
    // As tabelas nomeadas do XLSX descrevem intervalos dentro das células já lidas pelo SheetJS.
    var workbookPath = relatedParts("", "officeDocument").values().next().value;
    var sheetPaths = workbookPath ? relatedParts(workbookPath, "worksheet") : new Map();
    function source(label, sheet, range, totals = 0) {
      return { label: label, read: function () {
        if (!range) return collaboratorsFromGrid([]);
        var grid = XLSX.utils.sheet_to_json(sheet, { header: 1, defval: "", range: range });
        if (totals > 0) grid = grid.slice(0, -totals);
        return collaboratorsFromGrid(grid, XLSX.utils.decode_range(range).s.r + 1);
      } };
    }
    return workbook.SheetNames.flatMap(function (name, index) {
      var sheet = workbook.Sheets[name], path = sheetPaths.get(workbook.Workbook?.Sheets?.[index]?.id);
      var tables = path ? Array.from(relatedParts(path, "table").values(), function (tablePath) {
        var table = part(tablePath)?.documentElement;
        var displayName = table?.getAttribute("displayName"), range = table?.getAttribute("ref");
        return displayName && range && source("Tabela: " + displayName + " (" + name + ")", sheet, range, Number(table.getAttribute("totalsRowCount")));
      }).filter(Boolean) : [];
      if (workbook.SheetNames.length === 1 && tables.length === 1) return tables;
      return [source("Aba: " + name, sheet, sheet?.["!ref"]), ...tables];
    });
  }
  async function readCollaboratorFile(file) {
    var extension = (file.name.split(".").pop() || "").toLowerCase(), grid;
    if (["xlsx", "xls"].includes(extension)) {
      if (!window.XLSX) throw new Error("A biblioteca de planilhas não foi carregada.");
      var workbook = XLSX.read(await file.arrayBuffer(), { type: "array", bookFiles: extension === "xlsx" });
      return spreadsheetImportSources(workbook);
    } else if (extension === "json") {
      var data = JSON.parse(await file.text());
      if (!Array.isArray(data)) throw new Error("O JSON deve conter uma lista de colaboradores.");
      if (data.every(function (row) { return row && !Array.isArray(row) && typeof row === "object"; })) {
        var keys = Array.from(new Set(data.flatMap(function (row) { return Object.keys(row); })));
        grid = [keys].concat(data.map(function (row) { return keys.map(function (key) { return row[key]; }); }));
      } else grid = data;
    } else {
      var text = (await file.text()).replace(/^\uFEFF/, ""), lines = text.split(/\r?\n/);
      var firstLine = lines.find(function (line) { return line.trim(); }) || "";
      var delimiters = ["\t", ";", ","], delimiter = delimiters.sort(function (a, b) { return firstLine.split(b).length - firstLine.split(a).length; })[0];
      grid = lines.map(function (line) { return line.split(delimiter).map(function (cell) { return cell.trim().replace(/^(["'])(.*)\1$/, "$2"); }); });
    }
    return [{ read: function () { return collaboratorsFromGrid(grid); } }];
  }
  function showImportModal(title, choosingSource, trigger) {
    var modal = $("ami-import-modal");
    importTrigger = trigger;
    $("ami-import-title").textContent = title;
    modal.setAttribute("aria-describedby", choosingSource ? "ami-import-source-description" : "ami-import-description");
    $("ami-import-source-form").classList.toggle("is-hidden", !choosingSource);
    $("ami-import-preview").classList.toggle("is-hidden", choosingSource);
    modal.hidden = false;
    modal.classList.remove("is-hidden");
  }
  async function previewCollaboratorSource(source, trigger, divulgacao = false, escolher = false) {
    var judgmentId = environmentId, mode = environmentMode;
    var collaborators = await source.read();
    if (divulgacao && environmentId === judgmentId && environmentMode === mode) await SICARDDivulgacao.atualizarDestinatarios();
    if (environmentId !== judgmentId || environmentMode !== mode || (escolher && importTrigger !== trigger)) return;
    if (!collaborators.length) throw new Error("A lista selecionada está vazia.");
    var groups = divulgacao || activeSurfaceId ? new Map() : dimensionGroups();
    collaborators.forEach(function (item) { item.dimensoes = groups.size ? [] : null; });
    $("ami-import-source-form").onsubmit = null;
    openCollaboratorPreview(collaborators, groups, divulgacao ? "divulgacao" : "file", trigger);
  }
  function chooseCollaboratorSource(sources, trigger, divulgacao = false, cadastrada = false) {
    var select = $("ami-import-source"), feedback = $("ami-import-source-feedback");
    select.replaceChildren(new Option("Selecione…", ""));
    sources.forEach(function (source, index) { select.add(new Option(source.label, index)); });
    $("ami-import-source-continue").disabled = true;
    feedback.textContent = "";
    $("ami-import-source-label").textContent = cadastrada ? "Lista cadastrada" : "Aba ou tabela";
    $("ami-import-source-description").textContent = cadastrada ? "Escolha uma lista reutilizável ou de outro julgamento." : "Escolha a aba ou tabela que contém a lista de colaboradores.";
    select.disabled = false;
    $("ami-import-source-form").onsubmit = async function (event) {
      event.preventDefault();
      if (!select.value || select.disabled) return;
      select.disabled = true;
      $("ami-import-source-continue").disabled = true;
      try { await previewCollaboratorSource(sources[Number(select.value)], trigger, divulgacao, true); }
      catch (error) { if (importTrigger === trigger) feedback.textContent = error.message; }
      finally {
        if (importTrigger === trigger) {
          select.disabled = false;
          $("ami-import-source-continue").disabled = !select.value;
        }
      }
    };
    showImportModal(cadastrada ? "Selecionar lista existente" : "Selecionar aba ou tabela", true, trigger);
    select.focus();
  }
  function bindCollaboratorFile(fileInput, trigger, feedback, divulgacao = false) {
    fileInput.addEventListener("change", async function () {
      var file = fileInput.files[0], judgmentId = environmentId, mode = environmentMode;
      if (!file) return;
      function current() { return fileInput.files[0] === file && environmentId === judgmentId && environmentMode === mode; }
      try {
        var sources = await readCollaboratorFile(file);
        if (!current() || trigger.disabled) return;
        feedback.textContent = "";
        if (!sources.length) throw new Error("Nenhuma aba ou tabela foi encontrada no arquivo.");
        if (sources.length === 1) await previewCollaboratorSource(sources[0], trigger, divulgacao);
        else chooseCollaboratorSource(sources, trigger, divulgacao);
      } catch (error) {
        if (!current()) return;
        fileInput.value = "";
        avisarFormulario(error.message, feedback, trigger);
      }
    });
  }
  function closeImportModal() {
    if (environmentSaving) return;
    $("ami-import-modal").classList.add("is-hidden");
    $("ami-import-modal").hidden = true;
    $("ami-import-source-form").onsubmit = null;
    importedCollaborators = []; importPage = 1; $("ami-collaborator-file").value = "";
    if ($("ami-divulgacao-arquivo")) $("ami-divulgacao-arquivo").value = "";
    importTrigger?.focus();
    importTrigger = null;
  }
  function resetImportFilters() {
    importPage = 1;
    $("ami-import-filter-coluna").value = "";
    $("ami-import-filter-valor").value = "";
    SLTTable.inversion($("ami-import-filter-inverter"), false);
  }
  function markImportDuplicates(rows, divulgacao) {
    var existing = new Set(divulgacao ? [] : draftEmails.map(function (item) { return item.email.trim().toLowerCase(); }));
    var seen = new Set();
    rows.forEach(function (item) {
      var email = item.email.trim().toLowerCase();
      var motivo = divulgacao ? SICARDDivulgacao.motivoDuplicata(email) : (existing.has(email) ? "Já está na lista de colaboradores" : "");
      item.duplicate = motivo || (seen.has(email) ? "E-mail repetido na lista importada" : "");
      if (item.duplicate) item.selected = false;
      seen.add(email);
    });
  }
  function importHasDuplicates() {
    return importedCollaborators.some(function (item) { return item.duplicate; });
  }
  function removeImportDuplicates() {
    if (environmentSaving || !importHasDuplicates()) return;
    importedCollaborators = importedCollaborators.filter(function (item) { return !item.duplicate; });
    resetImportFilters();
    renderImportedCollaborators();
    $("ami-import-feedback").textContent = importedCollaborators.length
      ? (importSource === "divulgacao" ? "Duplicatas excluídas da prévia. Confira os destinatários restantes." : "Duplicatas excluídas da prévia. Atribua os grupos de critérios aos colaboradores restantes.")
      : "Todos os registros eram duplicados. Nenhum colaborador pode ser importado deste arquivo.";
    ($("ami-import-list").querySelector("[data-import-scope-row]") || $("ami-import-close")).focus();
  }
  function openCollaboratorPreview(rows, groups, source, trigger, readOnly = false) {
    var divulgacao = source === "divulgacao";
    importedCollaborators = rows.map(function (item) {
      return { ...item, dimensoes: item.dimensoes ?? null, selected: true };
    });
    if (source === "file" || divulgacao) markImportDuplicates(importedCollaborators, divulgacao);
    importGroups = julgaTodasDimensoes() ? [] : Array.from(groups.keys());
    importSource = source;
    importReadOnly = readOnly;
    var description = "Marque os grupos por colaborador. Todos inclui a matriz completa. Use o cabeçalho para aplicar aos registros filtrados.";
    $("ami-import-description").textContent = readOnly ? "Consulte os colaboradores e seus grupos de critérios. Todos indica a matriz completa."
      : divulgacao ? "Confira os contatos e confirme os selecionados para incluí-los no rascunho de convidados."
        : description + (source === "file" ? " Selecione uma matriz para atribuir grupos específicos." : " Confirme para aplicar os grupos aos colaboradores selecionados.");
    $("ami-import-confirm").classList.toggle("is-hidden", readOnly);
    var confirmLabel = divulgacao ? "Confirmar destinatários" : source === "file" ? "Confirmar importação" : "Confirmar lista de colaboradores";
    $("ami-import-confirm").setAttribute("aria-label", confirmLabel);
    $("ami-import-confirm").title = confirmLabel;
    var closeLabel = readOnly ? "Fechar lista de colaboradores" : "Cancelar importação ou edição";
    $("ami-import-cancel").setAttribute("aria-label", closeLabel);
    $("ami-import-cancel").title = closeLabel;
    $("ami-import-feedback").textContent = "";
    var duplicateCount = importedCollaborators.filter(function (item) { return item.duplicate; }).length;
    if (duplicateCount) {
      $("ami-import-feedback").textContent = (duplicateCount === 1 ? "Há 1 registro duplicado" : "Há " + duplicateCount + " registros duplicados") + (divulgacao ? ". Use Excluir duplicatas antes de confirmar." : ". Use Excluir duplicatas para liberar a atribuição dos grupos.");
    }
    resetImportFilters();
    $("ami-import-filter-coluna").querySelector('option[value="dimensoes"]').hidden = divulgacao;
    renderImportHeaders();
    showImportModal(divulgacao ? "Prévia da lista de divulgação" : "Prévia da lista de colaboradores", false, trigger);
    renderImportedCollaborators();
    $("ami-import-close").focus();
  }
  function openSavedCollaborators(judgment, trigger) {
    if (environmentSaving) return;
    if (participacaoPublica(judgment)) { location.assign(responsesUrl(judgment)); return; }
    var groups = judgment.superficie_id ? new Map() : dimensionGroups({ linhas: judgment.criterios || [] });
    openCollaboratorPreview(collaboratorList(judgment), groups, "list", trigger, true);
  }
  function importScopeChecked(item, group) {
    return item.dimensoes === null || item.dimensoes.includes(group);
  }
  function setImportScope(item, column, checked) {
    if (column === importGroups.length) {
      item.dimensoes = checked ? null : [];
      return;
    }
    var assigned = importGroups.filter(function (group, index) {
      return index === column ? checked : importScopeChecked(item, group);
    });
    item.dimensoes = assigned.length === importGroups.length ? null : assigned;
  }
  function importRows() {
    return importedCollaborators.map(function (item, index) { return { item: item, index: index }; });
  }
  function renderImportHeaders() {
    var header = $("ami-import-headers");
    var identityHeaders = Array.from(header.cells).slice(1, 4).map(function (previous) {
      var cell = document.createElement("th");
      cell.scope = "col";
      cell.textContent = previous.textContent.trim().replace(/\s+/g, " ");
      return cell;
    });
    header.replaceChildren(header.cells[0], ...identityHeaders);
    (importSource === "divulgacao" ? [] : importGroups.concat("Todos")).forEach(function (name, column) {
      var cell = document.createElement("th"), box = document.createElement("input");
      cell.scope = "col";
      cell.className = "ami-import-scope";
      box.type = "checkbox";
      box.dataset.importScopeColumn = column;
      var label = column === importGroups.length ? "Atribuir todos os grupos" : "Atribuir " + name;
      box.setAttribute("aria-label", label + " a todos os colaboradores filtrados");
      box.addEventListener("change", function () {
        filteredImportRows(importRows()).forEach(function (row) { setImportScope(row.item, column, box.checked); });
        $("ami-import-feedback").textContent = "";
        renderImportedCollaborators();
      });
      cell.append(name, box);
      header.append(cell);
    });
  }
  function filteredImportRows(rows) {
    var column = $("ami-import-filter-coluna").value, value = $("ami-import-filter-valor").value;
    return rows.filter(function (row) { return SLTTable.matches("ami-import-filter", draftValue(row, column) === value, Boolean(column && value)); });
  }
  function renderImportedCollaborators() {
    var rows = importRows(), scopeColumns = importSource === "divulgacao" ? [] : importGroups.concat("Todos");
    var hasDuplicates = importHasDuplicates(), assignmentDisabled = importReadOnly || environmentSaving || hasDuplicates;
    $("ami-import-remove-duplicates").classList.toggle("is-hidden", !hasDuplicates);
    $("ami-import-remove-duplicates").disabled = environmentSaving;
    var column = $("ami-import-filter-coluna").value, valueSelect = $("ami-import-filter-valor");
    SLTTable.values(valueSelect, rows, function (row) { return draftValue(row, column); });
    valueSelect.disabled = !column;
    var filtered = sortImport(filteredImportRows(rows));
    var result = SLTTable.paginate("ami-import-pagination", filtered, importPage, function (page) { importPage = page; renderImportedCollaborators(); });
    importPage = result.page;
    $("ami-import-list").innerHTML = result.rows.map(function (row) {
      var item = row.item;
      var scopes = scopeColumns.map(function (name, column) {
        var checked = importScopeChecked(item, importGroups[column]);
        var label = column === importGroups.length ? "Todos os grupos" : name;
        return '<td class="ami-import-scope"><input type="checkbox" data-import-scope-row="' + row.index + '" data-import-scope-column="' + column + '"' + (checked ? ' checked' : '') + ' aria-label="' + escapeHtml([label, item.nome, item.email].filter(Boolean).join(" · ")) + '"></td>';
      }).join("");
      var duplicateNote = item.duplicate ? '<strong class="ami-import-duplicate">Duplicata · ' + escapeHtml(item.duplicate) + '</strong>' : '';
      return '<tr><td class="col-select"><input type="checkbox" data-import-select="' + row.index + '" ' + (item.selected ? "checked" : "") + ' aria-label="Selecionar ' + escapeHtml(item.nome + " · " + item.email) + '"></td><td>' + escapeHtml(item.nome) + '</td><td>' + escapeHtml(item.email) + duplicateNote + '</td><td>' + escapeHtml(draftValue(row, "instituicao")) + '</td>' + scopes + '</tr>';
    }).join("") || '<tr><td colspan="' + (4 + scopeColumns.length) + '" class="ami-empty">Nenhum colaborador encontrado.</td></tr>';
    $("ami-import-list").querySelectorAll("[data-import-scope-row]").forEach(function (box) {
      var row = Number(box.dataset.importScopeRow), column = Number(box.dataset.importScopeColumn);
      var item = importedCollaborators[row];
      box.disabled = assignmentDisabled;
      box.indeterminate = column === importGroups.length && Boolean(item.dimensoes?.length);
      box.onchange = function () {
        setImportScope(item, column, box.checked);
        $("ami-import-feedback").textContent = "";
        renderImportedCollaborators();
        var replacement = $("ami-import-list").querySelector('[data-import-scope-row="' + row + '"][data-import-scope-column="' + column + '"]');
        (replacement || $("ami-import-filter-coluna")).focus({preventScroll: Boolean(replacement)});
      };
    });
    $("ami-import-headers").querySelectorAll("[data-import-scope-column]").forEach(function (box) {
      var column = Number(box.dataset.importScopeColumn), group = importGroups[column];
      box.checked = filtered.length > 0 && filtered.every(function (row) { return importScopeChecked(row.item, group); });
      box.indeterminate = !box.checked && filtered.some(function (row) {
        return importScopeChecked(row.item, group) || (column === importGroups.length && Boolean(row.item.dimensoes?.length));
      });
      box.disabled = assignmentDisabled || !filtered.length;
    });
    $("ami-import-list").querySelectorAll("[data-import-select]").forEach(function (box) {
      var item = importedCollaborators[Number(box.dataset.importSelect)];
      box.disabled = environmentSaving || Boolean(item.duplicate);
      box.onchange = function () { item.selected = box.checked; renderImportedCollaborators(); };
    });
    var selectedCount = importedCollaborators.filter(function (item) { return item.selected; }).length;
    var selectable = filtered.filter(function (row) { return !row.item.duplicate; });
    $("ami-import-select-all").checked = selectable.length > 0 && selectable.every(function (row) { return row.item.selected; });
    $("ami-import-select-all").indeterminate = !$("ami-import-select-all").checked && selectable.some(function (row) { return row.item.selected; });
    $("ami-import-select-all").disabled = environmentSaving || !selectable.length;
    SLTTable.summary("ami-import-count", result.rows.filter(function (row) { return row.item.selected; }).length, result.rows.length, importedCollaborators.length);
    $("ami-import-confirm").disabled = assignmentDisabled || !selectedCount;
    $("ami-import-close").disabled = environmentSaving;
    $("ami-import-cancel").disabled = environmentSaving;
  }
  function collaboratorHasPairs(groups, dimensions) {
    if (dimensions?.some(function (group) { return !groups.has(group); })) return false;
    var sizes = (dimensions || Array.from(groups.keys())).map(function (group) { return groups.get(group) || 0; });
    return $("ami-modo-comparacao").value === "por_grupo"
      ? sizes.some(function (size) { return size >= 2; })
      : sizes.reduce(function (total, size) { return total + size; }, 0) >= 2;
  }
  function collaboratorScopeError(name) {
    return $("ami-modo-comparacao").value === "por_grupo"
      ? "Atribua a " + name + " pelo menos um grupo com dois ou mais critérios para comparar por grupo."
      : "Selecione grupos que reúnam ao menos dois critérios para " + name + " ou escolha Todos.";
  }
  function validatedCollaboratorList(list, feedback) {
    var normalized = list.map(function (item) {
      var invite = { ...invitePayload(item), nome: normalizeCollaboratorName(item.nome) || null, email: item.email.trim().toLowerCase() };
      if (julgaTodasDimensoes()) delete invite.dimensoes;
      return invite;
    });
    if (!normalized.length || normalized.some(function (item) { return !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(item.email); })) {
      feedback.textContent = "Informe um e-mail válido para cada colaborador.";
      return null;
    }
    if (new Set(normalized.map(function (item) { return item.email; })).size !== normalized.length) {
      feedback.textContent = "Há e-mails repetidos. Corrija a lista antes de confirmar.";
      return null;
    }
    var groups = dimensionGroups();
    var porGrupo = $("ami-modo-comparacao").value === "por_grupo";
    var invalid = normalized.find(function (item) {
      return (item.dimensoes || (porGrupo && criteriaMatrix)) && !collaboratorHasPairs(groups, item.dimensoes);
    });
    if (invalid) {
      feedback.textContent = collaboratorScopeError(invalid.nome || invalid.email);
      return null;
    }
    return normalized;
  }
  async function confirmCollaboratorImport() {
    var divulgacao = importSource === "divulgacao";
    if (importReadOnly || environmentSaving || (divulgacao ? environmentMode !== "edit" : environmentMode === "view") || importHasDuplicates()) return;
    var selected = importedCollaborators.filter(function (item) { return item.selected; });
    if (!selected.length) return;
    var feedback = $("ami-import-feedback");
    if (divulgacao) {
      environmentSaving = true;
      renderImportedCollaborators();
      try { await SICARDDivulgacao.adicionar(selected); }
      catch (error) { markImportDuplicates(importedCollaborators, true); feedback.textContent = error.message; return; }
      finally { environmentSaving = false; renderImportedCollaborators(); }
      closeImportModal();
      return;
    }
    var list;
    if (importSource === "file") {
      list = draftEmails.concat(selected);
    } else {
      var changes = new Map(selected.map(function (item) { return [item.email, item]; }));
      list = draftEmails.map(function (item) { return changes.get(item.email) || item; });
    }
    list = validatedCollaboratorList(list, feedback);
    if (!list) return;

    var judgment = environmentMode === "edit" && julgamentos.find(function (item) { return item.id === environmentId; });
    var message = "Lista confirmada. Ela será gravada quando você confirmar o julgamento.";
    var updated;
    if (judgment && judgment.status === "ativa") {
      environmentSaving = true;
      feedback.textContent = "Salvando a lista no julgamento…";
      renderImportedCollaborators();
      updateDraftControls();
      try {
        updated = await api(ambientesSourceUrl + "/" + encodeURIComponent(judgment.id), {
          method: "PATCH",
          body: JSON.stringify({ convites: list, versao_lista_colaboradores: judgment.atualizadoEm }),
        });
      } catch (error) {
        feedback.textContent = error.message;
        return;
      } finally {
        environmentSaving = false;
        renderImportedCollaborators();
        updateDraftControls();
      }
      list = collaboratorList(updated);
      Object.assign(judgment, { convites: updated.convites, lista_colaboradores: list,
        total_convites: updated.total_convites, atualizadoEm: updated.atualizadoEm,
        revisao_convites: updated.revisao_convites });
      message = "Lista de colaboradores e grupos de critérios salvos no julgamento.";
    } else if (judgment) {
      message = "Lista confirmada. Informe um novo prazo e salve para reabrir o julgamento e gravar a lista.";
    }
    draftEmails = list;
    draftSnapshot = list.map(invitePayload);
    draftEditing = false;
    $("ami-emails-feedback").textContent = message;
    closeImportModal();
    renderDraftEmails();
    if (updated) {
      syncEnvironmentFilterOptions();
      render();
      renderEmailRecipients(judgment);
      SICARDEmailConvites.atualizarColaboradores(judgment);
    }
  }
  // Aceita "Nome <email@dominio>" ou o e-mail puro, um por linha, virgula ou
  // ponto-e-virgula. Sem nome informado, fica so o e-mail.
  function parseConvites(texto) {
    return parseEmails(texto).map(function (email) { return { email: email, nome: null }; })
      .map(function (convite) {
        var padrao = new RegExp("([^,;<\n]+)<\\s*" + convite.email.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "\\s*>", "i");
        var achado = padrao.exec(texto);
        if (achado) convite.nome = achado[1].trim().replace(/^["']|["']$/g, "");
        return convite;
      });
  }
  function criterionName(criterion, index) { return typeof criterion === "string" ? criterion : criterion && (criterion.criterio || criterion.nome || criterion.Critério || criterion.name) || "Critério " + (index + 1); }
  function comparisonCriteria(judgment) { return (judgment && judgment.criterios || []).map(criterionName); }
  function pairwiseMatrix(judgment) {
    var criteria = comparisonCriteria(judgment), existing = pairwiseMatrices[judgment.id];
    if (existing && existing.length === criteria.length) return existing;
    var consolidated = judgment.consolidacao && judgment.consolidacao.matriz_consolidada;
    var matrix = criteria.map(function (_name, row) { return criteria.map(function (_other, column) { var value = consolidated && consolidated[row] && Number(consolidated[row][column]); return Number.isFinite(value) && value > 0 ? value : (row === column ? 1 : 1); }); });
    pairwiseMatrices[judgment.id] = matrix;
    return matrix;
  }
  function pairKey(row, column) { return Math.min(row, column) + "_" + Math.max(row, column); }
  function configuredPairs(judgment) {
    if (!pairwiseConfigured[judgment.id]) {
      var configured = new Set(), criteria = comparisonCriteria(judgment), consolidated = judgment.consolidacao && judgment.consolidacao.matriz_consolidada;
      if (consolidated && consolidated.length === criteria.length) criteria.forEach(function (_name, row) { criteria.forEach(function (_other, column) { if (row < column) configured.add(pairKey(row, column)); }); });
      pairwiseConfigured[judgment.id] = configured;
    }
    return pairwiseConfigured[judgment.id];
  }
  function markPairConfigured(judgment, row, column) { configuredPairs(judgment).add(pairKey(row, column)); updatePairCounter(judgment); }
  function ensurePairCounter() {
    var component = $(pairwiseMode === "matrix" ? "ami-pairwise-matrix-component" : "ami-pairwise-form-component"), heading = component && component.querySelector(".ami-pairwise-heading"), zoom = pairwiseMode === "matrix" ? $("ami-matrix-zoom") : null, counter = $("ami-pair-counter"); if (!heading) return;
    if (!counter) { counter = document.createElement("div"); counter.id = "ami-pair-counter"; counter.className = "ami-pair-counter"; counter.setAttribute("role", "status"); counter.setAttribute("aria-live", "polite"); counter.innerHTML = '<span>Pares configurados</span><strong id="ami-pair-counter-value">0/0</strong>'; }
    heading.insertBefore(counter, zoom);
  }
  function updatePairCounter(judgment) { ensurePairCounter(); var total = comparisonCriteria(judgment).length, maximum = total * (total - 1) / 2, current = configuredPairs(judgment).size, value = $("ami-pair-counter-value"); if (value) value.textContent = current + "/" + maximum; $("ami-pair-counter").classList.toggle("is-complete", maximum > 0 && current === maximum); }
  function applyConfiguredVisuals(judgment, host) {
    configuredPairs(judgment).forEach(function (key) {
      var parts = key.split("_").map(Number), inputs = host.querySelectorAll('[data-pair-row="' + parts[0] + '"][data-pair-column="' + parts[1] + '"], [data-pair-row="' + parts[1] + '"][data-pair-column="' + parts[0] + '"]');
      inputs.forEach(function (input) { var pair = input.closest(".saaty-pair"), cell = input.closest("td"); if (pair) { pair.classList.add("is-pair-configured", "is-auto-validated"); var reciprocalBox = pair.querySelector(".saaty-reciprocal"); if (reciprocalBox) reciprocalBox.classList.add("is-auto-validated"); var status = pair.querySelector(".saaty-auto-status"); if (status) status.innerHTML = '<i class="fas fa-check-circle" aria-hidden="true"></i><span>Par simulado</span>'; } if (cell) cell.classList.add("is-pair-configured"); });
      var reciprocal = host.querySelector('[data-reciprocal="' + parts[0] + '-' + parts[1] + '"]'); if (reciprocal) reciprocal.classList.add("is-auto-validated");
    });
  }
  function saatySimulationLabel(value) { var fractions = { "0.1111111111111111": "1/9", "0.125": "1/8", "0.14285714285714285": "1/7", "0.16666666666666666": "1/6", "0.2": "1/5", "0.25": "1/4", "0.3333333333333333": "1/3", "0.5": "1/2" }; return fractions[String(value)] || String(value); }
  function saatyOptions(selected) { var values = [1 / 9, 1 / 8, 1 / 7, 1 / 6, 1 / 5, 1 / 4, 1 / 3, 1 / 2, 1, 2, 3, 4, 5, 6, 7, 8, 9]; return values.map(function (value) { return '<option value="' + value + '"' + (Math.abs(value - selected) < 0.000001 ? " selected" : "") + '>' + saatySimulationLabel(value) + "</option>"; }).join(""); }
  function ahpMetrics(matrix) {
    var n = matrix.length, ri = [0, 0, 0, 0.58, 0.90, 1.12, 1.24, 1.32, 1.41, 1.45, 1.49, 1.51, 1.48, 1.56, 1.57, 1.59, 1.605, 1.61, 1.615, 1.62, 1.625];
    if (!n) return null;
    var weights = Array(n).fill(1 / n);
    for (var iteration = 0; iteration < 100; iteration += 1) {
      var next = matrix.map(function (row) { return row.reduce(function (sum, value, column) { return sum + value * weights[column]; }, 0); });
      var total = next.reduce(function (sum, value) { return sum + value; }, 0) || 1;
      next = next.map(function (value) { return value / total; });
      var delta = Math.max.apply(null, next.map(function (value, index) { return Math.abs(value - weights[index]); }));
      weights = next;
      if (delta < 1e-10) break;
    }
    var lambda = matrix.reduce(function (sum, row, index) { var weighted = row.reduce(function (rowSum, value, column) { return rowSum + value * weights[column]; }, 0); return sum + weighted / weights[index]; }, 0) / n;
    var ci = n > 1 ? Math.max(0, (lambda - n) / (n - 1)) : 0, ia = ri[n] == null ? 1.625 : ri[n], rc = ia > 0 ? ci / ia : 0;
    return { lambda: lambda, ci: ci, ia: ia, rc: rc };
  }
  function updateLiveMetrics(judgment) {
    var metrics = ahpMetrics(pairwiseMatrix(judgment)), host = $("ami-live-metrics");
    if (!metrics || !host) return;
    $("ami-metric-lambda").textContent = metrics.lambda.toFixed(4); $("ami-metric-ic").textContent = metrics.ci.toFixed(4); $("ami-metric-ia").textContent = metrics.ia.toFixed(4); $("ami-metric-rc").textContent = metrics.rc.toFixed(4);
    host.className = "ahp-live-metrics ami-live-metrics " + (metrics.rc <= 0.1 ? "is-success" : "is-failure");
  }
  function updatePairwise(judgment, row, column, value) { var matrix = pairwiseMatrix(judgment); matrix[row][column] = value; matrix[column][row] = 1 / value; markPairConfigured(judgment, row, column); renderPairwise(judgment); }
  function applyMatrixZoom() { var table = document.querySelector("#ami-pairwise-matrix-content .ami-pairwise-matrix"), label = $("ami-matrix-zoom-value"); if (table) table.style.zoom = String(pairwiseZoom); if (label) label.textContent = Math.round(pairwiseZoom * 100) + "%"; }
  var FORM_SAATY_STEPS = [{ v: 1 / 9, label: "1/9", desc: "Extremamente" }, { v: 1 / 7, label: "1/7", desc: "Bastante" }, { v: 1 / 5, label: "1/5", desc: "Médio" }, { v: 1 / 3, label: "1/3", desc: "Pouco" }, { v: 1, label: "1", desc: "Igual" }, { v: 3, label: "3", desc: "Pouco" }, { v: 5, label: "5", desc: "Médio" }, { v: 7, label: "7", desc: "Bastante" }, { v: 9, label: "9", desc: "Extremamente" }].reverse();
  function nearestFormStep(value) { var best = 4, difference = Infinity; FORM_SAATY_STEPS.forEach(function (step, index) { var current = Math.abs(Math.log(step.v) - Math.log(value)); if (current < difference) { best = index; difference = current; } }); return best; }
  function buildSaatyFormPair(row, column, criteria, value) {
    var id = row + "_" + column, ticks = FORM_SAATY_STEPS.map(function (step, index) { return '<div class="saaty-tick" style="left:' + ((index / 8) * 100) + '%"><span class="saaty-tick-val">' + step.label + '</span><span class="saaty-tick-desc">' + step.desc + '</span><span class="saaty-tick-mark"></span></div>'; }).join("");
    return '<div class="saaty-pair" data-i="' + row + '" data-j="' + column + '"><div class="saaty-controller-title" title="' + escapeHtml(criteria[row]) + '"><strong>' + escapeHtml(criteria[row]) + '</strong></div><div class="saaty-auto-status" aria-live="polite"><i class="fas fa-pen" aria-hidden="true"></i><span>Pronto para simulação</span></div><div class="saaty-widget"><div class="saaty-scale" data-pid="' + id + '" tabindex="0" role="slider" aria-valuemin="0" aria-valuemax="8" aria-valuenow="4" aria-label="Comparação entre ' + escapeHtml(criteria[row]) + " e " + escapeHtml(criteria[column]) + '"><div class="saaty-arrow"></div><div class="saaty-rail">' + ticks + '<div class="saaty-handle"></div></div></div><div class="saaty-dir"><span><i class="fas fa-arrow-left"></i> Mais importante</span><span>Menos importante <i class="fas fa-arrow-right"></i></span></div></div><div class="saaty-criteria"><span class="saaty-crit saaty-crit--left"><span class="saaty-crit__tag">1</span><span class="saaty-crit__name">' + escapeHtml(criteria[row]) + '</span></span><span class="saaty-vs">vs</span><span class="saaty-crit saaty-crit--right"><span class="saaty-crit__tag">2</span><span class="saaty-crit__name">' + escapeHtml(criteria[column]) + '</span></span></div><div class="saaty-readout"></div><div class="saaty-reciprocal" aria-live="polite"><span class="saaty-reciprocal__label"><i class="fas fa-rotate" aria-hidden="true"></i> Valor oposto aplicado automaticamente</span><span class="saaty-reciprocal__value">1</span><span class="saaty-reciprocal__text"></span></div><input type="hidden" data-pair-row="' + row + '" data-pair-column="' + column + '" value="' + value + '"></div>';
  }
  function wireSaatyFormPair(pair, judgment, criteria) {
    var scale = pair.querySelector(".saaty-scale"), rail = pair.querySelector(".saaty-rail"), handle = pair.querySelector(".saaty-handle"), input = pair.querySelector("[data-pair-row]"), status = pair.querySelector(".saaty-auto-status"), row = Number(input.dataset.pairRow), column = Number(input.dataset.pairColumn), index = nearestFormStep(Number(input.value) || 1), dragging = false, validationTimer = null;
    function validateCard(target, automatic) { var targetStatus = target.querySelector(".saaty-auto-status"), targetReciprocal = target.querySelector(".saaty-reciprocal"); target.classList.remove("is-auto-editing"); target.classList.add("is-auto-validated", "is-pair-configured"); if (targetReciprocal) { targetReciprocal.classList.remove("is-auto-validating"); targetReciprocal.classList.add("is-auto-validated"); } if (targetStatus) targetStatus.innerHTML = '<i class="fas fa-check-circle" aria-hidden="true"></i><span>' + (automatic ? "Card oposto simulado automaticamente" : "Par e valor oposto simulados automaticamente") + "</span>"; }
    function scheduleVisualValidation() { var reciprocalBox = pair.querySelector(".saaty-reciprocal"), reciprocal = pairwiseMatrix(judgment)[column][row], oppositePair = document.querySelector('.saaty-pair[data-i="' + column + '"][data-j="' + row + '"]'); if (oppositePair && oppositePair._applySaaty) oppositePair._applySaaty(nearestFormStep(reciprocal)); clearTimeout(validationTimer); markPairConfigured(judgment, row, column); updateLiveMetrics(judgment); pair.classList.remove("is-auto-validated"); pair.classList.add("is-auto-editing"); reciprocalBox.classList.remove("is-auto-validated"); reciprocalBox.classList.add("is-auto-validating"); if (oppositePair) { oppositePair.classList.remove("is-auto-validated"); oppositePair.classList.add("is-auto-editing"); } status.innerHTML = '<i class="fas fa-pen" aria-hidden="true"></i><span>Julgamento em edição · card oposto sincronizado</span>'; validationTimer = setTimeout(function () { validateCard(pair, false); if (oppositePair) validateCard(oppositePair, true); }, 700); }
    function apply(next, persist) {
      index = Math.max(0, Math.min(8, next));
      var step = FORM_SAATY_STEPS[index], reciprocal = 1 / step.v;
      var readout = pair.querySelector(".saaty-readout"), reciprocalBox = pair.querySelector(".saaty-reciprocal");
      handle.style.left = ((index / 8) * 100) + "%";
      scale.setAttribute("aria-valuenow", String(index));
      SLTSaatySelectorColor.update(pair);
      if (persist !== false) {
        input.value = String(step.v);
        pairwiseMatrix(judgment)[row][column] = step.v;
        pairwiseMatrix(judgment)[column][row] = reciprocal;
        scheduleVisualValidation();
      }
      pair.classList.toggle("saaty-pair--equal", index === 4);
      pair.classList.toggle("saaty-pair--filled", index !== 4);
      readout.textContent = index === 4 ? "“" + criteria[row] + "” tem igual importância que “" + criteria[column] + "” (1)" : "“" + criteria[row] + "” é " + step.desc.toLowerCase() + (step.v > 1 ? " mais" : " menos") + " importante que “" + criteria[column] + "” (" + step.label + ")";
      readout.className = "saaty-readout saaty-readout--" + (index === 4 ? "eq" : step.v > 1 ? "pos" : "neg");
      scale.setAttribute("aria-valuetext", readout.textContent);
      pair.querySelector(".saaty-reciprocal__value").textContent = saatySimulationLabel(reciprocal);
      pair.querySelector(".saaty-reciprocal__text").textContent = criteria[column] + " em relação a " + criteria[row] + " = " + saatySimulationLabel(reciprocal);
      reciprocalBox.classList.remove("is-positive", "is-negative", "is-equal");
      reciprocalBox.classList.add(step.v > 1 ? "is-negative" : step.v < 1 ? "is-positive" : "is-equal");
    }
    pair._applySaaty = function (next) { input.value = String(FORM_SAATY_STEPS[Math.max(0, Math.min(8, next))].v); apply(next, false); };
    function fromX(clientX) { var bounds = rail.getBoundingClientRect(); return Math.round(Math.max(0, Math.min(1, (clientX - bounds.left) / bounds.width)) * 8); }
    function down(event) { dragging = true; pair.classList.add("saaty-pair--touched"); scale.classList.add("saaty-scale--active"); apply(fromX(event.touches && event.touches.length ? event.touches[0].clientX : event.clientX)); event.preventDefault(); }
    function move(event) { if (!dragging) return; apply(fromX(event.touches && event.touches.length ? event.touches[0].clientX : event.clientX)); event.preventDefault(); }
    function up() { dragging = false; scale.classList.remove("saaty-scale--active"); }
    scale.addEventListener("mousedown", down); document.addEventListener("mousemove", move); document.addEventListener("mouseup", up); scale.addEventListener("touchstart", down, { passive: false }); document.addEventListener("touchmove", move, { passive: false }); document.addEventListener("touchend", up); scale.addEventListener("keydown", function (event) { if (["ArrowLeft", "ArrowDown"].includes(event.key)) { pair.classList.add("saaty-pair--touched"); apply(index - 1); event.preventDefault(); } else if (["ArrowRight", "ArrowUp"].includes(event.key)) { pair.classList.add("saaty-pair--touched"); apply(index + 1); event.preventDefault(); } else if (event.key === "Home") { pair.classList.add("saaty-pair--touched"); apply(0); event.preventDefault(); } else if (event.key === "End") { pair.classList.add("saaty-pair--touched"); apply(8); event.preventDefault(); } }); apply(index, false);
  }
  function renderPairwise(judgment) {
    var criteria = comparisonCriteria(judgment), matrix = pairwiseMatrix(judgment), isMatrix = pairwiseMode === "matrix", host = $(isMatrix ? "ami-pairwise-matrix-content" : "ami-pairwise-form-content"), context = $(isMatrix ? "ami-pairwise-matrix-context" : "ami-pairwise-form-context");
    $("ami-pairwise-matrix-component").classList.toggle("is-hidden", !isMatrix); $("ami-pairwise-form-component").classList.toggle("is-hidden", isMatrix);
    context.textContent = "Critérios do julgamento " + (judgment.hierarquizacao_codigo || judgment.id) + ": " + criteria.join("; ") + ".";
    if (!criteria.length) { host.innerHTML = '<p class="ami-empty">O registro selecionado não possui critérios armazenados.</p>'; return; }
    if (isMatrix) {
      host.innerHTML = tableLabelHtml("Matriz de comparação pareada da simulação") + '<div class="ami-pairwise-scroll"><table class="admin-table ami-pairwise-matrix"><thead><tr><th>Critério</th>' + criteria.map(function (name) { return '<th title="' + escapeHtml(name) + '">' + escapeHtml(name) + "</th>"; }).join("") + '</tr></thead><tbody>' + criteria.map(function (name, row) { return '<tr><th title="' + escapeHtml(name) + '">' + escapeHtml(name) + "</th>" + criteria.map(function (_other, column) { if (row === column) return '<td><span class="ami-pairwise-diagonal">1</span></td>'; if (row < column) return '<td><select class="c-form-control ami-pairwise-select" data-pair-row="' + row + '" data-pair-column="' + column + '" aria-label="Comparar ' + escapeHtml(criteria[row]) + " com " + escapeHtml(criteria[column]) + '">' + saatyOptions(matrix[row][column]) + "</select></td>"; return '<td data-reciprocal="' + column + "-" + row + '">' + escapeHtml(saatySimulationLabel(matrix[row][column])) + "</td>"; }).join("") + "</tr>"; }).join("") + "</tbody></table></div>";
    } else {
      var pairs = [];
      criteria.forEach(function (_left, row) { criteria.forEach(function (_right, column) { if (row !== column) pairs.push(buildSaatyFormPair(row, column, criteria, matrix[row][column])); }); });
      host.innerHTML = '<div class="saaty-form ami-saaty-form">' + pairs.join("") + "</div>";
      host.querySelectorAll(".saaty-pair").forEach(function (pair) { wireSaatyFormPair(pair, judgment, criteria); });
    }
    if (isMatrix) host.querySelectorAll("[data-pair-row]").forEach(function (select) { select.addEventListener("change", function () { updatePairwise(judgment, Number(select.dataset.pairRow), Number(select.dataset.pairColumn), Number(select.value)); }); });
    applyConfiguredVisuals(judgment, host); applyMatrixZoom(); updateLiveMetrics(judgment); updatePairCounter(judgment);
  }
  function syncPairwiseButtons() { [$("ami-judgments-matrix-action"), $("ami-judgments-form-action")].forEach(function (button) { if (!button) return; var visible = modo === "espaco" && !(button.id === "ami-judgments-form-action" && selectedRecord()?.modo_participacao === "publico"); var enabled = visible && Boolean(selectedId) && !editingId; button.disabled = !enabled; button.classList.toggle("is-disabled", !enabled); button.classList.toggle("is-hidden", !visible); }); }
  function syncEnvironmentEditButton() {
    var button = $("ami-environment-edit"); if (!button) return;
    var enabled = modo === "espaco" && selectedIds.size === 1 && Boolean(selectedRecord()) && !editingId && !environmentSaving;
    button.disabled = !enabled; button.classList.toggle("is-disabled", !enabled);
  }
  function syncViewButton() { var analysisEdit=$("ami-responses-edit-action"); if(analysisEdit){analysisEdit.disabled=!selectedId || analysisSaving || analysisLoading;analysisEdit.classList.toggle("is-disabled",analysisEdit.disabled);} syncEnvironmentEditButton(); var button = $("ami-judgments-view-action"); if (!button) return; var enabled = ["espaco","julgamentos"].includes(modo) && Boolean(selectedId) && !editingId && !analysisLoading; button.disabled = !enabled; button.classList.toggle("is-disabled", !enabled); }
  function createViewButton() {
    if (!["espaco","julgamentos"].includes(modo) || $("ami-judgments-view-action")) return;
    var toolbar = document.querySelector(".ami-table-actions"), edit = $("ami-judgments-edit-action"), button = document.createElement("button");
    button.className = "admin-icon-btn is-disabled"; button.id = "ami-judgments-view-action"; button.type = "button"; button.title = modo === "julgamentos" ? "Ver respostas colaborativas" : "Visualizar ambiente colaborativo"; button.setAttribute("aria-label", button.title); button.disabled = true; button.innerHTML = '<i class="fa-solid fa-eye" aria-hidden="true"></i>';
    button.setAttribute("data-read-control", "");
    toolbar.insertBefore(button, edit); button.addEventListener("click", modo === "julgamentos" ? function(){openAnalysisWorkspace(selectedId,"view");} : function () { environmentId = selectedId; viewSelectedEnvironment(); });
    if (modo === "julgamentos") {
      var editResponses=document.createElement("button");
      editResponses.id="ami-responses-edit-action";editResponses.type="button";
      editResponses.className="admin-icon-btn edit-group is-disabled";editResponses.disabled=true;
      editResponses.title="Editar respostas colaborativas";editResponses.setAttribute("aria-label",editResponses.title);
      editResponses.innerHTML='<i class="fa-solid fa-pen-to-square" aria-hidden="true"></i>';
      button.after(editResponses);editResponses.addEventListener("click",function(){openAnalysisWorkspace(selectedId,"edit");});
    }
  }
  function feedback(message, isError) {
    window.SICARDBrowserLogs?.log("validacao.feedback", { valido: !isError }, isError ? "error" : "info");
    var node = $("ami-judgments-feedback"); node.textContent = message || ""; node.classList.toggle("is-error", Boolean(isError));
    if (message) Notify[isError ? "error" : "info"]("Análise multicritério", message);
  }
  function selectedRecord() { var source = modo === "julgamentos" ? respostasCentral : julgamentos; return source.find(function (item) { return item.id === selectedId; }); }
  function startInlineEdit() {
    if (!selectedRecord()) return;
    currentPage = Math.floor(filteredRows().findIndex(function (item) { return item.id === selectedId; }) / PAGE_SIZE) + 1;
    editingId = selectedId; feedback(""); render();
    var input = $("ami-judgments").querySelector("[data-edit-field]");
    if (input) input.focus();
  }
  function cancelInlineEdit() { editingId = null; feedback("Alterações descartadas."); render(); }
  function inlinePayload() {
    var fields = {}; $("ami-judgments").querySelectorAll("[data-edit-field]").forEach(function (input) { fields[input.dataset.editField] = input.value.trim(); });
    if (modo === "julgamentos") return { nome_completo: fields.nome_completo, email: fields.email, instituicao: fields.instituicao };
    return { nome: fields.nome };
  }
  function saveInlineEdit() {
    if (!editingId || environmentSaving) return;
    if (modo !== "julgamentos" && !inlinePayload().nome) {
      feedback("Informe o nome do julgamento.", true);
      $("ami-judgments").querySelector('[data-edit-field="nome"]').focus();
      return;
    }
    var id = editingId;
    environmentSaving = true;
    var endpoint = modo === "julgamentos" ? "/api/ahp/comparacao-colaborativa/respostas/" : "/api/ahp/comparacao-colaborativa/ambientes/";
    executarOperacao("Salvar alterações", function () { return api(endpoint + encodeURIComponent(id), { method: "PATCH", body: JSON.stringify(inlinePayload()) }); }, function (updated) {
      var source = modo === "julgamentos" ? respostasCentral : julgamentos, index = source.findIndex(function (item) { return item.id === id; });
      if (index >= 0) source[index] = Object.assign({}, source[index], updated); editingId = null; render();
    }).finally(function () { environmentSaving = false; });
  }
  async function deleteSelected() {
    if (environmentSaving) return;
    var record = selectedRecord(); if (!record) return;
    var id = record.id;
    var label = modo === "julgamentos" ? "esta resposta" : "este julgamento e todas as respostas vinculadas";
    environmentSaving = true;
    try {
      if (!(await ProcessFeedback.confirmar({title: "Excluir registro", message: "Deseja excluir definitivamente " + label + "?",
        warning: "Esta ação não pode ser desfeita.", danger: true, confirmLabel: "Excluir"}))) return;
      var endpoint = modo === "julgamentos" ? "/api/ahp/comparacao-colaborativa/respostas/" : "/api/ahp/comparacao-colaborativa/ambientes/";
      await executarOperacao("Excluir registro", function () { return api(endpoint + encodeURIComponent(id), { method: "DELETE" }); }, function () {
        if (modo === "julgamentos") respostasCentral = respostasCentral.filter(function (item) { return item.id !== id; }); else julgamentos = julgamentos.filter(function (item) { return item.id !== id; });
        selectedIds.delete(id); updateSelectedId(); editingId = null; render();
      });
    } finally { environmentSaving = false; }
  }
  function openPairwise(mode) { var judgment = julgamentos.find(function (item) { return item.id === selectedId; }); if (!judgment) return;
    var preview = $("ami-public-form-preview");
    if (mode === "form") {
      $("ami-pairwise-panel").classList.add("is-hidden");
      preview.hidden = false;
      preview.querySelector('iframe').src = actionLinks(judgment).public + '?simulacao=1';
      preview.scrollIntoView({behavior: 'smooth', block: 'start'});
      return;
    }
    if (preview) { preview.hidden = true; preview.querySelector('iframe').src = 'about:blank'; }
    pairwiseMode = mode;
    [["ami-judgments-matrix-action", "matrix"], ["ami-judgments-form-action", "form"]].forEach(function (entry) {
      var active = mode === entry[1];
      $(entry[0]).classList.toggle("is-active", active);
      $(entry[0]).setAttribute("aria-pressed", String(active));
    });
    $("ami-pairwise-panel").classList.remove("is-hidden");
    renderPairwiseScope(judgment);
    $("ami-pairwise-panel").scrollIntoView({ behavior: "smooth", block: "start" });
  }
  function renderPairwiseScope(judgment) {
    var select = $("ami-pairwise-group"), emDuasEtapas = judgment.modo_comparacao === "duas_etapas";
    var porGrupo = emDuasEtapas || judgment.modo_comparacao === "por_grupo";
    select.parentElement.classList.toggle("is-hidden", !porGrupo);
    if (!porGrupo) { renderPairwise(judgment); return; }
    var grupos = dimensionGroups({linhas: judgment.criterios || []});
    select.replaceChildren(...Array.from(grupos).filter(function (item) { return item[1] > 1; })
      .map(function (item) { return new Option(item[0], item[0]); }));
    if (emDuasEtapas) {
      select.prepend(new Option("Etapa 1 · Comparação entre dimensões", ""));
      select.value = "";
    }
    select.onchange = function () {
      var criterios = select.value ? judgment.criterios.filter(row => criterionDimension(row) === select.value)
        : Array.from(grupos.keys()).map(nome => ({nome: nome}));
      renderPairwise({...judgment, id: judgment.id + ":" + select.value, hierarquizacao_codigo: select.value,
        criterios: criterios, consolidacao: null});
    };
    select.onchange();
  }
  function setupMode() {
    if (modo === "espaco") {
      $("ami-page-title-text").textContent = "Gestão de julgamentos AHP";
      $("ami-page-title-icon").className = "fa-solid fa-people-group";
      document.title = "Gestão de julgamentos AHP — SICARD";
      $("ami-new").classList.remove("is-hidden");
    } else if (modo === "formulario") {
      $("ami-page-title-text").textContent = "Formulário dos especialistas";
      $("ami-page-title-icon").className = "fa-solid fa-clipboard-question";
      document.title = "Formulário dos especialistas — SICARD";
    } else {
      $("ami-page-title-text").textContent = "Central de respostas";
      $("ami-page-title-icon").className = "fa-solid fa-list-check";
      document.title = "Central de respostas — SICARD";
      ["edit","save","cancel","delete","public"].forEach(function (action) { var element=$("ami-judgments-"+action+"-action"); if(element) element.classList.add("is-hidden"); });
    }
  }

  function addTableLabel(table, text) {
    if (!table) return;
    var container = table.closest(".ami-filtered-table") || table.closest(".matriz-table-wrap") || table.closest(".hier-table-shell") || table;
    var existing = container.previousElementSibling;
    if (existing && existing.matches(".sicard-table-label, .ami-table-label")) {
      existing.textContent = text;
      return;
    }
    var label = document.createElement("p");
    label.className = "ami-table-label";
    label.textContent = text;
    container.parentElement.insertBefore(label, container);
    if (container.parentElement.classList.contains("ami-analysis-split")) container.parentElement.classList.add("ami-analysis-split--table-labeled");
  }

  function tableLabelHtml(text) {
    return modo === "espaco" ? '<p class="ami-table-label">' + escapeHtml(text) + "</p>" : "";
  }

  function addPageTableLabels() {
    if (modo !== "espaco") return;
    [
      ["ami-judgments", "Tabela dos julgamentos realizados"],
      ["ami-email-list", "Tabela da lista de colaboradores"],
      ["ami-analysis-judges", "Tabela dos julgadores"],
      ["ami-analysis-responses", "Tabela da consolidação das respostas"]
    ].forEach(function (entry) {
      var body = $(entry[0]);
      addTableLabel(body && body.closest("table"), entry[1]);
    });
  }

  function maxComputedFont(root, excludeTableLabels) {
    // Irmãos com mesma tag, classe, estilo inline e fonte herdada compartilham o tamanho: mede-se um por assinatura.
    var fonts = new Map(), seen = new Map(), maximum = 0;
    [root].concat(Array.prototype.slice.call(root.querySelectorAll("*"))).forEach(function (element) {
      if (excludeTableLabels && element.classList.contains("ami-table-label")) return;
      var key = element === root ? null : fonts.get(element.parentElement) + "|" + element.tagName + "|" + element.getAttribute("class") + "|" + element.getAttribute("style");
      var size = key !== null && seen.has(key) ? seen.get(key) : parseFloat(getComputedStyle(element).fontSize) || 0;
      if (key !== null) seen.set(key, size);
      fonts.set(element, size);
      if (size > maximum) maximum = size;
    });
    return maximum;
  }

  // Dentro de um lote, a maior fonte de cada seção é medida uma só vez.
  var sectionFontCache = null;
  function fitTableLabelFont(label) {
    var container = label.nextElementSibling;
    var table = container && (container.matches("table") ? container : container.querySelector("table"));
    var section = label.closest('dialog, [role="dialog"], .ahp-subcard, .standard-table-section, .ahp-step-section');
    if (!table || !section) return;

    var sectionMax;
    if (sectionFontCache && sectionFontCache.has(section)) sectionMax = sectionFontCache.get(section);
    else {
      sectionMax = maxComputedFont(section, true);
      if (sectionFontCache) sectionFontCache.set(section, sectionMax);
    }
    var tableMax = maxComputedFont(table, false);
    if (sectionMax <= tableMax) {
      label.style.removeProperty("font-size");
      label.dataset.fontHierarchy = "review";
      label.dataset.sectionFontMax = String(sectionMax);
      label.dataset.tableFontMax = String(tableMax);
      return;
    }

    label.style.fontSize = sectionMax + "px";
    label.dataset.fontHierarchy = "matched";
    delete label.dataset.sectionFontMax;
    delete label.dataset.tableFontMax;
  }

  function fitTableLabels(root) {
    if (root.nodeType === 1 && root.matches(".ami-table-label")) fitTableLabelFont(root);
    root.querySelectorAll(".ami-table-label").forEach(fitTableLabelFont);
  }

  function observeTableLabelFonts() {
    var observer = new MutationObserver(function (records) {
      var secoes = new Set(), adicionados = new Set();
      records.forEach(function (record) {
        var target = record.target;
        var section = target.nodeType === 1 && target.closest('dialog, [role="dialog"], .ahp-subcard, .standard-table-section, .ahp-step-section');
        if (section) secoes.add(section);
        record.addedNodes.forEach(function (node) {
          if (node.nodeType === 1) adicionados.add(node);
        });
      });
      sectionFontCache = new Map();
      try {
        secoes.forEach(fitTableLabels);
        adicionados.forEach(function (node) { if (node.isConnected) fitTableLabels(node); });
      } finally { sectionFontCache = null; }
    });
    observer.observe(document.body, { childList: true, subtree: true });
    window.addEventListener("resize", function () { fitTableLabels(document); });
    fitTableLabels(document);
  }

  document.addEventListener("DOMContentLoaded", function () {
    setupMode();
    addPageTableLabels();
    observeTableLabelFonts();
    matrixPicker = window.SLTMatrizesCriterios.mount($("ami-matrix-section"), { onChange: function (record) {
      if (!activeSurfaceId && environmentId === null) criteriaMatrix = record ? record.conteudo : null;
      renderDimensionOptions();
    } });
    var actionRow = $("ami-new") && $("ami-new").parentElement;
    if (modo === "espaco" && actionRow) {
      var responsesLink = document.createElement("a");
      responsesLink.className = "btn btn-secondary";
      responsesLink.href = "/restrict/analise-multicriterio/central-respostas";
      responsesLink.textContent = "Central de respostas";
      actionRow.appendChild(responsesLink);
    }
    $("ami-select-all-rows").addEventListener("change", function () {
      var rows = filteredRows();
      if ($("ami-select-all-rows").checked) rows.forEach(function (item) { selectedIds.add(item.id); });
      else rows.forEach(function (item) { selectedIds.delete(item.id); });
      updateSelectedId();
      render();
    });
    createViewButton();
    setupEnvironmentFilters();
    // Faces usadas pela area de analise: baixadas ao carregar a pagina, e nao quando a area abre,
    // o que obrigava o navegador a refazer o layout da pagina inteira ao chegarem.
    if (document.fonts && document.fonts.load) ["400 1em Roboto", "500 1em Roboto", "500 1em Montserrat", "600 1em Montserrat", "700 1em Montserrat"]
      .forEach(function (face) { document.fonts.load(face).catch(function () {}); });
    if (modo === "julgamentos") {
      api(ambientesSourceUrl).then(function (values) {
        respostasCentral = values;
        syncEnvironmentFilterOptions();
        var destino = new URLSearchParams(location.search).get("julgamento");
        if (destino && values.some(function (j) { return j.id === destino; })) {
          selectedIds.add(destino);
          currentPage = Math.floor(filteredRows().findIndex(function (j) { return j.id === destino; }) / PAGE_SIZE) + 1;
          openAnalysisWorkspace(destino, "view");
        }
        render();
      }).catch(function (err) { feedback(err.message, true); $("ami-judgments").innerHTML = '<tr><td colspan="10" class="ami-empty">' + escapeHtml(err.message) + "</td></tr>"; });
    } else {
      api(ambientesSourceUrl).then(function (values) { julgamentos = values; syncEnvironmentFilterOptions(); render(); }).catch(function (err) { feedback(err.message, true); $("ami-judgments").innerHTML = '<tr><td colspan="18" class="ami-empty">' + escapeHtml(err.message) + "</td></tr>"; });
      if (new URLSearchParams(location.search).has("superficie_id")) api(hierarquizacoesSourceUrl).then(function (values) {
      hierarquizacoes = values;
      $("ami-hierarchy").dataset.source = hierarquizacoesSourceUrl;
      $("ami-hierarchy").insertAdjacentHTML("beforeend", hierarquizacoes.map(function (h) { return '<option value="' + escapeHtml(h.id) + '" data-hierarquizacao-id="' + escapeHtml(h.id) + '">' + escapeHtml((h.nome || "Sem nome") + " — " + (h.codigo || "Sem código")) + "</option>"; }).join(""));
      return loadRequestedSurface();
      }).catch(function (err) { Notify.error("Gestão de julgamentos AHP", err.message); $("ami-hierarchy-summary").textContent = "Não foi possível carregar as rodadas de análise: " + err.message; });
      else loadRequestedSurface();
    }

    if ($("ami-search")) $("ami-search").addEventListener("input", function () { currentPage = 1; render(); });
    $("ami-judgments-pagination").querySelector("[data-page-first]").addEventListener("click", function () { currentPage = 1; render(); });
    $("ami-judgments-pagination").querySelector("[data-page-last]").addEventListener("click", function () { currentPage = Math.max(1, Math.ceil(filteredRows().length / PAGE_SIZE)); render(); });
    $("ami-judgments-pagination").querySelector("[data-page-prev]").addEventListener("click", function () { if (currentPage > 1) { currentPage -= 1; render(); } });
    $("ami-judgments-pagination").querySelector("[data-page-next]").addEventListener("click", function () { currentPage += 1; render(); });
    if ($("ami-new")) $("ami-new").addEventListener("click", showCreateSection);
    if ($("ami-judgments-matrix-action")) $("ami-judgments-matrix-action").addEventListener("click", function () { openPairwise("matrix"); });
    if ($("ami-judgments-form-action")) $("ami-judgments-form-action").addEventListener("click", function () { openPairwise("form"); });
    $("ami-matrix-zoom").querySelector("[data-zoom-out]").addEventListener("click", function () { pairwiseZoom = Math.max(0.6, pairwiseZoom - 0.1); applyMatrixZoom(); });
    $("ami-matrix-zoom").querySelector("[data-zoom-reset]").addEventListener("click", function () { pairwiseZoom = 1; applyMatrixZoom(); });
    $("ami-matrix-zoom").querySelector("[data-zoom-in]").addEventListener("click", function () { pairwiseZoom = Math.min(1.6, pairwiseZoom + 0.1); applyMatrixZoom(); });
    $("ami-judgments-edit-action").addEventListener("click", startInlineEdit);
    $("ami-judgments-save-action").addEventListener("click", saveInlineEdit);
    $("ami-judgments-cancel-action").addEventListener("click", cancelInlineEdit);
    $("ami-judgments-delete-action").addEventListener("click", deleteSelected);
    if ($("ami-environment-edit")) $("ami-environment-edit").addEventListener("click", editSelectedEnvironment);
    $("ami-environment-save").addEventListener("click", saveSelectedEnvironment);
    $("ami-create-cancel").addEventListener("click", function () { if (environmentMode === "edit") viewSelectedEnvironment(); else hideCreateSection(); });
    $("ami-add-emails").addEventListener("click", addDraftEmails);
    $("ami-import-collaborators").addEventListener("click", function () {
      if (environmentMode === "view" || environmentSaving) return;
      $("ami-collaborator-file").click();
    });
    $("ami-open-collaborators").addEventListener("click", function () {
      if (environmentSaving || !draftEmails.length) return;
      openCollaboratorPreview(draftEmails, activeSurfaceId ? new Map() : dimensionGroups(), "list", this, environmentMode === "view");
    });
    bindCollaboratorFile($("ami-collaborator-file"), $("ami-import-collaborators"), $("ami-create-feedback"));
    if ($("ami-divulgacao-contato")) {
      var arquivoDivulgacao = $("ami-divulgacao-arquivo"), listasDivulgacao = $("ami-divulgacao-listas");
      var feedbackDivulgacao = $("ami-divulgacao-status");
      bindCollaboratorFile(arquivoDivulgacao, arquivoDivulgacao, feedbackDivulgacao, true);
      listasDivulgacao.onclick = async function () {
        var judgmentId = environmentId;
        feedbackDivulgacao.textContent = "Carregando listas cadastradas…";
        try {
          var resultado = await SICARDDivulgacao.listas();
          if (environmentMode !== "edit" || environmentId !== judgmentId || listasDivulgacao.disabled) return;
          if (!resultado.listas.length) { feedbackDivulgacao.textContent = "Nenhuma lista de convidados disponível para carregar."; return; }
          feedbackDivulgacao.textContent = "";
          var fontes = resultado.listas.map(function (lista) {
            return {label: lista.nome + " · " + lista.tipo, read: async function () {
              var origem = await SICARDDivulgacao.listas(lista.id, lista.editavel);
              return origem.destinatarios;
            }};
          });
          chooseCollaboratorSource(fontes, listasDivulgacao, true, true);
        } catch (error) { if (environmentId === judgmentId) feedbackDivulgacao.textContent = error.message; }
      };
      var contatoDivulgacao = $("ami-divulgacao-contato"), alertaDivulgacao = $("ami-divulgacao-contato-alerta");
      contatoDivulgacao.addEventListener("input", function () { alertaDivulgacao.textContent = ""; });
      contatoDivulgacao.onsubmit = async function (event) {
        event.preventDefault();
        if (environmentMode !== "edit" || $("ami-divulgacao-adicionar").disabled) return;
        var judgmentId = environmentId, nome = normalizeCollaboratorName($("ami-divulgacao-nome").value), email = $("ami-divulgacao-email").value.trim().toLowerCase();
        alertaDivulgacao.textContent = "";
        if (!nome) { alertaDivulgacao.textContent = "Informe o nome do destinatário."; return; }
        var instituicao = $("ami-divulgacao-instituicao").value.trim();
        try { await SICARDDivulgacao.adicionar([{nome, email, instituicao}]); }
        catch (error) {
          if (environmentId !== judgmentId || environmentMode !== "edit") return;
          alertaDivulgacao.textContent = error.message;
        }
      };
    }
    $("ami-import-source").addEventListener("change", function () {
      $("ami-import-source-continue").disabled = !this.value;
      $("ami-import-source-feedback").textContent = "";
    });
    $("ami-import-close").addEventListener("click", closeImportModal);
    $("ami-import-cancel").addEventListener("click", closeImportModal);
    $("ami-import-remove-duplicates").addEventListener("click", removeImportDuplicates);
    $("ami-import-confirm").addEventListener("click", confirmCollaboratorImport);
    var identityColumns = [["nome", "Nome do colaborador"], ["email", "E-mail do colaborador"], ["instituicao", "Instituição"]];
    var importColumns = identityColumns.concat([["dimensoes", "Grupos de critérios"]]);
    importColumns.forEach(function (entry) { $("ami-import-filter-coluna").add(new Option(entry[1], entry[0])); });
    function filterImport() { importPage = 1; renderImportedCollaborators(); }
    $("ami-import-filter-coluna").onchange = function () { $("ami-import-filter-valor").value = ""; filterImport(); };
    $("ami-import-filter-valor").onchange = filterImport;
    SLTTable.bindFilter("ami-import-filter", filterImport, resetImportFilters);
    sortImport = SLTTable.sorting($("ami-import-list").closest("table"), function () {
      return [null].concat(identityColumns.map(function ([key]) { return function (row) { return draftValue(row, key); }; }));
    }, filterImport);
    $("ami-import-select-all").addEventListener("change", function () {
      var checked = this.checked;
      filteredImportRows(importRows())
        .forEach(function (row) { if (!row.item.duplicate) row.item.selected = checked; });
      renderImportedCollaborators();
    });
    $("ami-import-modal").addEventListener("click", function (event) { if (event.target === this) closeImportModal(); });
    $("ami-import-modal").addEventListener("keydown", function (event) { if (event.key === "Escape") { event.preventDefault(); closeImportModal(); } });
    $("ami-edit-emails").addEventListener("click", function () {
      if (environmentMode === "view" || draftEditing) return;
      draftSnapshot = draftEmails.map(function (item) { return Object.assign({}, item); });
      draftEditing = true;
      $("ami-emails-feedback").textContent = "Edite os colaboradores e confirme a lista ao terminar.";
      renderDraftEmails();
    });
    $("ami-cancel-emails").addEventListener("click", function () {
      if (!draftEditing || environmentMode === "view") return;
      draftEmails = draftSnapshot.map(function (item) { return Object.assign({}, item); });
      draftEditing = false;
      $("ami-collaborator-name").value = "";
      $("ami-emails").value = "";
      $("ami-collaborator-instituicao").value = "";
      $("ami-emails-feedback").textContent = "Edição cancelada. Lista anterior restaurada.";
      renderDraftEmails();
    });
    $("ami-confirm-emails").addEventListener("click", function () {
      if (!draftEditing || environmentMode === "view") return;
      var feedback = $("ami-emails-feedback"), normalized = validatedCollaboratorList(draftEmails, feedback);
      if (!normalized) { avisarFormulario(feedback.textContent, feedback); return; }
      draftEmails = normalized;
      draftSnapshot = normalized.map(function (item) { return Object.assign({}, item); });
      draftEditing = false;
      $("ami-collaborator-name").value = "";
      $("ami-emails").value = "";
      $("ami-collaborator-instituicao").value = "";
      $("ami-emails-feedback").textContent = "Lista confirmada. Conclua o cadastro ou salve as alterações do julgamento.";
      renderDraftEmails();
    });
    $("ami-deadline").addEventListener("change", renderDraftEmails);
    $("ami-modo-comparacao").addEventListener("change", renderDimensionOptions);
    $("ami-modo-participacao").addEventListener("change", function () {
      syncParticipationForm();
      renderDimensionOptions();
      renderDraftEmails();
    });
    $("ami-select-all").addEventListener("change", function () {
      var checked = this.checked;
      draftsFiltrados().forEach(function (item) { if (checked) draftSelected.add(item); else draftSelected.delete(item); });
      renderDraftEmails();
    });
    $("ami-delete-emails").addEventListener("click", function () {
      draftEmails = draftEmails.filter(function (item) { return !draftSelected.has(item); });
      draftSelected.clear();
      renderDraftEmails();
    });
    $("ami-create-form").addEventListener("submit", async function (event) {
      event.preventDefault();
      var feedback = $("ami-create-feedback");
      if (environmentMode !== "create" || environmentSaving || surfaceLoading) return;
      if (!$("ami-judgment-name").value.trim()) { avisarFormulario("Informe o nome do julgamento.", feedback, $("ami-judgment-name")); return; }
      var publico = isPublicDraft();
      if (!publico && draftEditing) { avisarFormulario("Confirme a lista de colaboradores antes de cadastrar o julgamento.", feedback, $("ami-confirm-emails")); return; }
      if (!publico && !draftEmails.length) { avisarFormulario("Adicione ao menos um colaborador à lista.", feedback, $("ami-emails")); return; }
      if (!$("ami-deadline").value) { avisarFormulario("Informe a data limite da coleta.", feedback, $("ami-deadline")); return; }
      if (Date.parse(deadlineEndOfDay()) <= Date.now()) { avisarFormulario("A data limite já venceu. Escolha uma data válida para a coleta de respostas.", feedback, $("ami-deadline")); return; }
      var matrixId = activeSurfaceId ? null : selectedMatrixId(feedback);
      if (!activeSurfaceId && !matrixId) return;
      var convites = publico ? [] : activeSurfaceId ? draftEmails.map(invitePayload) : validatedCollaboratorList(draftEmails, feedback);
      if (!convites) return;
      if (julgaTodasDimensoes() &&
          (dimensionGroups().size < 2 || matrixRows(criteriaMatrix).some(function (row) { return !criterionDimension(row); }))) {
        avisarFormulario("Para julgar as dimensões, informe a dimensão de todos os critérios e use pelo menos duas dimensões.", feedback, $("ami-modo-comparacao"));
        return;
      }
      if (activeSurfaceId && matrixRows(criteriaMatrix).length < 2) { avisarFormulario("A superfície deve possuir ao menos dois critérios.", feedback); return; }
      feedback.textContent = "Criando ambiente colaborativo…";
      var selectedHierarchy = $("ami-hierarchy").selectedOptions[0];
      environmentSaving = true; updateDraftControls();
      try {
      await executarOperacao("Criar julgamento", function () {
        var payload = { nome: $("ami-judgment-name").value.trim(), convites: convites, valido_ate: deadlineEndOfDay(), modo_participacao: $("ami-modo-participacao").value };
        if (activeSurfaceId) { payload.hierarquizacao_id = selectedHierarchy.dataset.hierarquizacaoId; payload.superficie_id = activeSurfaceId; }
        else {
          payload.matriz_id = matrixId;
          payload.modo_comparacao = $("ami-modo-comparacao").value;
        }
        return api("/api/ahp/comparacao-colaborativa/ambientes", { method: "POST", body: JSON.stringify(payload) });
      }, function (j) {
        julgamentos.unshift(j); currentPage = 1; selectedIds.clear(); selectedIds.add(j.id); updateSelectedId(); render();
        var links = actionLinks(j);
        $("ami-create-status").className = "ami-create-success";
        $("ami-create-status").innerHTML = '<strong>Ambiente colaborativo criado.</strong><span>Situação: ' + escapeHtml(statusLabel(j.status)) + '</span><span>Data limite: ' + escapeHtml(deadlineLabel(j.valido_ate)) + '</span><div class="ami-actions"><a class="btn btn-primary" href="' + escapeHtml(links.workspace) + '"><span>Abrir espaço do julgamento</span></a><a class="btn btn-secondary" href="' + escapeHtml(links.public) + '"><span>Abrir formulário público</span></a></div>';
        environmentId = j.id; viewSelectedEnvironment();
        feedback.textContent = publico ? "Julgamento criado. O link público está disponível abaixo." : "Colaboradores confirmados e ambiente criado.";
      });
      } finally { environmentSaving = false; updateDraftControls(); }
    });
    $("ami-copy-email-link").addEventListener("click", async function () {
      var judgment = julgamentos.find(function (item) { return item.id === environmentId; }), url = persistentPublicUrl(judgment);
      if (!url || !navigator.clipboard) { Notify.warning("Link do julgamento", "O link ou a área de transferência não está disponível."); return; }
      try { await navigator.clipboard.writeText(url); Notify.success("Link do julgamento", "Link copiado."); }
      catch (error) { Notify.error("Não foi possível copiar o link", error.message); }
    });
    $("ami-copy-public-link").addEventListener("click", async function () {
      var campo = $("ami-public-link");
      try {
        await navigator.clipboard.writeText(campo.value);
        Notify.success("Link público de colaboração", "Link copiado.");
      } catch (_error) {
        campo.select();
        Notify.warning("Link público de colaboração", "Selecione e copie o link no campo.");
      }
    });
    ["ami-analysis-responses", "ami-global-responses"].forEach(function (corpoId) {
      var corpo = $(corpoId), outro = corpoId === "ami-analysis-responses" ? "ami-global-responses" : "ami-analysis-responses";
      if (!corpo) return;
      function selecionar(id, marcado) {
        if (marcado) analysisResponseIds.add(id); else analysisResponseIds.delete(id);
        selectedJudgeId = null; renderPairsSection();
        if ($(outro)) renderTabelaDeRespostas(outro, analysisWorkspace);
      }
      corpo.addEventListener("change", function (event) {
        var id = event.target.dataset.analysisResponse; if (!id || analysisMode !== "edit") return;
        selecionar(id, event.target.checked);
      });
      corpo.addEventListener("analysis-selection", function (event) {
        if (analysisMode !== "edit") return;
        selecionar(event.detail.id, event.detail.checked);
      });
    });
    ["ami-analysis-rc", "ami-analysis-exclude-inconsistent"].forEach(function (id) { $(id).addEventListener("change", function () { if (analysisWorkspace) renderFioDerivado(analysisWorkspace); }); });
    $("ami-analysis-calculate").addEventListener("click", consolidarRespostas);
    var draftColumns = identityColumns.concat([['dimensoes','Grupos de critérios'],['prazo','Data limite']]);
    draftColumns.forEach(function (entry) { $('ami-emails-filter-coluna').add(new Option(entry[1],entry[0])); });
    function filterDrafts() { draftSelected.clear(); draftPage = 1; renderDraftEmails(); }
    $('ami-emails-filter-coluna').onchange = function () { $('ami-emails-filter-valor').value = ''; filterDrafts(); };
    $('ami-emails-filter-valor').onchange = filterDrafts;
    SLTTable.bindFilter('ami-emails-filter', filterDrafts, function () { $('ami-emails-filter-coluna').value = ''; $('ami-emails-filter-valor').value = ''; });
    sortDrafts = SLTTable.sorting($('ami-email-list').closest('table'), function () { return [null].concat(draftColumns.map(function ([key]) { return function (row) { return draftValue(row,key); }; })); }, function () { draftPage = 1; renderDraftEmails(); });
    renderDraftEmails();
  });
})();
