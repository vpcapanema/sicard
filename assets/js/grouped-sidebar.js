(function (global) {
  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function escapeAttr(value) {
    return escapeHtml(value).replace(/'/g, "&#39;");
  }

  function visibilityToggleHtml(scope, attrs, checked, labelText) {
    const scopeClass = scope === "group" ? "layer-visibility-input--group" : "layer-visibility-input--record";
    const attrPairs = Object.entries(attrs || {})
      .map(([k, v]) => ` data-${k}="${escapeAttr(v)}"`)
      .join("");
    const idSource = [scope, attrs?.["group-id"], attrs?.["record-id"], attrs?.["instance-id"]].filter(Boolean).join("-");
    const inputId = `vis-${String(idSource).replace(/[^a-zA-Z0-9_-]/g, "_")}`;
    const inputName = scope === "group" ? "visibilidade_grupo" : "visibilidade_demanda";
    const text = labelText || "Visível no mapa";
    return `<label class="layer-visibility-toggle" for="${escapeAttr(inputId)}" title="Visibilidade no mapa">
      <input id="${escapeAttr(inputId)}" name="${inputName}" type="checkbox" class="layer-visibility-input ${scopeClass}"${attrPairs}${checked ? " checked" : ""}>
      <span class="sr-only">${escapeHtml(text)}</span>
    </label>`;
  }

  function recordMarkup(record, options) {
    const getRecordId = options.getRecordId || ((r) => r.id);
    const getRecordLabel = options.getRecordLabel || ((r) => r.nome || r.id);
    const getRecordBadgeHtml = options.getRecordBadgeHtml || (() => "");
    const getRecordGroupId = options.getRecordGroupId || (() => "");
    const sectionsFor = options.sectionsFor || (() => options.sections || []);
    const selectedId = options.selectedId ?? null;
    const visibility = options.visibility;

    const id = getRecordId(record);
    const groupId = getRecordGroupId(record);
    const getRecordKey = options.getRecordKey || ((r) => String(getRecordId(r)));
    const recordKey = getRecordKey(record);
    const selected = id === selectedId;
    const sectionDomId = String(`${groupId}-${id}-${options.instanceId || ""}`).replace(/[^a-zA-Z0-9_-]/g, "_");
    const sections = sectionsFor(record) || [];
    const recordVisible = visibility ? visibility.isRecordVisible(groupId, id) : true;
    const groupVisible = visibility ? visibility.isGroupVisible(groupId) : true;

    const sectionsHtml = sections.length
      ? `<nav id="record-sections-${escapeAttr(sectionDomId)}"
            class="layer-group-body admin-record-sections admin-dashboard-nav"
            aria-label="Seções do registro">
            ${sections
              .map(
                (section) => `
              <a href="#${escapeAttr(section.id)}" class="layer-row">
                <span class="layer-row-line"><span class="layer-name">${escapeHtml(section.label)}</span></span>
              </a>`
              )
              .join("")}
          </nav>`
      : "";

    const visHtml = visibility && options.showRecordVisibility !== false
      ? visibilityToggleHtml(
          "record",
          { "record-id": id, "group-id": groupId, "instance-id": options.instanceId || "" },
          recordVisible && groupVisible,
          `Exibir ${getRecordLabel(record)} no mapa`
        )
      : "";

    const nameClass = options.onRecordReorder ? "layer-group-name layer-group-name--reorderable" : "layer-group-name";

    return `
      <div class="layer-group layer-group--record${selected ? " is-selected" : ""}${selected ? "" : " collapsed"}${recordVisible && groupVisible ? "" : " is-map-hidden"}"
        data-record-id="${escapeAttr(id)}" data-record-key="${escapeAttr(recordKey)}" data-group-id="${escapeAttr(groupId)}">
        <div class="layer-group-header-row">
          ${visHtml}
          <button type="button" class="layer-group-header layer-group-header--record"
            aria-expanded="${selected ? "true" : "false"}"
            ${sections.length ? `aria-controls="record-sections-${escapeAttr(sectionDomId)}"` : ""}>
            <span class="layer-group-toggle" aria-hidden="true">▼</span>
            <span class="${nameClass}">${escapeHtml(getRecordLabel(record))}</span>
            ${getRecordBadgeHtml(record)}
          </button>
        </div>
        ${options.hierarquizacao ? resultadosHierarquizacaoHtml([options.hierarquizacao]) : ""}
        ${sectionsHtml}
      </div>`;
  }

  let suppressRecordClick = false;

  function bindRecordClicks(container, options) {
    const selectedId = options.selectedId ?? null;
    container.querySelectorAll(".layer-group--record").forEach((group) => {
      const btn = group.querySelector(".layer-group-header--record");
      btn.addEventListener("click", (ev) => {
        if (suppressRecordClick) {
          ev.preventDefault();
          ev.stopPropagation();
          return;
        }
        const id = group.dataset.recordId;
        if (id === selectedId) {
          const collapsed = group.classList.toggle("collapsed");
          btn.setAttribute("aria-expanded", String(!collapsed));
          return;
        }
        const record = (options.findRecord || (() => null))(id);
        options.onSelect?.(id, record, btn);
      });
    });
  }

  /* A caixa do grupo reflete as demandas do grupo: todas marcadas → marcada;
     nenhuma → desmarcada; algumas → estado parcial (indeterminate, "–"). */
  function syncGroupVisibilityInput(groupEl) {
    const input = groupEl?.querySelector(":scope > .layer-group-header-row .layer-visibility-input--group");
    if (!input) return;
    const estados = new Map();
    groupEl.querySelectorAll(".layer-visibility-input--record").forEach((cb) => {
      estados.set(cb.dataset.recordId, cb.checked);
    });
    if (!estados.size) return;
    const marcados = [...estados.values()].filter(Boolean).length;
    input.checked = marcados === estados.size;
    input.indeterminate = marcados > 0 && marcados < estados.size;
    groupEl.classList.toggle("is-map-hidden", marcados === 0);
  }

  function bindVisibilityControls(container, options) {
    if (!options.visibility) return;

    container.querySelectorAll(".layer-group--tipo").forEach(syncGroupVisibilityInput);

    if (options.onGroupVisibilityChange) {
      container.querySelectorAll(".layer-visibility-input--group").forEach((input) => {
        input.addEventListener("click", (ev) => ev.stopPropagation());
        input.addEventListener("change", (ev) => {
          ev.stopPropagation();
          const groupEl = input.closest(".layer-group--tipo");
          input.indeterminate = false;
          groupEl?.classList.toggle("is-map-hidden", !input.checked);
          groupEl?.querySelectorAll(".layer-group--record").forEach((row) => {
            row.classList.toggle("is-map-hidden", !input.checked);
            const checkbox = row.querySelector(":scope > .layer-group-header-row .layer-visibility-input--record");
            if (checkbox) checkbox.checked = input.checked;
          });
          options.onGroupVisibilityChange(input.dataset.groupId, input.checked);
        });
      });
    }

    if (options.onRecordVisibilityChange) {
      container.querySelectorAll(".layer-visibility-input--record").forEach((input) => {
        input.addEventListener("click", (ev) => ev.stopPropagation());
        input.addEventListener("change", (ev) => {
          ev.stopPropagation();
          options.onRecordVisibilityChange(input.dataset.groupId, input.dataset.recordId, input.checked);
          container.querySelectorAll(".layer-group--record").forEach(row => {
            if (row.dataset.groupId !== input.dataset.groupId || row.dataset.recordId !== input.dataset.recordId) return;
            row.classList.toggle("is-map-hidden", !input.checked || !options.visibility.isGroupVisible(input.dataset.groupId));
            const checkbox = row.querySelector(".layer-visibility-input--record");
            if (checkbox) checkbox.checked = input.checked;
          });
          syncGroupVisibilityInput(input.closest(".layer-group--tipo"));
        });
      });
    }
  }

  function bindRecordReorder(container, options) {
    if (!options.onRecordReorder) return;

    const DRAG_THRESHOLD = 6;

    container.querySelectorAll(".layer-group--tipo").forEach((tipoGroup) => {
      const groupId = tipoGroup.dataset.groupId;
      const list = tipoGroup.querySelector(".admin-records-list");
      if (!list) return;

      list.querySelectorAll(".layer-group-name--reorderable").forEach((nameEl) => {
        nameEl.addEventListener("pointerdown", (ev) => {
          if (ev.button !== 0) return;

          const record = nameEl.closest(".layer-group--record");
          if (!record || record.dataset.groupId !== groupId) return;

          const startY = ev.clientY;
          let dragging = record;
          let dragActive = false;

          const clearIndicators = () => {
            list.querySelectorAll(".layer-group--record").forEach((row) => {
              row.classList.remove("is-layer-drag-over-top", "is-layer-drag-over-bottom");
            });
          };

          const onMove = (moveEv) => {
            if (!dragging) return;
            if (!dragActive && Math.abs(moveEv.clientY - startY) < DRAG_THRESHOLD) return;

            if (!dragActive) {
              dragActive = true;
              dragging.classList.add("is-layer-dragging");
              document.body.classList.add("is-layer-reorder-active");
            }

            moveEv.preventDefault();
            list.querySelectorAll(".layer-group--record").forEach((row) => {
              if (row === dragging || row.dataset.groupId !== groupId) {
                row.classList.remove("is-layer-drag-over-top", "is-layer-drag-over-bottom");
                return;
              }
              const rect = row.getBoundingClientRect();
              const before = moveEv.clientY < rect.top + rect.height / 2;
              row.classList.toggle("is-layer-drag-over-top", before);
              row.classList.toggle("is-layer-drag-over-bottom", !before);
            });
          };

          const onUp = () => {
            document.removeEventListener("pointermove", onMove);
            document.removeEventListener("pointerup", onUp);
            document.removeEventListener("pointercancel", onUp);
            document.body.classList.remove("is-layer-reorder-active");

            if (dragActive && dragging) {
              const target = [...list.querySelectorAll(".layer-group--record")].find((row) => {
                if (row === dragging || row.dataset.groupId !== groupId) return false;
                return (
                  row.classList.contains("is-layer-drag-over-top") ||
                  row.classList.contains("is-layer-drag-over-bottom")
                );
              });

              if (target) {
                const before = target.classList.contains("is-layer-drag-over-top");
                if (before) target.before(dragging);
                else target.after(dragging);

                const keys = [...list.querySelectorAll(".layer-group--record")].map(
                  (row) => row.dataset.recordKey || row.dataset.recordId
                );
                options.onRecordReorder(groupId, keys);
              }

              suppressRecordClick = true;
              setTimeout(() => {
                suppressRecordClick = false;
              }, 0);
            }

            dragging?.classList.remove("is-layer-dragging");
            clearIndicators();
            dragging = null;
          };

          document.addEventListener("pointermove", onMove);
          document.addEventListener("pointerup", onUp);
          document.addEventListener("pointercancel", onUp);
        });
      });
    });
  }

  function bindGroupLabelToggle(container, options) {
    if (!options.onGroupLabelToggle) return;
    container.querySelectorAll(".layer-group-label-toggle").forEach((btn) => {
      btn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const groupId = btn.dataset.groupId;
        const next = !btn.classList.contains("is-active");
        btn.classList.toggle("is-active", next);
        btn.setAttribute("aria-pressed", String(next));
        options.onGroupLabelToggle(groupId, next);
      });
    });
  }

  function groupLabelToggleHtml(group, options) {
    if (!options.onGroupLabelToggle) return "";
    const on = !!options.groupLabelsOn?.[group.id];
    return `<button type="button" class="layer-group-label-toggle${on ? " is-active" : ""}"
      data-group-id="${escapeAttr(group.id)}"
      aria-pressed="${on ? "true" : "false"}"
      aria-label="Exibir rótulos de ${escapeAttr(group.label)} no mapa"
      title="Rótulos no mapa">
      <span class="layer-group-label-toggle-icon layer-group-label-toggle-icon--${escapeAttr(group.id)}" aria-hidden="true"></span>
    </button>`;
  }

  const tipoExpandStateByContainer = new Map();

  function expandStateForContainer(container) {
    const key = container.id || container.getAttribute("aria-label") || "sidebar";
    if (!tipoExpandStateByContainer.has(key)) tipoExpandStateByContainer.set(key, {});
    return tipoExpandStateByContainer.get(key);
  }

  function sortRecordsForGroup(group, options, getRecordKey) {
    const records = group.records || [];
    const order = options.recordOrder?.[group.id];
    if (!order?.length) return records;
    return [...records].sort((a, b) => {
      const ka = getRecordKey(a);
      const kb = getRecordKey(b);
      const ia = order.indexOf(ka);
      const ib = order.indexOf(kb);
      if (ia === -1 && ib === -1) return 0;
      if (ia === -1) return 1;
      if (ib === -1) return -1;
      return ia - ib;
    });
  }

  function resultadosHierarquizacaoHtml(rodadas = []) {
    const valor = n => typeof n === "number" && Number.isFinite(n) ? escapeHtml(n.toFixed(4)) : "Não calculado";
    const pesos = (p, ausentes = "Não registrados") => Object.entries(p || {}).map(([nome, peso]) => `${escapeHtml(nome)}: ${valor(peso)}`).join("; ") || ausentes;
    return rodadas.map(h => `<details class="painel-hierarquizacao-resultados">
      <summary>${escapeHtml(h.nome)} — ${escapeHtml(h.codigo)}${h.posicao != null ? ` · ${escapeHtml(h.posicao)}º` : ""}</summary>
      <dl>
        <dt>Situação da rodada</dt><dd>${escapeHtml(statusHierarquizacaoLabel(h.status))}</dd>
        ${h.grupo_nome || h.grupo_codigo ? `<dt>Grupo comparável</dt><dd>${escapeHtml(h.grupo_nome || h.grupo_codigo)}${h.grupo_nome && h.grupo_codigo ? ` — ${escapeHtml(h.grupo_codigo)}` : ""}</dd>` : ""}
        ${h.desatualizada ? "<dt>Validade</dt><dd>Resultados desatualizados; recálculo necessário.</dd>" : ""}
        <dt>Elegibilidade territorial</dt><dd>${escapeHtml(h.elegibilidade || "Não calculada")}</dd>
        <dt>Índice de risco ambiental e territorial</dt><dd>${valor(h.indice_risco)}</dd>
        <dt>Índice de favorabilidade de rede</dt><dd>${valor(h.indice_rede)}</dd>
        <dt>Índice de favorabilidade territorial</dt><dd>${valor(h.indice_territorial)}</dd>
        <dt>Índice de prioridade</dt><dd>${valor(h.indice_prioridade)}</dd>
        <dt>Pesos da prioridade</dt><dd>${pesos(h.pesos_prioridade)}</dd>
        <dt>Operador da síntese</dt><dd>${escapeHtml(h.operador || "Não registrado")}</dd>
        <dt>Pesos da síntese</dt><dd>${pesos(h.pesos_sintese, "Não disponíveis para reconstituir o resultado")}</dd>
        <dt>Índice geral de hierarquização</dt><dd>${valor(h.indice_final)}</dd>
        <dt>Posição no grupo</dt><dd>${h.posicao != null ? `${escapeHtml(h.posicao)}º` : "Sem posição"}</dd>
      </dl>
    </details>`).join("");
  }

  function statusHierarquizacaoLabel(status) {
    return ({em_julgamento: "Em julgamento", calculada: "Finalizado — Ranking calculado",
      homologada: "Finalizada e homologada", arquivada: "Arquivada"})[status] || status;
  }

  function recordsBody(group, records, options, expandState) {
    const markup = (r, extra = {}) => recordMarkup(r, {
      ...options, getRecordGroupId: rec => options.getRecordGroupId(rec, group), ...extra,
    });
    if (!options.getRecordSubgroups) return records.map(r => markup(r)).join("");
    const subgrupos = new Map(), livres = [];
    records.forEach(r => {
      const rodadas = options.getRecordSubgroups(r) || [];
      if (!rodadas.length) livres.push(r);
      rodadas.forEach(h => {
        if (!subgrupos.has(h.codigo)) subgrupos.set(h.codigo, {rodada: h, records: []});
        subgrupos.get(h.codigo).records.push({record: r, rodada: h});
      });
    });
    const gruposHtml = [...subgrupos.values()].map(({rodada, records: membros}) => {
      const chave = `${group.id}:hierarquizacao:${rodada.codigo}`;
      if (membros.some(({record}) => options.getRecordId(record) === options.selectedId)) expandState[chave] = true;
      const open = expandState[chave] !== false;
      return `<div class="layer-group layer-group--hierarquizacao${open ? "" : " collapsed"}" data-hierarquizacao="${escapeAttr(rodada.codigo)}" data-expand-key="${escapeAttr(chave)}">
        <div class="layer-group-header-row">
          <button type="button" class="layer-group-header layer-group-header--hierarquizacao" aria-expanded="${open}">
            <span class="layer-group-toggle" aria-hidden="true">▼</span>
            <span class="layer-group-name">${escapeHtml(rodada.nome)}<small class="painel-hierarquizacao-situacao">${escapeHtml(statusHierarquizacaoLabel(rodada.status))}</small></span>
            <span class="layer-group-active-count">${membros.length}</span>
          </button>
        </div>
        <div class="layer-group-body">${membros.map(({record, rodada: h}) => markup(record, {
          instanceId: rodada.codigo, hierarquizacao: h, onRecordReorder: null,
        })).join("")}</div>
      </div>`;
    }).join("");
    return gruposHtml + livres.map(r => markup(r)).join("");
  }

  function renderGroupedDemandasSidebar(options) {
    const container = document.querySelector(options.containerSelector || "#records-list");
    if (!container) return;

    container.classList.add("demandas-tree");

    const groups = options.groups || [];
    const getRecordId = options.getRecordId || ((r) => r.id);
    const getRecordGroupId = options.getRecordGroupId || ((r, g) => g.id);
    const getRecordKey = options.getRecordKey || ((r) => String(getRecordId(r)));
    const total = groups.reduce(
      (acc, g) => acc + sortRecordsForGroup(g, options, getRecordKey).length,
      0
    );
    const selectedId = options.selectedId ?? null;
    const visibility = options.visibility;

    const countEl = options.countSelector
      ? document.querySelector(options.countSelector)
      : document.querySelector("#records-count");
    if (countEl) countEl.textContent = total ? String(total) : "";

    const emptyEl = options.emptySelector
      ? document.querySelector(options.emptySelector)
      : null;
    if (emptyEl) emptyEl.classList.toggle("hidden", total > 0);

    if (!total) {
      container.innerHTML = `<p class="layers-empty">${escapeHtml(options.emptyMessage || "Nenhuma demanda registrada.")}</p>`;
      return;
    }

    const allRecords = groups.flatMap((g) => g.records || []);
    const findRecord = (id) => allRecords.find((r) => getRecordId(r) === id);
    const expandState = expandStateForContainer(container);
    if (options.defaultGroupsExpanded) {
      groups.forEach((group) => {
        if (expandState[group.id] === undefined) expandState[group.id] = true;
      });
    }
    (options.forceExpandGroupIds || []).forEach((id) => {
      expandState[id] = true;
    });

    container.innerHTML = groups
      .map((group) => {
        const records = sortRecordsForGroup(group, options, getRecordKey);
        const hasSelected = records.some((r) => getRecordId(r) === selectedId);
        if (hasSelected) expandState[group.id] = true;
        const open = expandState[group.id] === true;
        const groupVisible = visibility ? visibility.isGroupVisible(group.id) : true;
        const visHtml = visibility
          ? visibilityToggleHtml(
              "group",
              { "group-id": group.id },
              groupVisible,
              `Exibir ${group.label || group.nome || group.id} no mapa`
            )
          : "";
        const body = records.length
          ? recordsBody(group, records, {...options, getRecordId, getRecordGroupId}, expandState)
          : `<p class="layers-empty layers-empty--nested">${escapeHtml(group.emptyMessage || "Nenhum registro.")}</p>`;
        return `
          <div class="layer-group layer-group--tipo${open ? "" : " collapsed"}${groupVisible ? "" : " is-map-hidden"}" data-group-id="${escapeAttr(group.id)}">
            <div class="layer-group-header-row layer-group-header-row--tipo">
              ${visHtml}
              <button type="button" class="layer-group-header layer-group-header--section layer-group-header--tipo"
                aria-expanded="${open ? "true" : "false"}">
                <span class="layer-group-toggle" aria-hidden="true">▼</span>
                <span class="layer-group-name layer-group-name--tipo">${escapeHtml((group.label || "").toUpperCase())}</span>
                ${groupLabelToggleHtml(group, options)}
                <span class="layer-group-active-count">${records.length || ""}</span>
              </button>
            </div>
            <div class="layer-group-body admin-records-list">${body}</div>
          </div>`;
      })
      .join("");

    container.querySelectorAll(".layer-group--tipo > .layer-group-header-row > .layer-group-header").forEach((btn) => {
      btn.addEventListener("click", () => {
        const grp = btn.closest(".layer-group--tipo");
        const collapsed = grp.classList.toggle("collapsed");
        btn.setAttribute("aria-expanded", String(!collapsed));
        const groupId = grp.dataset.groupId;
        if (groupId) expandState[groupId] = !collapsed;
      });
      container.querySelectorAll(".layer-group-header--hierarquizacao").forEach(btn => {
        btn.addEventListener("click", () => {
          const group = btn.closest(".layer-group--hierarquizacao");
          const collapsed = group.classList.toggle("collapsed");
          btn.setAttribute("aria-expanded", String(!collapsed));
          expandState[group.dataset.expandKey] = !collapsed;
        });
      });
    });

    bindRecordClicks(container, { ...options, findRecord });
    bindVisibilityControls(container, options);
    bindRecordReorder(container, options);
    bindGroupLabelToggle(container, options);
  }

  /* Árvore única de demandas: plano > programa > projeto, sem grupos por tipo.
     options.records: lista plana; options.getRecordParentKey(r) devolve a chave
     (getRecordKey) do pai ou null; pai ausente ou oculto sobe para o avô/raiz.
     options.isRecordHidden(r): nó que não aparece (filhos sobem de nível).
     options.groupNodes: [{key, label, parentKey, tag}] nós de agrupamento sem
     registro próprio (ex.: plano setorial); só aparecem quando têm filhos. */
  function renderTreeDemandasSidebar(options) {
    const container = document.querySelector(options.containerSelector || "#records-list");
    if (!container) return;
    container.classList.add("demandas-tree");

    const grupos = (options.groupNodes || []).map((g) => ({ ...g, __grupoNo: true }));
    const records = [...grupos, ...(options.records || [])];
    const getRecordId = options.getRecordId || ((r) => r.id);
    const recordKeyOf = options.getRecordKey || ((r) => String(getRecordId(r)));
    const recordParentOf = options.getRecordParentKey || (() => null);
    const isGrupo = (r) => r?.__grupoNo === true;
    const getRecordKey = (r) => (isGrupo(r) ? r.key : recordKeyOf(r));
    const getParentKey = (r) => (isGrupo(r) ? r.parentKey || null : recordParentOf(r));
    const getRecordGroupId = options.getRecordGroupId || (() => "");
    const isHidden = options.isRecordHidden || (() => false);
    const getRecordLabel = options.getRecordLabel || ((r) => r.nome || getRecordId(r));
    const getRecordBadgeHtml = options.getRecordBadgeHtml || (() => "");
    // Status como faixa colorida na borda da linha ({nome, cor}); o texto vai para a dica.
    const getRecordStatus = options.getRecordStatus || null;
    const getRecordTypeLabel = options.getRecordTypeLabel || (() => "");
    const selectedId = options.selectedId ?? null;
    const visibility = options.visibility;

    const byKey = new Map(records.map((r) => [getRecordKey(r), r]));
    const visibleParentKey = (r) => {
      const seen = new Set();
      let key = getParentKey(r);
      while (key && byKey.has(key) && !seen.has(key)) {
        seen.add(key);
        const parent = byKey.get(key);
        if (!isHidden(parent)) return key;
        key = getParentKey(parent);
      }
      return null;
    };
    const placed = records.filter((r) => isGrupo(r) || !isHidden(r));
    const children = new Map();
    let roots = [];
    placed.forEach((r) => {
      const pk = visibleParentKey(r);
      if (pk) {
        if (!children.has(pk)) children.set(pk, []);
        children.get(pk).push(r);
      } else {
        roots.push(r);
      }
    });
    // Nó de agrupamento sem descendentes não aparece.
    const temConteudo = (r) => !isGrupo(r) || (children.get(r.key) || []).some(temConteudo);
    children.forEach((lista, k) => children.set(k, lista.filter(temConteudo)));
    roots = roots.filter(temConteudo);
    const shown = placed.filter((r) => !isGrupo(r));

    const countEl = document.querySelector(options.countSelector || "#records-count");
    if (countEl) countEl.textContent = shown.length ? String(shown.length) : "";
    const emptyEl = options.emptySelector ? document.querySelector(options.emptySelector) : null;
    if (emptyEl) emptyEl.classList.toggle("hidden", shown.length > 0);
    if (!shown.length) {
      container.innerHTML = `<p class="layers-empty">${escapeHtml(options.emptyMessage || "Nenhuma demanda registrada.")}</p>`;
      return;
    }

    const expandState = expandStateForContainer(container);
    // Caminho até a demanda selecionada fica aberto.
    const selected = shown.find((r) => getRecordId(r) === selectedId);
    for (let k = selected && visibleParentKey(selected); k; k = visibleParentKey(byKey.get(k))) {
      expandState[`no:${k}`] = true;
    }

    const algumVisivel = (r) => (isGrupo(r)
      ? (children.get(r.key) || []).some(algumVisivel)
      : (visibility ? visibility.isRecordVisible(getRecordGroupId(r), getRecordId(r)) : true));

    const grupoHtml = (r, depth) => {
      const key = r.key;
      const kids = children.get(key) || [];
      const open = expandState[`no:${key}`] ?? depth === 0;
      const visible = algumVisivel(r);
      const vis = visibility
        ? visibilityToggleHtml("record", { "instance-id": key, "record-key": key }, visible, `Exibir ${r.label} no mapa`)
        : "";
      return `<div class="layer-group layer-group--record demandas-tree-node demandas-tree-node--grupo${open ? "" : " is-branch-collapsed"}${visible ? "" : " is-map-hidden"}"
          data-record-key="${escapeAttr(key)}" role="listitem">
        <div class="layer-group-header-row">
          <button type="button" class="demandas-tree-toggle" aria-expanded="${open}" aria-label="${open ? "Recolher" : "Expandir"} ${escapeAttr(r.label)}"><span class="layer-group-toggle" aria-hidden="true">▼</span></button>${vis}
          <button type="button" class="layer-group-header layer-group-header--record layer-group-header--grupo" aria-expanded="${open}">
            <span class="layer-group-name" title="${escapeAttr(r.label)}">${escapeHtml(r.label)}</span>
            <span class="layer-group-active-count">${kids.length}</span>
            ${r.tag ? `<span class="demandas-tree-tag">${escapeHtml(r.tag)}</span>` : ""}
          </button>
        </div>
        <div class="layer-group-body demandas-tree-children" role="list">${kids.map((c) => nodeHtml(c, depth + 1)).join("")}</div>
      </div>`;
    };

    const nodeHtml = (r, depth) => {
      if (isGrupo(r)) return grupoHtml(r, depth);
      const key = getRecordKey(r);
      const id = getRecordId(r);
      const groupId = getRecordGroupId(r);
      const kids = children.get(key) || [];
      const open = kids.length ? (expandState[`no:${key}`] ?? depth === 0) : false;
      const visible = visibility ? visibility.isRecordVisible(groupId, id) : true;
      const isSel = id === selectedId;
      const toggle = kids.length
        ? `<button type="button" class="demandas-tree-toggle" aria-expanded="${open}" aria-label="${open ? "Recolher" : "Expandir"} ${escapeAttr(getRecordLabel(r))}"><span class="layer-group-toggle" aria-hidden="true">▼</span></button>`
        : `<span class="demandas-tree-toggle demandas-tree-toggle--leaf" aria-hidden="true"></span>`;
      const vis = visibility
        ? visibilityToggleHtml("record", { "record-id": id, "group-id": groupId, "record-key": key }, visible, `Exibir ${getRecordLabel(r)} no mapa`)
        : "";
      const status = getRecordStatus ? getRecordStatus(r) : null;
      const tipo = getRecordTypeLabel(r);
      const dica = status
        ? [getRecordLabel(r), `Código: ${id}`, tipo ? `Tipo: ${tipo}` : "", `Status: ${status.nome}`,
          kids.length ? `${kids.length} ${kids.length === 1 ? "item vinculado" : "itens vinculados"}` : ""].filter(Boolean).join("\n")
        : getRecordLabel(r);
      return `<div class="layer-group layer-group--record demandas-tree-node${status ? " demandas-tree-node--faixa" : ""}${kids.length && !open ? " is-branch-collapsed" : ""}${isSel ? " is-selected" : ""}${visible ? "" : " is-map-hidden"}"
          data-record-id="${escapeAttr(id)}" data-record-key="${escapeAttr(key)}" data-group-id="${escapeAttr(groupId)}" role="listitem">
        <div class="layer-group-header-row"${status ? ` style="--status-cor: ${escapeAttr(status.cor)}"` : ""}>
          ${toggle}${vis}
          <button type="button" class="layer-group-header layer-group-header--record" title="${escapeAttr(dica)}">
            ${status ? `<span class="demandas-tree-status" style="background: ${escapeAttr(status.cor)}" aria-hidden="true"></span>` : ""}
            <span class="layer-group-name">${escapeHtml(getRecordLabel(r))}</span>
            ${status ? `<span class="sr-only">Status: ${escapeHtml(status.nome)}</span>` : ""}
            ${kids.length ? `<span class="layer-group-active-count${status ? " demandas-tree-count" : ""}" aria-label="${kids.length} vinculados">${kids.length}</span>` : ""}
            ${status ? "" : getRecordBadgeHtml(r)}
          </button>
        </div>
        ${kids.length ? `<div class="layer-group-body demandas-tree-children" role="list">${kids.map((c) => nodeHtml(c, depth + 1)).join("")}</div>` : ""}
      </div>`;
    };

    // Com labelsHost, o botão de rótulos fica no cabeçalho da seção (ao lado de "Demandas").
    const labelsHost = options.labelsHost ? document.querySelector(options.labelsHost) : null;
    const labelsBtnHtml = `<button type="button" class="demandas-tree-labels demandas-rotulos-btn${options.labelsOn ? " is-active" : ""}" aria-pressed="${!!options.labelsOn}" title="Mostrar/ocultar rótulos no mapa" aria-label="Exibir rótulos das demandas no mapa"><i class="fa-solid fa-tag" aria-hidden="true"></i></button>`;
    const labelsBtn = options.onLabelsToggle && !labelsHost
      ? `<div class="demandas-tree-toolbar"><button type="button" class="layer-group-label-toggle demandas-tree-labels${options.labelsOn ? " is-active" : ""}" aria-pressed="${!!options.labelsOn}" title="Rótulos no mapa" aria-label="Exibir rótulos das demandas no mapa"><span class="layer-group-label-toggle-icon layer-group-label-toggle-icon--plano" aria-hidden="true"></span></button><span>Rótulos no mapa</span></div>`
      : "";
    if (labelsHost && options.onLabelsToggle) labelsHost.innerHTML = labelsBtnHtml;
    container.innerHTML = labelsBtn + roots.map((r) => nodeHtml(r, 0)).join("");

    container.querySelectorAll(".demandas-tree-toggle[aria-expanded]").forEach((btn) => {
      btn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const node = btn.closest(".demandas-tree-node");
        const collapsed = node.classList.toggle("is-branch-collapsed");
        btn.setAttribute("aria-expanded", String(!collapsed));
        expandState[`no:${node.dataset.recordKey}`] = !collapsed;
      });
    });
    // Clicar no nome de um nó de agrupamento abre/fecha o nó.
    container.querySelectorAll(".layer-group-header--grupo").forEach((btn) => {
      btn.addEventListener("click", () => {
        btn.closest(".demandas-tree-node").querySelector(":scope > .layer-group-header-row > .demandas-tree-toggle")?.click();
      });
    });

    (labelsHost || container).querySelector(".demandas-tree-labels")?.addEventListener("click", (ev) => {
      const btn = ev.currentTarget;
      const next = !btn.classList.contains("is-active");
      btn.classList.toggle("is-active", next);
      btn.setAttribute("aria-pressed", String(next));
      options.onLabelsToggle(next);
    });

    const findRecord = (id) => shown.find((r) => getRecordId(r) === id);
    container.querySelectorAll(".demandas-tree-node > .layer-group-header-row > .layer-group-header--record").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = btn.closest(".demandas-tree-node").dataset.recordId;
        options.onSelect?.(id, findRecord(id), btn);
      });
    });

    // Marcar/desmarcar um nó aplica o mesmo estado a toda a sua descendência.
    if (visibility && options.onRecordVisibilityChange) {
      container.querySelectorAll(".layer-visibility-input--record").forEach((input) => {
        input.addEventListener("click", (ev) => ev.stopPropagation());
        input.addEventListener("change", (ev) => {
          ev.stopPropagation();
          const node = input.closest(".demandas-tree-node");
          [node, ...node.querySelectorAll(".demandas-tree-node")].forEach((n) => {
            const cb = n.querySelector(":scope > .layer-group-header-row .layer-visibility-input--record");
            if (cb) cb.checked = input.checked;
            n.classList.toggle("is-map-hidden", !input.checked);
            if (n.dataset.recordId) options.onRecordVisibilityChange(n.dataset.groupId, n.dataset.recordId, input.checked);
          });
        });
      });
    }
  }

  /* Destaca a demanda e abre os nós acima dela na árvore. */
  function revealTreeRecord(id) {
    document.querySelectorAll(".demandas-tree-node").forEach((el) => {
      el.classList.toggle("is-selected", el.dataset.recordId === id);
    });
    const hit = document.querySelector(`.demandas-tree-node[data-record-id="${CSS.escape(id)}"]`);
    for (let n = hit?.parentElement?.closest(".demandas-tree-node"); n; n = n.parentElement?.closest(".demandas-tree-node")) {
      n.classList.remove("is-branch-collapsed");
      n.querySelector(":scope > .layer-group-header-row > .demandas-tree-toggle")?.setAttribute("aria-expanded", "true");
    }
    hit?.querySelector(":scope > .layer-group-header-row")?.scrollIntoView({ block: "nearest" });
  }

  /* Plano «Outros planos» e programas «Outros programas» são classificação
     interna: não aparecem como nó; seus filhos sobem de nível. */
  function isSentinelaHierarquia(tipo, codigo) {
    const c = String(codigo || "");
    if (tipo === "plano") return c === "PLANO-OUTROS";
    if (tipo === "programa") return c === "PROG-OUTROS" || c.startsWith("PROG-OUTROS-");
    return false;
  }

  /* Chave do pai na árvore. kindKey(tipo, codigo) monta a chave do painel;
     programasPorUuid: Map uuid do programa -> codigo. Plano setorial fica no
     seu plano geral; projeto em programa sentinela fica direto no seu plano. */
  function hierarquiaParentKey(tipo, item, programasPorUuid, kindKey) {
    // Plano setorial fica dentro do seu plano geral.
    if (tipo === "plano") return item.plano_geral_codigo ? kindKey("plano", item.plano_geral_codigo) : null;
    if (tipo === "programa") {
      const plano = item.plano_codigo || item.plano_id;
      return plano && !isSentinelaHierarquia("plano", plano) ? kindKey("plano", plano) : null;
    }
    if (tipo === "projeto") {
      const programa = item.programa_id ? programasPorUuid.get(String(item.programa_id)) : null;
      if (programa && !isSentinelaHierarquia("programa", programa)) return kindKey("programa", programa);
      return item.plano_id && !isSentinelaHierarquia("plano", item.plano_id) ? kindKey("plano", item.plano_id) : null;
    }
    return null;
  }

  /* Etiqueta do plano setorial na árvore. */
  function planoSetorialTagHtml(item) {
    return item?.plano_abrangencia === "setorial" ? '<span class="demandas-tree-tag">Plano setorial</span>' : "";
  }

  global.SLTGroupedSidebar = {
    renderGroupedDemandasSidebar, renderTreeDemandasSidebar, revealTreeRecord, resultadosHierarquizacaoHtml,
    isSentinelaHierarquia, hierarquiaParentKey, planoSetorialTagHtml,
  };
})(window);
