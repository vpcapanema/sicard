(() => {
  const tema = document.getElementById("resultados-tema");
  const territorio = document.getElementById("resultados-territorio");
  const status = document.getElementById("resultados-publicos-status");
  const lista = document.getElementById("resultados-publicos-lista");
  const mais = document.getElementById("resultados-publicos-mais");
  const ordem = new Intl.Collator("pt-BR", { sensitivity: "base", numeric: true });
  const numero = new Intl.NumberFormat("pt-BR", { minimumFractionDigits: 4, maximumFractionDigits: 4 });
  const tipos = { plano: "Plano", programa: "Programa", projeto: "Projeto" };
  const campos = [
    ["Elegibilidade territorial", "elegibilidade"],
    ["Índice de risco ambiental e territorial", "indice_risco"],
    ["Índice de favorabilidade territorial", "indice_territorial"],
    ["Índice de favorabilidade de rede", "indice_rede"],
    ["Índice de avaliação multiatributo", "indice_prioridade"],
  ];
  let demandas = [];
  let limite = 25;

  function elemento(tag, texto) {
    const node = document.createElement(tag);
    if (texto != null) node.textContent = texto;
    return node;
  }

  function regraTerritorio(demanda) {
    const cadastro = demanda.complementos?.regionalidades || {};
    const nomes = Object.entries(cadastro).flatMap(([tipo, valores]) =>
      tipo !== "estado" && Array.isArray(valores)
        ? valores.map(valor => typeof valor === "string" ? valor : valor?.nome)
        : []);
    return [...new Set([...(demanda.abrangencia || []), ...nomes].filter(Boolean))].sort(ordem.compare);
  }

  function opcoes(seletor, valores) {
    const unicos = [...new Set(valores.filter(Boolean))].sort(ordem.compare);
    seletor.append(...unicos.map(valor => new Option(valor, valor)));
    seletor.disabled = !unicos.length;
  }

  function ficha(demanda) {
    const item = elemento("details");
    item.className = "painel-hierarquizacao-resultados";
    item.append(elemento("summary", demanda.nome + " · " + demanda.id));
    item.append(elemento("p", [demanda.tema, demanda.territorios.join(", ")].filter(Boolean).join(" · ")));
    for (const resultado of demanda.hierarquizacoes) {
      item.append(elemento("h3", resultado.nome));
      const indicadores = elemento("dl");
      for (const [rotulo, chave] of campos) {
        const valor = resultado[chave];
        indicadores.append(elemento("dt", rotulo),
          elemento("dd", Number.isFinite(valor) ? numero.format(valor) : valor || "Não calculado"));
      }
      item.append(indicadores);
    }
    return item;
  }

  function render() {
    const resultados = demandas.filter(demanda =>
      (!tema.value || tema.value === demanda.tema) &&
      (!territorio.value || demanda.territorios.includes(territorio.value)));
    const visiveis = resultados.slice(0, limite);
    lista.replaceChildren(...visiveis.map(ficha));
    status.textContent = resultados.length
      ? `${visiveis.length} de ${resultados.length} demandas com resultados publicados.`
      : "Nenhuma demanda com resultados publicados para os filtros selecionados.";
    mais.hidden = visiveis.length >= resultados.length;
  }

  async function carregar() {
    const [resposta, catalogo] = await Promise.all([
      fetch("/api/painel/demandas?incluir_geometria=false"),
      fetch("/config/referencia-classificacao.json").then(r => r.ok ? r.json() : {}).catch(() => ({})),
    ]);
    if (!resposta.ok) throw new Error("Não foi possível consultar os resultados publicados.");
    const temas = new Map([...(catalogo.frentes_pli || []), ...(catalogo.eixos_pef || [])].map(i => [i.id, i.nome]));
    demandas = (await resposta.json()).filter(d => d.hierarquizacoes?.length).map(d => ({
      ...d,
      tema: temas.get(d.classificacao?.frente_id || d.classificacao?.eixo_id) || d.plano_nome || tipos[d.tipo],
      territorios: regraTerritorio(d),
    })).sort((a, b) => ordem.compare(a.nome, b.nome) || ordem.compare(a.id, b.id));
    opcoes(tema, demandas.map(d => d.tema));
    opcoes(territorio, demandas.flatMap(d => d.territorios));
    render();
  }

  [tema, territorio].forEach(seletor => seletor.addEventListener("change", () => { limite = 25; render(); }));
  mais.addEventListener("click", () => { limite += 25; render(); });
  carregar().catch(error => { status.textContent = error.message; });
})();
