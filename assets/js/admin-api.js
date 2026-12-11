(function (global) {
  function errorMessage(body) {
    if (!body) return "Erro na requisição.";
    if (typeof body.detail === "string") return body.detail;
    if (Array.isArray(body.detail)) {
      return body.detail.map((item) => item.msg || String(item)).join("; ");
    }
    return body.message || "Erro na requisição.";
  }

  async function request(path, options) {
    const E = global.SicardApiErro;
    const method = (options && options.method) || "GET";
    let res;
    try { res = await (global.SICARDBrowserLogs?.fetch || fetch)(path, { credentials: "include", ...options }); }
    catch (e) { throw E ? E.deRede(e, { method, url: path }) : e; }
    if (!res.ok) {
      const err = E ? await E.deResposta(res, { method, url: path }) : new Error(errorMessage(await res.json().catch(() => null)));
      if (res.status === 401) err.code = "UNAUTHORIZED";
      throw err;
    }
    return res.json().catch(() => null);
  }

  async function listDemandas(options) {
    return request("/api/demandas/internas" + (options?.incluirGeometria === false ? "?incluir_geometria=false" : ""));
  }

  async function getGeometriaDemanda(codigo) {
    return request(`/api/painel/geometrias/${encodeURIComponent(codigo)}`);
  }

  async function listPainelDemandas(options) {
    return request("/api/painel/demandas/internas" + (options?.incluirGeometria === false ? "?incluir_geometria=false" : ""));
  }

  async function listPainelGeometrias() {
    return request("/api/painel/geometrias");
  }

  async function getDemanda(codigo) {
    return request(`/api/demandas/internas/${encodeURIComponent(codigo)}`);
  }

  async function updateDemanda(codigo, payload) {
    return request(`/api/demandas/${encodeURIComponent(codigo)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  }

  async function deleteDemanda(codigo) {
    return request(`/api/demandas/${encodeURIComponent(codigo)}`, {
      method: "DELETE",
    });
  }

  async function aprovarDemanda(codigo, payload) {
    return request(`/api/demandas/${encodeURIComponent(codigo)}/aprovar`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {}),
    });
  }

  async function reprovarDemanda(codigo, payload) {
    return request(`/api/demandas/${encodeURIComponent(codigo)}/reprovar`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  }

  function analisePath(codigo, suffix) {
    return `/api/analise/${encodeURIComponent(codigo)}${suffix || ""}`;
  }

  async function getAnalise(codigo) {
    return request(analisePath(codigo));
  }

  async function saveAnaliseCriterios(codigo, criterios) {
    return request(analisePath(codigo, "/criterios"), {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(criterios),
    });
  }

  async function saveAnaliseAvaliacaoGeometria(codigo, avaliacao) {
    return request(analisePath(codigo, "/geometria"), {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(avaliacao),
    });
  }

  async function getAnaliseGeometriaHistorico(codigo) {
    return request(analisePath(codigo, "/geometria/historico"));
  }

  async function saveAnaliseComplemento(codigo, complemento) {
    return request(analisePath(codigo, "/complemento"), {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ complemento }),
    });
  }

  async function alterarSituacaoAnalise(codigo, acao, pedido = {}) {
    return request(analisePath(codigo, "/situacao"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ acao, ...pedido }),
    });
  }

  async function decidirAnalise(codigo, decisao) {
    return request(analisePath(codigo, "/decidir"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ decisao }),
    });
  }

  /** Baixa o parecer já persistido como Blob (a sessão vai pelo cookie). */
  async function fetchAnaliseParecerPdf(codigo, comNome = false) {
    const res = await fetch(analisePath(codigo, "/parecer.pdf"), {
      credentials: "include",
    });
    if (res.status === 401) {
      const err = new Error("Sessão expirada.");
      err.code = "UNAUTHORIZED";
      throw err;
    }
    if (!res.ok) {
      const body = await res.json().catch(() => null);
      throw new Error(errorMessage(body));
    }
    const blob = await res.blob();
    return comNome ? {blob, nome: SicardNomeArquivo.daResposta(res)} : blob;
  }

  /** Gera o relatório institucional da análise no estado atual. */
  async function fetchAnaliseRelatorioPdf(codigo, comNome = false) {
    const res = await fetch(analisePath(codigo, "/relatorio.pdf"), {
      credentials: "include",
    });
    if (res.status === 401) {
      const err = new Error("Sessão expirada.");
      err.code = "UNAUTHORIZED";
      throw err;
    }
    if (!res.ok) {
      const body = await res.json().catch(() => null);
      throw new Error(errorMessage(body));
    }
    const blob = await res.blob();
    return comNome ? {blob, nome: SicardNomeArquivo.daResposta(res)} : blob;
  }

  async function listPlanos() {
    return request("/api/planos/internas");
  }

  async function getPlano(codigo) {
    return request(`/api/planos/internas/${encodeURIComponent(codigo)}`);
  }

  async function updatePlano(codigo, payload) {
    return request(`/api/planos/${encodeURIComponent(codigo)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  }

  async function deletePlano(codigo) {
    return request(`/api/planos/${encodeURIComponent(codigo)}`, {
      method: "DELETE",
    });
  }

  async function aprovarPlano(codigo, payload) {
    return request(`/api/planos/${encodeURIComponent(codigo)}/aprovar`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {}),
    });
  }

  async function reprovarPlano(codigo, payload) {
    return request(`/api/planos/${encodeURIComponent(codigo)}/reprovar`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  }

  async function listProgramas() {
    return request("/api/programas/internas");
  }

  /* Gestor: troca plano/programa de vários registros de uma vez, com senha. */
  async function reorganizarHierarquia(tipo, itens, senha) {
    return request("/api/demandas/hierarquia", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tipo, itens, senha }),
    });
  }

  /* Analista troca o vínculo da demanda em análise. */
  async function alterarVinculoAnalise(tipo, codigo, vinculo) {
    return request("/api/demandas/analise/vinculo", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tipo, codigo, ...vinculo }),
    });
  }

  async function getPrograma(codigo) {
    return request(`/api/programas/internas/${encodeURIComponent(codigo)}`);
  }

  async function updatePrograma(codigo, payload) {
    return request(`/api/programas/${encodeURIComponent(codigo)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  }

  async function deletePrograma(codigo) {
    return request(`/api/programas/${encodeURIComponent(codigo)}`, {
      method: "DELETE",
    });
  }

  async function aprovarPrograma(codigo, payload) {
    return request(`/api/programas/${encodeURIComponent(codigo)}/aprovar`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {}),
    });
  }

  async function reprovarPrograma(codigo, payload) {
    return request(`/api/programas/${encodeURIComponent(codigo)}/reprovar`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  }

  async function listDemandasByTipo(tipo, options) {
    if (tipo === "plano") return listPlanos();
    if (tipo === "programa") return listProgramas();
    return listDemandas(options);
  }

  async function updateDemandaByTipo(tipo, codigo, payload) {
    if (tipo === "plano") return updatePlano(codigo, payload);
    if (tipo === "programa") return updatePrograma(codigo, payload);
    return updateDemanda(codigo, payload);
  }

  async function deleteDemandaByTipo(tipo, codigo) {
    if (tipo === "plano") return deletePlano(codigo);
    if (tipo === "programa") return deletePrograma(codigo);
    return deleteDemanda(codigo);
  }

  async function listObjetosAhp(params) {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.grupo) qs.set("grupo", params.grupo);
    if (params?.incluirGeometria === false) qs.set("incluir_geometria", "false");
    const q = qs.toString();
    return request(`/api/ahp/objetos${q ? `?${q}` : ""}`);
  }

  async function getObjetoAhp(codigo) {
    return request(`/api/ahp/objetos/${encodeURIComponent(codigo)}`);
  }

  async function updateObjetoAhp(codigo, payload) {
    return request(`/api/ahp/objetos/${encodeURIComponent(codigo)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  }

  async function listStatusDemanda() {
    return request("/api/dominios/status-demanda");
  }

  async function listTransicoesStatusDemanda() {
    return request("/api/dominios/transicoes-status-demanda");
  }

  async function listStatusObjetoAhp() {
    return request("/api/dominios/status-objeto-ahp");
  }

  async function authRequest(path, options = {}, observation = {}) {
    const started = performance.now();
    const timeout = AbortSignal.timeout(path.endsWith('/login') ? 45000 : 12000);
    const signal = observation.signal ? AbortSignal.any([timeout, observation.signal]) : timeout;
    const meta = { tentativa: observation.tentativa || 0, rota: path, metodo: options.method || 'GET' };
    const report = (event, data, level = 'info') => {
      try { observation.log?.(event, { ...meta, ...data }, level); } catch { /* observacao nao altera a requisicao */ }
    };
    report('http.inicio', {});
    let status = 0;
    try {
      const response = await fetch(path, { credentials: 'include', cache: 'no-store', ...options, signal });
      status = response.status;
      const body = await response.json().catch(error => {
        if (signal.aborted) throw error;
        throw new Error('O servidor retornou uma resposta inválida. Tente novamente.');
      });
      if (!response.ok) {
        const error = new Error(status === 401 ? 'Acesso negado. Usuário ou senha incorretos.' : status === 503
          ? 'O serviço de autenticação está indisponível. Tente novamente em instantes.'
          : status === 422 ? 'Confira o usuário e a senha informados.'
          : 'Não foi possível concluir o acesso. Tente novamente.');
        error.status = status;
        throw error;
      }
      report('http.concluido', { status_http: status, duracao_ms: Math.round(performance.now() - started) });
      return body;
    } catch (cause) {
      report('http.falhou', { status_http: status, duracao_ms: Math.round(performance.now() - started),
        motivo: timeout.aborted ? 'timeout' : signal.aborted ? 'cancelado' : status ? 'resposta_rejeitada' : 'rede' }, signal.aborted && !timeout.aborted ? 'info' : 'error');
      if (timeout.aborted) throw new Error('O servidor demorou para responder. Tente novamente. Se o login foi concluído, atualizar a página recupera a sessão.');
      if (!status && !signal.aborted) throw new Error('Não foi possível conectar ao servidor. Confira a conexão e tente novamente.');
      throw cause;
    }
  }

  async function login(username, senha, permanecer_conectado = false, observation = {}) {
    return authRequest('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username, senha, permanecer_conectado }),
    }, observation);
  }

  async function fetchSession(observation = {}) {
    return authRequest('/api/auth/session', {}, observation);
  }

  async function logout() {
    return request("/api/auth/logout", { method: "POST" });
  }

  global.SLTAdminApi = {
    listDemandas,
    listPainelDemandas,
    listPainelGeometrias,
    getGeometriaDemanda,
    getDemanda,
    updateDemanda,
    deleteDemanda,
    aprovarDemanda,
    reprovarDemanda,
    getAnalise,
    saveAnaliseCriterios,
    saveAnaliseAvaliacaoGeometria,
    getAnaliseGeometriaHistorico,
    saveAnaliseComplemento,
    alterarSituacaoAnalise,
    decidirAnalise,
    fetchAnaliseParecerPdf,
    fetchAnaliseRelatorioPdf,
    listPlanos,
    getPlano,
    updatePlano,
    deletePlano,
    aprovarPlano,
    reprovarPlano,
    listProgramas,
    getPrograma,
    updatePrograma,
    deletePrograma,
    aprovarPrograma,
    reprovarPrograma,
    listDemandasByTipo,
    updateDemandaByTipo,
    reorganizarHierarquia,
    alterarVinculoAnalise,
    deleteDemandaByTipo,
    listObjetosAhp,
    getObjetoAhp,
    updateObjetoAhp,
    listStatusDemanda,
    listTransicoesStatusDemanda,
    listStatusObjetoAhp,
    login,
    fetchSession,
    logout,
  };
})(window);
