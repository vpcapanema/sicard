(() => {
  const id = nome => document.getElementById(nome);
  const tabela = id("encaminhamentos-tabela");
  const status = id("encaminhamento-status");
  const form = id("encaminhamento-form");
  const rodada = id("encaminhamento-rodada");
  const demanda = id("encaminhamento-demanda");
  const responsavel = id("encaminhamento-responsavel");
  const aval = id("encaminhamento-aval");
  const enviar = id("encaminhamento-enviar");
  const ordem = new Intl.Collator("pt-BR", { sensitivity: "base", numeric: true });
  const data = new Intl.DateTimeFormat("pt-BR", {
    dateStyle: "short", timeStyle: "short", timeZone: "America/Sao_Paulo",
  });
  let rodadas = [];
  let enviando = false;

  async function api(url, options = {}) {
    const response = await fetch(url, options);
    if (!response.ok) throw await SicardApiErro.deResposta(response, { url, method: options.method || "GET" });
    return response.json();
  }

  async function atualizarLista() {
    const registros = await api("/api/encaminhamentos");
    const body = tabela.tBodies[0];
    body.replaceChildren();
    for (const registro of registros) {
      const linha = body.insertRow();
      for (const valor of [
        `${registro.demanda_nome} · ${registro.demanda_codigo}`,
        `${registro.rodada_nome} · ${registro.rodada_codigo}`,
        "Encaminhada para implementação", registro.responsavel_nome, registro.referencia_aval,
        registro.remetente_nome, data.format(new Date(registro.enviado_em)),
      ]) {
        linha.insertCell().textContent = valor;
      }
    }
    tabela.hidden = false;
    SLTAnalysisTable(tabela);
  }

  function sincronizarEnviar() {
    enviar.disabled = enviando || !rodada.value || !demanda.value || !responsavel.value || !aval.value.trim();
  }

  function atualizarDemandas() {
    const registro = rodadas.find(item => item.codigo === rodada.value);
    const objetos = (registro?.ranking || []).filter(item => item.codigo && item.nome);
    objetos.sort((a, b) => ordem.compare(a.nome, b.nome));
    demanda.replaceChildren(new Option("Selecione a demanda", ""),
      ...objetos.map(item => new Option(`${item.nome} · ${item.codigo}`, item.codigo)));
    demanda.disabled = !objetos.length;
    sincronizarEnviar();
  }

  async function prepararFormulario() {
    const [lista, pessoas] = await Promise.all([
      api("/api/ahp/hierarquizacoes"), api("/api/encaminhamentos/responsaveis"),
    ]);
    rodadas = lista.filter(item => item.status === "homologada" && item.ranking?.length)
      .sort((a, b) => ordem.compare(a.nome, b.nome));
    rodada.append(...rodadas.map(item => new Option(`${item.nome} · ${item.codigo}`, item.codigo)));
    responsavel.append(...pessoas.map(item => new Option(item.nome, item.id)));
    rodada.disabled = !rodadas.length;
    responsavel.disabled = !pessoas.length;
    rodada.addEventListener("change", atualizarDemandas);
    [demanda, responsavel, aval].forEach(campo => campo.addEventListener("input", sincronizarEnviar));
  }

  form?.addEventListener("submit", async event => {
    event.preventDefault();
    if (enviando || enviar.disabled || !form.reportValidity()) return;
    const body = {
      rodada_codigo: rodada.value, demanda_codigo: demanda.value,
      responsavel_id: responsavel.value, referencia_aval: aval.value.trim(),
    };
    enviando = true;
    sincronizarEnviar();
    try {
      const confirmou = await ProcessFeedback.confirmar({
        title: "Encaminhar para implementação",
        message: `Encaminhar ${demanda.selectedOptions[0].textContent} para ${responsavel.selectedOptions[0].textContent}?`,
        confirmLabel: "Encaminhar para implementação",
      });
      if (!confirmou) return;
      await api("/api/encaminhamentos", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      });
      form.reset();
      atualizarDemandas();
      status.textContent = "Demanda encaminhada para implementação. O registro está disponível na caixa do responsável.";
      try {
        await atualizarLista();
      } catch {
        status.textContent += " Atualize a página para consultar a lista.";
      }
    } catch (error) {
      status.textContent = error.message;
    } finally {
      enviando = false;
      sincronizarEnviar();
    }
  });

  atualizarLista().then(() => { if (status.textContent.startsWith("Carregando")) status.textContent = ""; })
    .catch(error => { status.textContent = error.message; });
  if (form) prepararFormulario().catch(error => { status.textContent = error.message; });
})();
