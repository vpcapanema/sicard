(function (global) {
  const CADASTRO_INSTITUICAO_URL = "https://56.125.163.194/cadastro/instituicao";
  const CADASTRO_PESSOA_URL = "https://56.125.163.194/cadastro/pessoa/";

  async function apiGet(path) {
    const res = await (window.SICARDBrowserLogs?.fetch || fetch)(path);
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || err.message || `HTTP ${res.status}`);
    }
    return res.json();
  }

  async function checkApi() {
    try {
      const res = await (window.SICARDBrowserLogs?.fetch || fetch)("/api/health");
      if (!res.ok) throw new Error("HTTP " + res.status);
      return true;
    } catch {
      throw new Error("Não foi possível conectar ao servidor. Verifique sua conexão e tente novamente.");
    }
  }

  async function listInstituicoes() {
    const body = await apiGet("/api/instituicoes");
    return body.data || [];
  }

  async function listPessoas() {
    // /api/pessoas já exige sessão; sem ela responde 401 e a mensagem abaixo é usada.
    const pessoas = [];
    let page = 1;
    let body;
    do {
      body = await apiGet(`/api/pessoas?page=${page}&limit=200`).catch((err) => {
        if (/HTTP 401|sessão|login/i.test(err.message)) throw new Error("Faça login no SICARD para consultar representantes e seus contatos.");
        throw err;
      });
      pessoas.push(...(body.data || []));
      page += 1;
    } while (page <= body.pages);
    return pessoas;
  }

  function labelInstituicao(inst) {
    if (!inst) return "—";
    return inst.razao_social || inst.nome || inst.nome_fantasia || inst.id;
  }

  function cnpjDisplay(inst) {
    if (!inst) return "";
    return inst.cnpj_masked || formatCnpj(inst.cnpj) || "";
  }

  function formatCnpj(raw) {
    const d = String(raw || "").replace(/\D/g, "");
    if (d.length !== 14) return raw || "";
    return d.replace(/^(\d{2})(\d{3})(\d{3})(\d{4})(\d{2})$/, "$1.$2.$3/$4-$5");
  }

  function findInstituicao(list, id) {
    return (list || []).find((x) => String(x.id) === String(id));
  }

  function findPessoa(list, id) {
    return (list || []).find((x) => String(x.id) === String(id));
  }

  function labelPessoa(p) {
    if (!p) return "—";
    return p.nome_completo || p.nome || p.id;
  }

  function formatTelefone(raw) {
    const d = String(raw || "").replace(/\D/g, "");
    if (d.length === 11) return d.replace(/^(\d{2})(\d{5})(\d{4})$/, "($1) $2-$3");
    if (d.length === 10) return d.replace(/^(\d{2})(\d{4})(\d{4})$/, "($1) $2-$3");
    return raw || "";
  }

  global.SLTSigmaRead = {
    CADASTRO_INSTITUICAO_URL,
    CADASTRO_PESSOA_URL,
    checkApi,
    listInstituicoes,
    listPessoas,
    labelInstituicao,
    labelPessoa,
    formatTelefone,
    cnpjDisplay,
    findInstituicao,
    findPessoa,
  };
})(window);
