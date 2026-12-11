(function () {
  const SIDEBAR_GRUPOS = [
    { id: "plano", label: "Plano", tipo: "plano" },
    { id: "programa", label: "Programa", tipo: "programa" },
    { id: "projeto", label: "Projetos", tipo: "projeto" },
  ];

  let map;
  let mapLayerGroup;
  let items = [];
  let layersByKey = new Map();
  let layerVisibility = SLTPainelMapControls.createLayerVisibility(["plano", "programa", "projeto"]);
  let recordOrder = {};
  let layerFilterApi = null;
  let groupLabelsOn = { plano: false, programa: false, projeto: false };
  let selectedKey = null;
  let popoverEl = null;
  let anchorMode = null;
  let anchorRef = null;
  let mapAnchorLatLng = null;
  let openItem = null;

  function createPinIcon(status) {
    return SLTStatusColors.leafletPinIcon(status, "demanda", L);
  }

  function $(id) {
    return document.getElementById(id);
  }

  function escapeHtml(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function itemKey(tipo, id) {
    return `${tipo}:${id}`;
  }

  function statusStyle(codigo) {
    return SLTStatusColors.getStatusDemanda(codigo);
  }

  function coordsItem(d) {
    if (d.lat != null && d.lng != null) return { lat: d.lat, lng: d.lng };
    if (d.geometria?.tipo === "Point" && d.geometria.coordinates) {
      const [lng, lat] = d.geometria.coordinates;
      return { lat, lng };
    }
    return null;
  }

  function geomStyle(status, tipo) {
    return SLTStatusColors.leafletPathStyle(status, "demanda", tipo);
  }

  function tipoLabel(tipo) {
    if (tipo === "plano") return "Plano";
    if (tipo === "programa") return "Programa";
    return "Projeto";
  }

  function abrangenciaText(d) {
    if (d.abrangencia?.length) return d.abrangencia.join(", ");
    return "—";
  }

  function detailBodyHtml(d) {
    if (d.tipo === "plano") {
      return `
      <dl>
        <dt>Tipo</dt><dd>${escapeHtml(tipoLabel(d.tipo))}</dd>
        <dt>Plano</dt><dd>${escapeHtml(d.nome)}</dd>
        <dt>Descrição</dt><dd class="painel-detail-desc">${escapeHtml(d.descricao || "—")}</dd>
        <dt>Abrangência</dt><dd>${escapeHtml(abrangenciaText(d))}</dd>
      </dl>`;
    }
    if (d.tipo === "programa") {
      return `
      <dl>
        <dt>Tipo</dt><dd>${escapeHtml(tipoLabel(d.tipo))}</dd>
        <dt>Programa</dt><dd>${escapeHtml(d.nome)}</dd>
        <dt>Plano</dt><dd>${escapeHtml(d.plano_nome || d.plano_codigo || "—")}</dd>
        <dt>Descrição</dt><dd class="painel-detail-desc">${escapeHtml(d.descricao || "—")}</dd>
        <dt>Abrangência</dt><dd>${escapeHtml(abrangenciaText(d))}</dd>
      </dl>`;
    }
    const entLabel = d.instituicao_label || d.instituicao_id || "—";
    return `
      <dl>
        <dt>Instituição</dt><dd>${escapeHtml(entLabel)}</dd>
        <dt>CNPJ</dt><dd>${escapeHtml(d.instituicao_cnpj || "—")}</dd>
        <dt>Projeto</dt><dd>${escapeHtml(d.nome)}</dd>
        <dt>Descrição</dt><dd class="painel-detail-desc">${escapeHtml(d.descricao || "—")}</dd>
      </dl>`;
  }

  function findItem(tipo, id) {
    return items.find((x) => x.tipo === tipo && x.id === id);
  }

  function ensurePopover() {
    if (popoverEl) return popoverEl;

    popoverEl = document.createElement("div");
    popoverEl.id = "painel-detail-popover";
    popoverEl.className = "painel-detail-popover hidden";
    popoverEl.setAttribute("role", "dialog");
    popoverEl.setAttribute("aria-modal", "false");
    popoverEl.setAttribute("aria-labelledby", "painel-detail-title");
    popoverEl.innerHTML = `
      <div class="painel-detail-header">
        <div class="painel-detail-header-text">
          <p class="painel-detail-kicker"></p>
          <h3 id="painel-detail-title" class="painel-detail-title"></h3>
        </div>
        <button type="button" class="painel-detail-close" aria-label="Fechar">×</button>
      </div>
      <div class="painel-detail-body"></div>
      <div class="painel-detail-arrow" aria-hidden="true"></div>`;

    document.body.appendChild(popoverEl);
    popoverEl.querySelector(".painel-detail-close").addEventListener("click", closePopover);

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closePopover();
    });

    return popoverEl;
  }

  function anchorRect() {
    if (anchorMode === "element" && anchorRef?.getBoundingClientRect) {
      return anchorRef.getBoundingClientRect();
    }
    if (anchorMode === "map" && anchorRef && map) {
      const mapRect = $("map-painel").getBoundingClientRect();
      const pt = map.latLngToContainerPoint(anchorRef);
      return {
        top: mapRect.top + pt.y - 21,
        left: mapRect.left + pt.x - 17,
        right: mapRect.left + pt.x + 17,
        bottom: mapRect.top + pt.y,
        width: 34,
        height: 21,
      };
    }
    return null;
  }

  function repositionPopover() {
    if (!popoverEl || popoverEl.classList.contains("hidden")) return;

    const rect = anchorRect();
    if (!rect) return;

    const pad = 8;
    const gap = 10;
    const popW = popoverEl.offsetWidth;
    const popH = popoverEl.offsetHeight;

    let left = rect.right + gap;
    let top = rect.top + rect.height / 2 - popH / 2;
    let arrow = "left";

    if (left + popW > window.innerWidth - pad) {
      left = rect.left - popW - gap;
      arrow = "right";
    }
    if (left < pad) {
      left = Math.min(rect.right + gap, window.innerWidth - popW - pad);
      left = Math.max(pad, left);
      arrow = "left";
    }

    top = Math.max(pad, Math.min(top, window.innerHeight - popH - pad));

    popoverEl.style.left = `${Math.round(left)}px`;
    popoverEl.style.top = `${Math.round(top)}px`;
    popoverEl.dataset.arrow = arrow;
  }

  function showPopover(d) {
    const st = statusStyle(d.status);
    const pop = ensurePopover();
    const header = pop.querySelector(".painel-detail-header");

    header.style.setProperty("--status-bg", st.bg);
    header.style.setProperty("--status-text", st.text);
    header.style.background = st.bg;
    header.style.color = st.text;

    pop.querySelector(".painel-detail-kicker").textContent = `${tipoLabel(d.tipo)} · ${st.nome}`;
    pop.querySelector(".painel-detail-title").textContent = d.nome;
    pop.querySelector(".painel-detail-body").innerHTML = detailBodyHtml(d)
      + SLTGroupedSidebar.resultadosHierarquizacaoHtml(d.hierarquizacoes);

    pop.classList.remove("hidden");
    openItem = d;
    requestAnimationFrame(repositionPopover);
  }

  function closePopover() {
    popoverEl?.classList.add("hidden");
    openItem = null;
    anchorMode = null;
    anchorRef = null;
    mapAnchorLatLng = null;
  }

  function selectedIdFromKey() {
    return selectedKey ? selectedKey.split(":")[1] : null;
  }

  function recordKey(tipo, id) {
    return itemKey(tipo, id);
  }

  function initRecordOrder() {
    recordOrder = SLTPainelMapControls.createRecordOrderState(
      SIDEBAR_GRUPOS,
      (g) => items.filter((d) => d.tipo === g.tipo),
      (d) => recordKey(d.tipo, d.id)
    );
  }

  function applyMapLayerZOrder() {
    SLTPainelMapControls.applyStackZOrder(
      mapLayerGroup,
      layersByKey,
      SLTPainelMapControls.buildStackKeys([...SIDEBAR_GRUPOS].reverse(), recordOrder)
    );
  }

  function onRecordReorder(groupId, recordKeys) {
    SLTPainelMapControls.syncRecordOrderState(recordOrder, groupId, recordKeys);
    applyMapLayerZOrder();
  }

  function matchesLayerFilter(item) {
    const filter = layerFilterApi?.getFilter?.();
    return SLTPainelLayerFilter.matches(item, filter);
  }

  function filteredItems() {
    return items.filter(matchesLayerFilter);
  }

  function isRecordMapVisible(tipo, id) {
    const groupId = SLTPainelMapControls.groupIdFromKind(tipo);
    const item = findItem(tipo, id);
    if (item && !matchesLayerFilter(item)) return false;
    return layerVisibility.isRecordVisible(groupId, recordVisibilityKey(tipo, id));
  }

  function syncAllMapVisibility() {
    items.forEach((d) => syncEntryVisibility(d.tipo, d.id));
    applyMapLayerZOrder();
    SIDEBAR_GRUPOS.forEach((g) => {
      if (groupLabelsOn[g.id]) refreshGroupLabels(g.id);
    });
    resolveAllLabelCollisions();
  }

  function resolveAllLabelCollisions() {
    SLTPainelLayerLabels.scheduleResolveCollisions(map, mapLayerGroup, layersByKey);
  }

  function refreshGroupLabels(groupId) {
    if (!mapLayerGroup) return;
    filteredItems()
      .filter((d) => d.tipo === groupId)
      .forEach((d) => {
        const entry = layersByKey.get(itemKey(d.tipo, d.id));
        if (!entry?.labelLayers?.length) return;
        const show =
          groupLabelsOn[groupId] &&
          isRecordMapVisible(d.tipo, d.id);
        entry.labelLayers.forEach((layer) => {
          if (show) {
            if (!mapLayerGroup.hasLayer(layer)) mapLayerGroup.addLayer(layer);
          } else if (mapLayerGroup.hasLayer(layer)) {
            mapLayerGroup.removeLayer(layer);
          }
        });
      });
    resolveAllLabelCollisions();
  }

  function onGroupLabelToggle(groupId, active) {
    groupLabelsOn[groupId] = active;
    refreshGroupLabels(groupId);
  }

  function recordVisibilityKey(tipo, id) {
    return itemKey(tipo, id);
  }

  function initLayerFilter() {
    layerFilterApi = SLTPainelLayerFilter.init({
      container: "#painel-layer-filter",
      getAllItems: () => items,
      statusLabel: (code) => SLTStatusColors.getStatusDemanda(code).nome,
      onFilterChange: () => {
        renderSidebar();
        syncAllMapVisibility();
      },
    });
  }

  function visibilityApi() {
    return {
      isGroupVisible(groupId) {
        return layerVisibility.isGroupVisible(groupId);
      },
      isRecordVisible(groupId, recordId) {
        return layerVisibility.isRecordVisible(groupId, recordVisibilityKey(groupId, recordId));
      },
    };
  }

  function syncEntryVisibility(tipo, id) {
    const groupId = SLTPainelMapControls.groupIdFromKind(tipo);
    const entry = layersByKey.get(itemKey(tipo, id));
    const visible = isRecordMapVisible(tipo, id);
    SLTPainelMapControls.applyEntryVisibility(entry, mapLayerGroup, visible);
    if (entry?.labelLayers?.length) {
      const showLabels = groupLabelsOn[groupId] && visible;
      entry.labelLayers.forEach((layer) => {
        if (showLabels) {
          if (!mapLayerGroup.hasLayer(layer)) mapLayerGroup.addLayer(layer);
        } else if (mapLayerGroup.hasLayer(layer)) {
          mapLayerGroup.removeLayer(layer);
        }
      });
    }
  }

  /* O grupo não bloqueia as demandas: marcar ou desmarcar o grupo aplica o
     estado a cada demanda dele, e a caixa do grupo fica parcial quando só
     algumas estão marcadas (ver SLTGroupedSidebar). */
  function onGroupVisibilityChange(groupId, visible) {
    layerVisibility.setGroupVisible(groupId, true);
    items
      .filter((d) => SLTPainelMapControls.groupIdFromKind(d.tipo) === groupId)
      .forEach((d) => {
        layerVisibility.setRecordVisible(recordVisibilityKey(d.tipo, d.id), visible);
        syncEntryVisibility(d.tipo, d.id);
      });
    applyMapLayerZOrder();
    renderSidebar();
  }

  function onRecordVisibilityChange(groupId, recordId, visible) {
    layerVisibility.setRecordVisible(recordVisibilityKey(groupId, recordId), visible);
    syncEntryVisibility(groupId, recordId);
    applyMapLayerZOrder();
    const row = document.querySelector(
      `.layer-group--record[data-record-id="${CSS.escape(recordId)}"][data-group-id="${CSS.escape(groupId)}"]`
    );
    row?.classList.toggle("is-map-hidden", !visible || !layerVisibility.isGroupVisible(groupId));
  }

  /* Árvore única: cada projeto dentro do seu programa (ou do plano, quando
     não tem programa), cada programa dentro do seu plano e cada plano
     setorial dentro do seu plano geral. */
  function renderSidebar() {
    const G = SLTGroupedSidebar;
    const ordem = { plano: 0, programa: 1, projeto: 2 };
    const records = filteredItems().sort((a, b) =>
      ordem[a.tipo] - ordem[b.tipo] || String(a.nome || "").localeCompare(String(b.nome || ""), "pt-BR"));
    const programasPorUuid = new Map(
      items.filter((d) => d.tipo === "programa" && d.programa_id).map((d) => [String(d.programa_id), d.id])
    );
    G.renderTreeDemandasSidebar({
      containerSelector: "#layers-container",
      countSelector: "#demandas-count",
      emptySelector: "#lista-vazia",
      records,
      selectedId: selectedIdFromKey(),
      getRecordId: (r) => r.id,
      getRecordKey: (r) => recordKey(r.tipo, r.id),
      getRecordGroupId: (r) => r.tipo,
      getRecordParentKey: (r) => G.hierarquiaParentKey(r.tipo, r, programasPorUuid, recordKey),
      isRecordHidden: (r) => G.isSentinelaHierarquia(r.tipo, r.id),
      getRecordLabel: (r) => r.nome,
      getRecordStatus: (r) => {
        const st = statusStyle(r.status);
        return { nome: st.nome, cor: `color-mix(in srgb, ${st.text} 42%, ${st.row})` };
      },
      getRecordTypeLabel: (r) => ({ plano: r.plano_abrangencia === "setorial" ? "Plano setorial" : r.plano_abrangencia === "multisetorial" ? "Plano geral" : "Plano", programa: "Programa", projeto: "Projeto" })[r.tipo] || "",
      labelsHost: "#demandas-rotulos",
      emptyMessage: "Nenhuma demanda registrada.",
      visibility: visibilityApi(),
      labelsOn: SIDEBAR_GRUPOS.some((g) => groupLabelsOn[g.id]),
      onLabelsToggle: (on) => SIDEBAR_GRUPOS.forEach((g) => onGroupLabelToggle(g.id, on)),
      onRecordVisibilityChange,
      onSelect: (id, record, anchorEl) => {
        if (!record) return;
        openDetail(record.tipo, id, { anchorEl });
      },
    });
  }

  function highlightSidebar(tipo, id) {
    selectedKey = itemKey(tipo, id);
    SLTGroupedSidebar.revealTreeRecord(id);
  }


  function initLayersSectionCollapse() {
    const root = $("painel-layers-root");
    const btn = $("toggle-demandas-section");
    btn.addEventListener("click", () => {
      const collapsed = root.classList.toggle("collapsed");
      const open = !collapsed;
      btn.setAttribute("aria-expanded", String(open));
    });
  }

  function addItemLayers(group, d) {
    const style = geomStyle(d.status, d.tipo);
    const key = itemKey(d.tipo, d.id);
    const entry = { layers: [], bounds: null, latlng: null };

    const onMapClick = (e) => {
      L.DomEvent.stopPropagation(e);
      openDetail(d.tipo, d.id, { mapEvent: e });
    };

    if (d.geometria) {
      const gj = L.geoJSON(
        { type: d.geometria.tipo, coordinates: d.geometria.coordinates },
        { style: () => style }
      );
      gj.eachLayer((layer) => {
        layer.on("click", onMapClick);
        SLTStatusColors.decorateLeafletLayer(layer, d.status);
        entry.layers.push(layer);
        group.addLayer(layer);
      });
      if (gj.getLayers().length) entry.bounds = gj.getBounds();
    }

    const ref = coordsItem(d);
    if (ref && d.tipo === "projeto") {
      const marker = L.marker([ref.lat, ref.lng], { icon: createPinIcon(d.status) });
      marker.on("click", onMapClick);
      entry.layers.push(marker);
      entry.latlng = L.latLng(ref.lat, ref.lng);
      group.addLayer(marker);
      if (!entry.bounds) entry.bounds = L.latLngBounds([ref, ref]);
    }

    if (entry.layers.length) {
      const style = geomStyle(d.status, d.tipo);
      entry.labelLayers = SLTPainelLayerLabels.buildEntryLabels(entry, d, d.tipo, style.color, L);
      entry.rankingLabelLayers = SLTPainelLayerLabels.buildRankingLabels(entry, d, L);
      entry.rankingLabelLayers.forEach(layer => { entry.layers.push(layer); group.addLayer(layer); });
      layersByKey.set(key, entry);
    }
  }

  function mapFocusBounds() {
    return (
      SLTPainelMapControls.largestVisibleLayerBounds(layersByKey, (key) => {
        const sep = key.indexOf(":");
        if (sep === -1) return false;
        const tipo = key.slice(0, sep);
        const id = key.slice(sep + 1);
        return isRecordMapVisible(tipo, id);
      }) || mapLayerGroup?.getBounds?.()
    );
  }

  function buildMapLayers() {
    layersByKey.clear();
    if (mapLayerGroup) map.removeLayer(mapLayerGroup);
    mapLayerGroup = L.featureGroup();
    const sorted = SLTPainelMapControls.sortByLayerOrder(items, (d) => d.tipo);
    sorted.forEach((d) => addItemLayers(mapLayerGroup, d));
    mapLayerGroup.addTo(map);
    sorted.forEach((d) => syncEntryVisibility(d.tipo, d.id));
    applyMapLayerZOrder();
    if (mapLayerGroup.getLayers().length) {
      const bounds = mapFocusBounds();
      setTimeout(() => {
        SLTPainelMapControls.establishInitialPainelMapView(map, bounds);
      }, 0);
    } else {
      SLTPainelMapControls.markInitialMapViewReady(map);
    }
  }

  function selectItem(tipo, id, scrollSidebar) {
    highlightSidebar(tipo, id);
    if (scrollSidebar) {
      document
        .querySelector(`.layer-group--record[data-record-id="${CSS.escape(id)}"]`)
        ?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  }

  function focusMapOnItem(tipo, id) {
    const entry = layersByKey.get(itemKey(tipo, id));
    if (entry?.bounds?.isValid()) {
      SLTPainelMapControls.focusMapOnBounds(map, entry.bounds);
      return;
    }
    const d = findItem(tipo, id);
    const ref = d ? coordsItem(d) : null;
    if (ref) map.setView([ref.lat, ref.lng], 14, { animate: true });
  }

  function openDetail(tipo, id, opts) {
    const d = findItem(tipo, id);
    if (!d) return;

    selectItem(tipo, id, !!opts?.anchorEl);

    if (opts?.anchorEl) {
      anchorMode = "element";
      anchorRef = opts.anchorEl;
      mapAnchorLatLng = null;
    } else if (opts?.mapEvent) {
      anchorMode = "map";
      const entry = layersByKey.get(itemKey(tipo, id));
      mapAnchorLatLng = opts.mapEvent.latlng || entry?.latlng || entry?.bounds?.getCenter() || null;
      anchorRef = mapAnchorLatLng;
    } else {
      anchorMode = null;
      anchorRef = null;
      mapAnchorLatLng = null;
    }

    if (opts?.anchorEl) {
      focusMapOnItem(tipo, id);
    }
    showPopover(d);

    if (anchorMode === "map") {
      map.once("moveend", repositionPopover);
    }
  }

  function initMap() {
    map = SLTPainelMapControls.initPainelMap("map-painel");
    map._sltInitialViewReady = false;
    requestAnimationFrame(() => {
      document.querySelector("#map-painel .painel-map-loading")?.remove();
    });

    map.on("move zoom", () => {
      if (openItem && anchorMode === "map" && mapAnchorLatLng) {
        anchorRef = mapAnchorLatLng;
        repositionPopover();
      }
    });
    map.on("zoomend moveend", () => {
      resolveAllLabelCollisions();
    });

    setTimeout(() => map.invalidateSize(), 0);
    window.addEventListener("resize", () => {
      map.invalidateSize();
      repositionPopover();
    });
  }

  function getMapFocusLatLng() {
    return SLTPainelMapControls.largestVisibleFocusLatLng(layersByKey, (key) => {
      const sep = key.indexOf(":");
      if (sep === -1) return false;
      const tipo = key.slice(0, sep);
      const id = key.slice(sep + 1);
      return isRecordMapVisible(tipo, id);
    });
  }

  function bindLegendLayoutRefresh() {
    $("status-legend")?.addEventListener("slt-legend-layout", () => {
      if (!map || map._sltInitialViewReady !== true) return;
      SLTPainelMapControls.adjustMapForLegendLayout(map, { getFocusLatLng: getMapFocusLatLng });
    });
  }

  async function init() {
    // Estrutura visual primeiro: mapa, legenda e filtros não dependem da API.
    initLayerFilter();
    initLayersSectionCollapse();
    initMap();
    SLTStatusColors.renderLegend("#status-legend", {
      layout: "painel",
      labelFn: (codigo) => SLTStatusColors.getStatusDemanda(codigo).nome,
    });
    bindLegendLayoutRefresh();

    const geometriasPromise = SLTDemandasApi.listPainelGeometrias().then(data => ({data}), error => ({error}));
    try {
      items = await SLTDemandasApi.listPainelDemandas({incluirGeometria: false});
      if (!Array.isArray(items)) throw new Error("Resposta inválida do painel.");
    } catch (err) {
      console.error(err);
      items = [];
      $("layers-container").replaceChildren();
      $("layers-container").setAttribute("aria-busy", "false");
      $("painel-load-status").textContent = "Não foi possível carregar as demandas do servidor. Atualize a página para tentar novamente.";
      document.querySelector("#map-painel .painel-map-loading")?.remove();
      return;
    }

    initRecordOrder();
    renderSidebar();
    $("layers-container").setAttribute("aria-busy", "false");
    $("painel-load-status").textContent = items.length
      ? ""
      : "Consulta concluída: nenhum registro retornado pelo servidor.";
    $("painel-load-status").hidden = items.length > 0;
    const geometries = await geometriasPromise;
    if (geometries.error) {
      $("painel-load-status").hidden = false;
      $("painel-load-status").textContent = "As demandas foram carregadas, mas as geometrias falharam. Atualize a página para tentar novamente.";
      return;
    }
    for (const item of items) {
      const geo = geometries.data[item.id];
      item.geometria = geo ? {tipo: geo.type, coordinates: geo.coordinates} : null;
    }
    buildMapLayers();
    document.querySelector("#map-painel .painel-map-loading")?.remove();
  }

  /* A tabela de demandas avisa quando o Gestor reorganiza a hierarquia:
     relê só os vínculos e remonta a árvore, sem recarregar o mapa. */
  const CAMPOS_HIERARQUIA = ["plano_id", "plano_codigo", "plano_nome", "programa_id", "programa_nome", "plano_abrangencia", "plano_geral_codigo"];
  async function recarregarHierarquia() {
    const novos = await SLTDemandasApi.listPainelDemandas({ incluirGeometria: false });
    const porCodigo = new Map(novos.map((d) => [d.id, d]));
    items.forEach((d) => {
      const fonte = porCodigo.get(d.id);
      if (fonte) CAMPOS_HIERARQUIA.forEach((c) => { d[c] = fonte[c]; });
    });
    renderSidebar();
  }
  window.addEventListener("storage", (ev) => {
    if (ev.key === "sicard:hierarquia-alterada") recarregarHierarquia().catch(console.error);
  });

  init().catch(console.error);
})();
