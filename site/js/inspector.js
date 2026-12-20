window.REUSS_INSPECTOR = (() => {
  const I = window.REUSS_I18N;
  const S = window.REUSS_SYMBOLOGY;

  let bundle = null;
  let dossiers = null;
  let placeEntitiesReverse = new Map();
  let onNavigateEntity = null;
  let onActivateSpotlight = null;
  let currentSelection = null;
  let clickStack = [];
  let activeStackIndex = 0;
  let activeTab = "all";
  let quotesExpanded = false;
  let activeSpotlight = null;
  let legendWasExpanded = false;

  const DEFAULT_QUOTES_SHOWN = 6;

  function buildReverseEntityIndex() {
    placeEntitiesReverse.clear();
    const idx = bundle && Array.isArray(bundle.entity_index) ? bundle.entity_index : [];
    for (const ent of idx) {
      if (!ent || !ent.id) continue;
      const dom = String(ent.domain || "nature").toLowerCase();
      const normDom = /land|agri|forst|teich/.test(dom) ? "landuse"
        : /econ|min|ind|berg|gew/.test(dom) ? "economy"
        : /soc|cult|dial|kirch/.test(dom) ? "society"
        : /hist|event|burg/.test(dom) ? "history"
        : "nature";
      for (const pid of (ent.place_ids || [])) {
        const k = String(pid);
        if (!placeEntitiesReverse.has(k)) {
          placeEntitiesReverse.set(k, { nature: [], landuse: [], economy: [], society: [], history: [] });
        }
        placeEntitiesReverse.get(k)[normDom].push({
          id: ent.id,
          label: ent.label,
          kind: ent.kind,
          count: Array.isArray(ent.place_ids) ? ent.place_ids.length : ent.count
        });
      }
    }
  }

  function init(atlasBundle, handlers) {
    bundle = atlasBundle;
    dossiers = handlers.dossiers || window.REUSS_DOSSIERS_V4 || {};
    onNavigateEntity = handlers.onNavigateEntity;
    onActivateSpotlight = handlers.onActivateSpotlight;
    buildReverseEntityIndex();
  }

  function setDossiers(d) {
    dossiers = d || {};
  }

  function setSpotlight(entityRec) {
    activeSpotlight = entityRec || null;
    if (currentSelection) render();
  }

  function editionUrl(page) {
    const base = (bundle && bundle.meta && bundle.meta.edition_base_url) || "https://maelkolb.github.io/Thuringia-digital-edition";
    const num = String(page || "").replace(/[^\d]/g, "");
    return num ? `${base}/seite/${num}.html` : base;
  }

  function open(selection, stack = null) {
    currentSelection = selection;
    clickStack = Array.isArray(stack) && stack.length > 1 ? stack : [];
    activeStackIndex = 0;
    if (clickStack.length) {
      const idx = clickStack.findIndex((s) => s.type === selection.type && String(s.id) === String(selection.id));
      activeStackIndex = idx >= 0 ? idx : 0;
    }
    activeTab = selection.focusTab || "all";
    quotesExpanded = false;
    render();

    const el = document.getElementById("inspector");
    const wasHidden = el ? el.hidden : true;
    if (el) el.hidden = false;
    const stage = document.getElementById("atlas-stage");
    if (stage) stage.classList.add("is-inspector-open");
    if (window.REUSS_LAYERS && window.REUSS_LAYERS.updateGraticule) window.REUSS_LAYERS.updateGraticule();

    if (wasHidden && window.innerWidth > 960) {
      const leg = document.getElementById("legend-plate");
      const legBtn = document.getElementById("btn-legend-toggle");
      if (leg && !leg.classList.contains("is-collapsed")) {
        legendWasExpanded = true;
        leg.classList.add("is-collapsed");
        if (legBtn) legBtn.setAttribute("aria-expanded", "false");
      } else {
        legendWasExpanded = false;
      }
    }
  }

  function close() {
    currentSelection = null;
    clickStack = [];
    quotesExpanded = false;
    if (window.REUSS_LAYERS) {
      window.REUSS_LAYERS.clearParishHighlight();
      if (window.REUSS_LAYERS.clearCorridorHighlight) window.REUSS_LAYERS.clearCorridorHighlight();
    }
    const el = document.getElementById("inspector");
    if (el) el.hidden = true;
    const stage = document.getElementById("atlas-stage");
    if (stage) stage.classList.remove("is-inspector-open");
    if (window.REUSS_LAYERS && window.REUSS_LAYERS.updateGraticule) window.REUSS_LAYERS.updateGraticule();
    if (legendWasExpanded && window.innerWidth > 960) {
      const leg = document.getElementById("legend-plate");
      const legBtn = document.getElementById("btn-legend-toggle");
      if (leg) leg.classList.remove("is-collapsed");
      if (legBtn) legBtn.setAttribute("aria-expanded", "true");
      legendWasExpanded = false;
    }
  }

  function rerender() {
    if (currentSelection) render();
  }

  function lookupDossier(bucket, id, altName) {
    const src = (dossiers && dossiers[bucket]) || {};
    if (id != null && src[String(id)]) return src[String(id)];
    const needle = String(id || "").toLowerCase().trim();
    const altNeedle = String(altName || "").toLowerCase().trim();
    for (const [k, val] of Object.entries(src)) {
      const kl = k.toLowerCase();
      if (kl === needle || (altNeedle && kl === altNeedle)) return val;
      if (val && typeof val === "object") {
        const vn = String(val.name || val.name_de || val.id || "").toLowerCase().trim();
        if ((needle && vn === needle) || (altNeedle && vn === altNeedle)) return val;
      }
    }
    return null;
  }

  function lookupPolygonDossier(type, id, name) {
    const polyMap = (dossiers && dossiers.polygons) || {};
    const groupKeys = {
      territory: ["territories", "territory", "territories_1870"],
      justizamt: ["justizaemter", "justizamt", "justizaemter_1870"],
      parochie: ["parochien", "parochie", "parochien_1870"],
      geology: ["geology", "geology_1870"],
      forest: ["forests", "forest", "forests_1870", "forests_organic_1870"],
      dialect: ["dialects", "dialect", "dialect_zones_1870"]
    }[type] || [type];
    const needle = String(id || "").toLowerCase().trim();
    const altNeedle = String(name || "").toLowerCase().trim();
    for (const gk of groupKeys) {
      const sub = polyMap[gk];
      if (!sub || typeof sub !== "object") continue;
      if (sub[String(id)]) return sub[String(id)];
      if (name && sub[String(name)]) return sub[String(name)];
      for (const [k, v] of Object.entries(sub)) {
        const kl = k.toLowerCase().trim();
        if (kl === needle || (altNeedle && kl === altNeedle)) return v;
        if (v && (String(v.name || v.name_de || "").toLowerCase().trim() === altNeedle)) return v;
      }
    }
    return null;
  }

  function getPlacePop1867(m) {
    if (!m) return null;
    const direct = (m.pop_series && m.pop_series["1867"]) ?? m.pop_1867 ?? m.inhabitants_1867;
    if (direct != null && direct !== "") return direct;
    const dos = m.id ? lookupDossier("places", m.id, m.name) : null;
    if (dos) return (dos.pop_series && dos.pop_series["1867"]) ?? dos.pop_1867 ?? dos.inhabitants_1867 ?? null;
    return null;
  }

  function getPlaceRecord(pid) {
    const sum = (bundle && bundle.places && bundle.places[pid]) || {};
    const dos = lookupDossier("places", pid, sum.name) || {};
    const mergedEbd = { nature: [], landuse: [], economy: [], society: [], history: [] };
    const dosEbd = dos.entities_by_domain || {};
    const revEbd = placeEntitiesReverse.get(String(pid)) || {};
    for (const k of Object.keys(mergedEbd)) {
      if (Array.isArray(dosEbd[k]) && dosEbd[k].length) mergedEbd[k] = dosEbd[k];
      else if (Array.isArray(revEbd[k]) && revEbd[k].length) mergedEbd[k] = revEbd[k];
    }
    return {
      ...sum,
      ...dos,
      entities_by_domain: mergedEbd,
      quotes: Array.isArray(dos.quotes) && dos.quotes.length ? dos.quotes : (sum.quotes || [])
    };
  }

  function renderClickStack() {
    const stackEl = document.getElementById("click-stack");
    if (!stackEl) return;
    if (!clickStack.length || clickStack.length < 2) {
      stackEl.hidden = true;
      stackEl.innerHTML = "";
      return;
    }
    stackEl.hidden = false;
    stackEl.innerHTML = `<span class="click-stack-label">${esc(I.t("at_click_label"))}</span>` +
      clickStack.map((item, idx) => {
        const isWater = item.type === "river" || item.type === "pond" || item.type === "watershed";
        const cls = `stack-chip${idx === activeStackIndex ? " is-active" : ""}${isWater ? " is-water" : ""}`;
        const tag = shortTypeLabel(item.type);
        const rawLbl = String(item.label || "").trim();
        const lbl = (!rawLbl || rawLbl.toLowerCase() === tag.toLowerCase()) ? tag : `${tag}: ${truncate(rawLbl, 22)}`;
        return `<button type="button" class="${cls}" data-stack-idx="${idx}">${esc(lbl)}</button>`;
      }).join("");

    stackEl.querySelectorAll("[data-stack-idx]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = Number(btn.dataset.stackIdx);
        if (!clickStack[idx]) return;
        activeStackIndex = idx;
        currentSelection = clickStack[idx];
        activeTab = "all";
        quotesExpanded = false;
        const t = currentSelection.type;
        if (["river", "pond", "watershed", "transport", "isogloss"].includes(t)) {
          window.REUSS_POLYGONS.clearHighlight();
          if (window.REUSS_LAYERS.highlightCorridor && currentSelection.feature) {
            window.REUSS_LAYERS.highlightCorridor(currentSelection.feature, t);
          }
        } else if (currentSelection.feature) {
          if (window.REUSS_LAYERS.clearCorridorHighlight) window.REUSS_LAYERS.clearCorridorHighlight();
          window.REUSS_POLYGONS.highlightFeature(currentSelection.feature, false);
        } else if (t === "place") {
          if (window.REUSS_LAYERS.clearCorridorHighlight) window.REUSS_LAYERS.clearCorridorHighlight();
          window.REUSS_POLYGONS.highlightPlace(currentSelection.id, false);
        }
        render();
      });
    });
  }

  function shortTypeLabel(type) {
    const de = I.getLang() === "de";
    const map = {
      place: "Flur",
      territory: de ? "Land" : "Territory",
      justizamt: de ? "Amt" : "District",
      parochie: de ? "Parochie" : "Parish",
      geology: de ? "Geognosie" : "Geology",
      forest: de ? "Forst" : "Forest",
      dialect: de ? "Mundart" : "Dialect",
      river: de ? "Gewässer" : "River",
      pond: de ? "Teich" : "Pond",
      watershed: de ? "Scheide" : "Divide",
      transport: de ? "Weg 1870" : "Road",
      isogloss: de ? "Isoglosse" : "Isogloss",
      point: de ? "Beleg" : "Record"
    };
    return map[type] || type;
  }

  function render() {
    if (!currentSelection || !bundle) return;
    renderClickStack();

    const bcEl = document.getElementById("inspector-breadcrumb");
    const titleEl = document.getElementById("inspector-title");
    const subEl = document.getElementById("inspector-subtitle");
    const tabsEl = document.getElementById("inspector-tabs");
    const bodyEl = document.getElementById("inspector-body");

    const t = currentSelection.type;
    if (tabsEl && t !== "place") {
      tabsEl.hidden = true;
      tabsEl.innerHTML = "";
    }
    if (t === "parochie") {
      const feat = currentSelection.feature || window.REUSS_POLYGONS.findPolygonFeature("parochie", currentSelection.id);
      const pName = (feat && feat.properties && (feat.properties.parochie_1870 || feat.properties.name_de || feat.properties.name)) || currentSelection.id;
      window.REUSS_LAYERS.highlightParishNetwork(pName);
    } else {
      window.REUSS_LAYERS.clearParishHighlight();
    }

    if (t === "place") renderPlace(bcEl, titleEl, subEl, bodyEl);
    else if (t === "river") renderRiver(bcEl, titleEl, subEl, bodyEl);
    else if (t === "pond") renderPond(bcEl, titleEl, subEl, bodyEl);
    else if (t === "watershed") renderWatershed(bcEl, titleEl, subEl, bodyEl);
    else if (["territory", "justizamt", "parochie"].includes(t)) renderAdminUnit(bcEl, titleEl, subEl, bodyEl);
    else if (["geology", "forest", "dialect"].includes(t)) renderThematicPolygon(bcEl, titleEl, subEl, bodyEl);
    else if (["transport", "isogloss"].includes(t)) renderCorridor(bcEl, titleEl, subEl, bodyEl);
    else if (t === "open_terrain") renderOpenTerrain(bcEl, titleEl, subEl, bodyEl);
    else renderPointGroup(bcEl, titleEl, subEl, bodyEl);
  }

  function domainOfQuote(q) {
    const d = String((q && (q.domain || q.category || q.topic)) || "").toLowerCase();
    if (/natur|geolog|hydro|wasser|klima|flora|fauna|relief|tier|pflanz|fisch/.test(d)) return "nature";
    if (/land|agri|crop|livestock|flur|acker|vieh|forst|wald|teich|obst|wiese|feld/.test(d)) return "landuse";
    if (/econ|min|berg|ind|gewerb|mill|mühl|trade|handel|trans|hammer|schiefer|web|fabrik/.test(d)) return "economy";
    if (/soc|demo|dial|mundart|cult|church|kirch|school|schul|wuest|sagen|brauch|gesund|seuch|haus/.test(d)) return "society";
    if (/hist|event|burg|castle|war|krieg|brand|monument|kloster|territor|herrschaft/.test(d)) return "history";
    return "other";
  }

  function normEntityKey(s) {
    return String(s || "").replace(/\(.*?\)/g, "").replace(/ß/g, "ss").toLowerCase().trim();
  }

  function normalizeEntitiesList(raw) {
    if (!raw) return [];
    const list = Array.isArray(raw) ? raw : [];
    const indexById = new Map();
    const indexByLabel = new Map();
    const indexByNorm = new Map();
    if (Array.isArray(bundle && bundle.entity_index)) {
      for (const e of bundle.entity_index) {
        if (e.id) indexById.set(String(e.id), e);
        if (e.label) {
          indexByLabel.set(String(e.label).toLowerCase(), e);
          indexByNorm.set(normEntityKey(e.label), e);
        }
      }
    }
    const findHit = (id, label) => {
      if (id && indexById.has(id)) return indexById.get(id);
      if (label && indexByLabel.has(label.toLowerCase())) return indexByLabel.get(label.toLowerCase());
      if (label && indexByNorm.has(normEntityKey(label))) return indexByNorm.get(normEntityKey(label));
      if (id && indexByNorm.has(normEntityKey(id))) return indexByNorm.get(normEntityKey(id));
      return null;
    };
    const seen = new Set();
    const out = [];
    for (const item of list) {
      if (typeof item === "string") {
        const hit = findHit(item, item);
        const key = hit ? hit.id : normEntityKey(item);
        if (seen.has(key)) continue;
        seen.add(key);
        out.push(hit ? { id: hit.id, label: hit.label, kind: hit.kind, count: hit.place_ids ? hit.place_ids.length : hit.count, spotlightable: true } : { id: item, label: item, spotlightable: false });
      } else if (item && typeof item === "object") {
        const eid = String(item.id || item.entity_id || item.label || item.name || "");
        const label = String(item.label || item.name || eid);
        const hit = findHit(eid, label);
        const key = hit ? hit.id : normEntityKey(label);
        if (!label || seen.has(key)) continue;
        seen.add(key);
        out.push({
          id: hit ? hit.id : eid,
          label: hit ? hit.label : label,
          kind: item.kind || (hit && hit.kind) || "",
          count: item.count ?? (hit && hit.place_ids ? hit.place_ids.length : null),
          spotlightable: Boolean(hit)
        });
      }
    }
    return out;
  }

  function renderEntityChips(entities, title = "") {
    const list = normalizeEntitiesList(entities);
    if (!list.length) return "";
    const activeId = activeSpotlight && String(activeSpotlight.id);
    const chipsHtml = list.slice(0, 36).map((ent) => {
      if (ent.spotlightable) {
        const isAct = activeId && activeId === String(ent.id);
        return `<button type="button" class="entity-chip${isAct ? " is-active" : ""}" data-spotlight-id="${esc(ent.id)}" title="${esc(I.t("fact_related_entities"))}">${esc(ent.label)}${ent.count ? `<span class="entity-chip-count">${I.fmtInt(ent.count)}</span>` : ""}</button>`;
      }
      return `<span class="entity-chip">${esc(ent.label)}</span>`;
    }).join("");
    if (!title) return `<div class="entity-chip-group">${chipsHtml}</div>`;
    return `<div class="dossier-section"><h3 class="dossier-sec-title">${esc(title)}</h3><div class="entity-chip-group">${chipsHtml}</div></div>`;
  }

  function renderPlace(bcEl, titleEl, subEl, bodyEl) {
    const pid = currentSelection.id;
    const pl = getPlaceRecord(pid);
    const flurFeat = currentSelection.feature || window.REUSS_POLYGONS.findPolygonFeature("place", pid);
    const fp = (flurFeat && flurFeat.properties) || {};

    const name = pl.name || fp.name || pid;
    const landestheil = pl.landestheil || fp.landestheil || "";
    const justizamt = pl.justizamt || fp.justizamt_1870 || "";
    const parochie = pl.parochie || fp.parochie_1870 || "";
    const geology = pl.geology_unit || fp.geology_unit || "";
    const forst = pl.forstrevier || fp.forstrevier || "";
    const dialect = pl.dialect_zone || fp.dialect_zone || "";
    const kind = I.getLang() === "en" ? (pl.kind_en || pl.kind || "") : (pl.kind || "");

    const crumbs = [I.t("entity_place")];
    if (landestheil) crumbs.push(`<button type="button" class="crumb-link" data-jump-type="territory" data-jump-id="${esc(landestheil)}">${esc(landestheil)}</button>`);
    if (justizamt) crumbs.push(`<button type="button" class="crumb-link" data-jump-type="justizamt" data-jump-id="${esc(justizamt)}">${esc(justizamt)}</button>`);
    bcEl.innerHTML = crumbs.join(" / ");

    titleEl.textContent = name;
    const subParts = [];
    if (kind) subParts.push(esc(kind));
    if (pl.settlement_form && pl.settlement_form.toLowerCase() !== kind.toLowerCase()) {
      subParts.push(esc(pl.settlement_form));
    }
    if (pl.gazetteer_page) {
      subParts.push(`<a class="edition-link" href="${esc(pl.edition_url || editionUrl(pl.gazetteer_page))}" target="_blank" rel="noopener">${esc(I.t("edition_page"))} ${esc(pl.gazetteer_page)}</a>`);
    }
    subEl.innerHTML = subParts.join(" ");

    const popSeries = pl.pop_series || {};
    const pop1867 = popSeries["1867"] ?? fp.inhabitants_1867 ?? null;
    const houses = pl.houses_1867 ?? fp.houses_1867 ?? null;
    const growth = pl.pop_growth_pct ?? fp.pop_growth_pct ?? null;
    const fm = pl.first_mention_year ?? fp.first_mention_year ?? null;
    const elevFuss = pl.elevation_fuss ?? fp.elevation_fuss ?? null;
    const elevM = pl.elevation_m ?? fp.elevation_m ?? null;
    const topo = pl.toponym_layer || fp.toponym_layer || "";
    const topoLabel = topo ? I.t(S.toponymCategory({ toponym_layer: topo }).i18n) : "–";

    const factsHtml = `
      <div class="dossier-facts">
        <div class="fact-cell"><span class="fact-label">${esc(I.t("fact_elevation"))}</span><span class="fact-val">${esc(I.fmtElevation(elevFuss, elevM))}</span></div>
        <div class="fact-cell"><span class="fact-label">${esc(I.t("fact_pop_1867"))}</span><span class="fact-val">${I.fmtInt(pop1867)}${houses ? ` (${I.fmtInt(houses)} ${esc(I.t("units_houses"))})` : ""}</span></div>
        <div class="fact-cell"><span class="fact-label">${esc(I.t("fact_justizamt"))}</span>${justizamt ? `<button type="button" class="fact-link" data-jump-type="justizamt" data-jump-id="${esc(justizamt)}">${esc(justizamt)}</button>` : '<span class="fact-val">–</span>'}</div>
        <div class="fact-cell"><span class="fact-label">${esc(I.t("fact_parochie"))}</span>${parochie ? `<button type="button" class="fact-link" data-jump-type="parochie" data-jump-id="${esc(parochie)}">${esc(parochie)}</button>` : '<span class="fact-val">–</span>'}</div>
        <div class="fact-cell"><span class="fact-label">${esc(I.t("fact_geology"))}</span>${geology ? `<button type="button" class="fact-link" data-jump-type="geology" data-jump-id="${esc(geology)}">${esc(geology)}</button>` : '<span class="fact-val">–</span>'}</div>
        <div class="fact-cell"><span class="fact-label">${esc(I.t("fact_dialect"))}</span>${dialect ? `<button type="button" class="fact-link" data-jump-type="dialect" data-jump-id="${esc(dialect)}">${esc(dialect)}</button>` : '<span class="fact-val">–</span>'}</div>
        ${forst ? `<div class="fact-cell"><span class="fact-label">${esc(I.t("fact_forstrevier"))}</span><button type="button" class="fact-link" data-jump-type="forest" data-jump-id="${esc(forst)}">${esc(forst)}</button></div>` : `<div class="fact-cell"><span class="fact-label">${esc(I.t("fact_first_mention"))}</span><span class="fact-val">${fm ? esc(String(fm)) : "–"}</span></div>`}
        <div class="fact-cell"><span class="fact-label">${esc(I.t("fact_toponym"))}</span><span class="fact-val">${esc(topoLabel)}</span></div>
      </div>
    `;

    const pctHtml = buildPercentileBars(pl.percentiles || fp.percentiles);
    const sparkHtml = buildPopulationSparkline(popSeries, growth);
    const livestockHtml = buildLivestockStackedBar(pl.livestock_breakdown || (pl.landuse && pl.landuse.livestock), pl, fp);
    const summaryTxt = I.pick(pl, "summary") || pl.summary_de || "";
    const summaryHtml = summaryTxt ? `<p class="dossier-sub-note">${esc(summaryTxt)}</p>` : "";

    /* Compute domain counts for the pinned 6-tab bar */
    const dCounts = computePlaceDomainCounts(pl, fp);
    const tabs = [
      ["all", I.t("tab_all"), null],
      ["nature", I.t("tab_nature"), dCounts.nature],
      ["landuse", I.t("tab_landuse"), dCounts.landuse],
      ["economy", I.t("tab_economy"), dCounts.economy],
      ["society", I.t("tab_society"), dCounts.society],
      ["history", I.t("tab_history"), dCounts.history]
    ];
    if (!tabs.some(([id]) => id === activeTab)) activeTab = "all";

    const tabsEl = document.getElementById("inspector-tabs");
    if (tabsEl) {
      tabsEl.hidden = false;
      tabsEl.innerHTML = tabs.map(([id, label, cnt]) => `
        <button type="button"
                class="dossier-tab${activeTab === id ? " is-active" : ""}"
                role="tab"
                aria-selected="${activeTab === id ? "true" : "false"}"
                data-dossier-tab="${id}">${esc(label)}${cnt > 0 ? `<span class="dossier-tab-count">${I.fmtInt(cnt)}</span>` : ""}</button>
      `).join("");
      bindBodyEvents(tabsEl, null);
    }

    const detailHtml = buildPlaceDomainDetails(pl, fp, activeTab);
    const quotes = collectPlaceQuotes(pl, activeTab);

    bodyEl.innerHTML = (activeTab === "all" ? (factsHtml + summaryHtml + pctHtml + sparkHtml + livestockHtml) : "") + detailHtml + renderQuotesBlock(quotes);
    bindBodyEvents(bodyEl, bcEl);
  }

  function computePlaceDomainCounts(pl, fp) {
    if (pl.domain_counts && typeof pl.domain_counts === "object") {
      return {
        nature: Number(pl.domain_counts.nature || 0),
        landuse: Number(pl.domain_counts.landuse || 0),
        economy: Number(pl.domain_counts.economy || 0),
        society: Number(pl.domain_counts.society || 0),
        history: Number(pl.domain_counts.history || 0)
      };
    }
    const counts = { nature: 0, landuse: 0, economy: 0, society: 0, history: 0 };
    const ebd = pl.entities_by_domain || {};
    for (const k of Object.keys(counts)) {
      if (Array.isArray(ebd[k])) counts[k] += ebd[k].length;
    }
    const rawQ = Array.isArray(pl.quotes) ? pl.quotes : [];
    for (const q of rawQ) {
      const d = domainOfQuote(q);
      if (counts[d] !== undefined) counts[d] += 1;
    }
    if (Array.isArray(pl.events)) counts.history = Math.max(counts.history, pl.events.length);
    if ((pl.nature && ((pl.nature.waters || []).length || (pl.nature.flora || []).length || (pl.nature.fauna || []).length)) && counts.nature === 0) counts.nature = 1;
    if (((pl.landuse && pl.landuse.soil_quality) || fp.soil_quality || fp.ponds_count) && counts.landuse === 0) counts.landuse = 1;
    if (((pl.economy && ((pl.economy.mining || []).length || (pl.economy.industry || []).length || pl.economy.mills)) || fp.mills_count) && counts.economy === 0) counts.economy = 1;
    if (((pl.society && (pl.society.church || pl.society.school)) || fp.has_church || fp.has_school) && counts.society === 0) counts.society = 1;
    return counts;
  }

  function renderRiver(bcEl, titleEl, subEl, bodyEl) {
    const rid = currentSelection.id;
    const p = (currentSelection.feature && currentSelection.feature.properties) || {};
    const dos = lookupDossier("rivers", rid, p.name) || {};
    const name = dos.name || I.pick(p, "name") || p.name || rid;
    const basin = dos.basin || p.basin || "";
    const flRaw = dos.floesse ?? p.floesse;
    const flActive = Boolean(flRaw && String(flRaw).toLowerCase() !== "none" && String(flRaw).toLowerCase() !== "false");
    const pmActive = Boolean(dos.perlmuschel ?? p.perlmuschel);

    bcEl.textContent = I.t("entity_river");
    titleEl.textContent = name;
    subEl.innerHTML = basin ? esc(basin) : "";

    const badges = [];
    if (flActive) badges.push(`<span class="water-badge is-floesse">${esc(I.t("fact_floesse"))}${typeof flRaw === "string" && flRaw !== "true" ? ` (${esc(flRaw.replace(/_/g, " "))})` : ""}</span>`);
    if (pmActive) badges.push(`<span class="water-badge">${esc(I.t("fact_perlmuschel"))}</span>`);
    const badgeHtml = badges.length ? `<div class="water-badge-row">${badges.join("")}</div>` : "";

    const rows = [];
    if (basin) rows.push([I.t("fact_basin"), basin]);
    const fallM = dos.fall_m ?? p.brueckner_fall_m ?? p.fall_m;
    const fallFt = dos.fall_fuss ?? p.fall_fuss;
    if (fallM != null || fallFt != null) rows.push([I.t("fact_fall"), I.fmtElevation(fallFt, fallM)]);
    if (dos.length_km != null || p.length_km != null) rows.push([I.t("fact_length"), `${I.fmtDec(dos.length_km ?? p.length_km, 1)} km`]);
    const mills = dos.mills_along ?? p.mills_along ?? p.mills;
    if (mills) rows.push([I.t("fact_mills"), I.fmtInt(mills)]);
    if (Array.isArray(dos.tributaries) && dos.tributaries.length) rows.push([I.t("fact_tributaries"), dos.tributaries.join(", ")]);
    if (dos.floods_note || (Array.isArray(dos.floods) && dos.floods.length)) {
      rows.push([I.t("fact_floods"), dos.floods_note || dos.floods.map((f) => typeof f === "string" ? f : (f.year ? `${f.year}: ${f.text || f.summary || ""}` : f.text || "")).filter(Boolean).slice(0, 4).join("; ")]);
    }
    if (dos.floesse_note || (Array.isArray(dos.floesse_facts) && dos.floesse_facts.length)) {
      rows.push([I.t("fact_floesse"), dos.floesse_note || dos.floesse_facts.join("; ")]);
    }
    if (dos.perlmuschel_note || (Array.isArray(dos.perlmuschel_facts) && dos.perlmuschel_facts.length)) {
      rows.push([I.t("fact_perlmuschel"), dos.perlmuschel_note || dos.perlmuschel_facts.join("; ")]);
    }

    const summaryHtml = dos.summary ? `<p class="dossier-sub-note">${esc(dos.summary)}</p>` : "";
    const dlHtml = rows.length ? renderDlSection(I.t("fact_hydrography"), rows) : "";

    const millsListHtml = Array.isArray(dos.mills_list) && dos.mills_list.length ? `
      <div class="dossier-section">
        <h3 class="dossier-sec-title">${esc(I.t("fact_mills"))} <span class="dossier-sec-meta">${I.fmtInt(mills || dos.mills_list.length)}</span></h3>
        <div class="entity-chip-group">
          ${dos.mills_list.map((ml) => `<button type="button" class="entity-chip" data-jump-type="place" data-jump-id="${esc(ml.place_id)}">${esc(ml.name)}<span class="entity-chip-count">${I.fmtInt(ml.mills)}</span></button>`).join("")}
        </div>
      </div>
    ` : "";

    const entityList = (Array.isArray(dos.entities) && dos.entities.length) ? dos.entities : (dos.fish_and_species || dos.species || []);
    const entitiesHtml = renderEntityChips(entityList, I.t("fact_attested_entities"));

    const ripRaw = Array.isArray(dos.riparian_place_ids) && dos.riparian_place_ids.length ? dos.riparian_place_ids
      : (Array.isArray(dos.riparian_places) ? dos.riparian_places : (Array.isArray(p.riparian_places) ? p.riparian_places : []));
    const ripPlaces = ripRaw.map((entry) => {
      const id = typeof entry === "object" && entry ? entry.id : entry;
      const nm = typeof entry === "object" && entry ? entry.name : entry;
      if (bundle.places && id && bundle.places[id]) return bundle.places[id];
      return Object.values(bundle.places || {}).find((pl) => String(pl.name).toLowerCase() === String(nm).toLowerCase()) || null;
    }).filter(Boolean);
    const ripHtml = ripPlaces.length ? `
      <div class="dossier-section">
        <h3 class="dossier-sec-title">${esc(I.t("fact_riparian_places"))} <span class="dossier-sec-meta">${I.fmtInt(ripPlaces.length)}</span></h3>
        <div class="member-list">
          ${ripPlaces.map((m) => {
            const pop = getPlacePop1867(m);
            return `<button type="button" class="member-row" data-jump-type="place" data-jump-id="${esc(m.id)}"><span class="member-name">${esc(m.name)}</span><span class="member-stat">${pop ? I.fmtInt(pop) : "–"}${m.elevation_m ? ` / ${I.fmtInt(m.elevation_m)} m` : ""}</span></button>`;
          }).join("")}
        </div>
      </div>
    ` : "";

    const quotes = Array.isArray(dos.quotes) && dos.quotes.length ? dos.quotes : normalizeFeatureQuotes(p);
    bodyEl.innerHTML = badgeHtml + summaryHtml + dlHtml + millsListHtml + entitiesHtml + ripHtml + renderQuotesBlock(quotes);
    bindBodyEvents(bodyEl, bcEl);
  }

  function renderPond(bcEl, titleEl, subEl, bodyEl) {
    const pid = currentSelection.id;
    const p = (currentSelection.feature && currentSelection.feature.properties) || {};
    const dos = lookupDossier("ponds", pid, p.name) || {};
    const cluster = dos.cluster || p.cluster || "";
    const clusterDos = (cluster && dossiers && dossiers.pond_clusters && dossiers.pond_clusters[cluster]) || {};
    const name = dos.name || I.pick(p, "name") || p.name || pid;
    const areaHa = dos.area_ha ?? p.area_ha;

    bcEl.textContent = I.t("entity_pond");
    titleEl.textContent = name;
    subEl.innerHTML = cluster ? esc(cluster) : "";

    const rows = [];
    if (cluster) rows.push([I.t("fact_cluster"), cluster]);
    if (areaHa != null) {
      const morgen = Number(areaHa) / 0.2553;
      rows.push([I.t("fact_area_ha"), `${I.fmtDec(areaHa, 2)} ha (${I.fmtDec(morgen, 1)} ${I.t("units_morgen")})`]);
    }
    const fishNote = dos.fishery_note || clusterDos.summary || (Array.isArray(dos.fishery_facts) && dos.fishery_facts.length ? dos.fishery_facts.join("; ") : "");
    const fishList = (Array.isArray(dos.fish_and_species) && dos.fish_and_species.length) ? dos.fish_and_species
      : (Array.isArray(clusterDos.fish_species) && clusterDos.fish_species.length) ? clusterDos.fish_species
      : (Array.isArray(dossiers && dossiers.pond_fish_species) ? dossiers.pond_fish_species : []);
    const speciesStr = fishList.length
      ? fishList.map((x) => typeof x === "string" ? x : (x.label || x.name || "")).filter(Boolean).join(", ")
      : (Array.isArray(dos.fish_species) && dos.fish_species.length ? dos.fish_species.join(", ") : "");
    if (fishNote && speciesStr) {
      rows.push([I.t("fact_fishery"), `${fishNote} (${speciesStr})`]);
    } else if (fishNote) {
      rows.push([I.t("fact_fishery"), fishNote]);
    } else if (speciesStr) {
      rows.push([I.t("fact_fishery"), speciesStr]);
    }

    const parentId = dos.parent_place_id || p.parent_place_id;
    const parentPl = parentId && bundle.places && bundle.places[parentId];
    const parentHtml = parentPl ? `
      <div class="dossier-section">
        <h3 class="dossier-sec-title">${esc(I.t("fact_parent_village"))}</h3>
        <div class="member-list">
          <button type="button" class="member-row" data-jump-type="place" data-jump-id="${esc(parentPl.id)}">
            <span class="member-name">${esc(parentPl.name)}</span>
            <span class="member-stat">${parentPl.landestheil ? esc(parentPl.landestheil) : ""}</span>
          </button>
        </div>
      </div>
    ` : "";

    const summaryHtml = dos.summary ? `<p class="dossier-sub-note">${esc(dos.summary)}</p>` : "";
    const entitiesHtml = renderEntityChips(dos.entities || [], I.t("fact_attested_entities"));
    const quotes = Array.isArray(dos.quotes) && dos.quotes.length ? dos.quotes : normalizeFeatureQuotes(p);

    bodyEl.innerHTML = summaryHtml + (rows.length ? renderDlSection(I.t("entity_pond"), rows) : "") + parentHtml + entitiesHtml + renderQuotesBlock(quotes);
    bindBodyEvents(bodyEl, bcEl);
  }

  function renderWatershed(bcEl, titleEl, subEl, bodyEl) {
    const wid = currentSelection.id;
    const p = (currentSelection.feature && currentSelection.feature.properties) || {};
    const dos = lookupDossier("watersheds", wid, p.name_de || p.name) || {};
    const name = dos.name || I.pick(p, "name") || p.name_de || p.name || I.t("watershed_line");

    bcEl.textContent = I.t("entity_watershed");
    titleEl.textContent = name;
    subEl.textContent = I.pick(p, "basins") || dos.basins || p.basins_de || "";

    const rows = [];
    if (dos.basins || p.basins_de) rows.push([I.t("fact_basins_divided"), I.pick(p, "basins") || dos.basins || p.basins_de]);
    if (dos.role || p.note_de) rows.push([I.t("fact_watershed_role"), dos.role || p.note_de]);
    if (dos.elev_range) rows.push([I.t("fact_elevation"), dos.elev_range]);

    const riverIds = Array.isArray(dos.river_ids) ? dos.river_ids : [];
    const riverChips = riverIds.length ? `
      <div class="dossier-section">
        <h3 class="dossier-sec-title">${esc(I.t("entity_river"))}</h3>
        <div class="entity-chip-group">
          ${riverIds.map((rid) => {
            const rf = window.REUSS_LAYERS && window.REUSS_LAYERS.findCorridorFeature("river", rid);
            const rLbl = (rf && rf.properties && rf.properties.name) || rid.replace(/^riv_/, "");
            return `<button type="button" class="entity-chip is-water" data-jump-type="river" data-jump-id="${esc(rid)}">${esc(rLbl)}</button>`;
          }).join("")}
        </div>
      </div>
    ` : "";

    const quotes = Array.isArray(dos.quotes) && dos.quotes.length ? dos.quotes : normalizeFeatureQuotes(p);
    bodyEl.innerHTML = (rows.length ? renderDlSection(I.t("entity_watershed"), rows) : "") + riverChips + renderQuotesBlock(quotes);
    bindBodyEvents(bodyEl, bcEl);
  }

  function buildPercentileBars(pct) {
    if (!pct || typeof pct !== "object") return "";
    const items = [
      [I.t("pct_elev"), pct.elev_pct],
      [I.t("pct_density"), pct.pop_density_pct],
      [I.t("pct_growth"), pct.growth_pct],
      [I.t("pct_livestock"), pct.livestock_pct]
    ].filter(([, v]) => v !== null && v !== undefined && !Number.isNaN(Number(v)));
    if (!items.length) return "";
    return `
      <div class="percentile-box">
        ${items.map(([lbl, val]) => {
          const p = Math.max(0, Math.min(100, Math.round(Number(val))));
          return `<div class="pct-item"><div class="pct-head"><span>${esc(lbl)}</span><span class="mono-num">P${p}</span></div><div class="pct-track"><span class="pct-fill" style="width:${p}%"></span></div></div>`;
        }).join("")}
      </div>
    `;
  }

  function buildPopulationSparkline(series, growthPct) {
    if (!series || typeof series !== "object") return "";
    const pts = Object.entries(series)
      .map(([yr, v]) => ({ yr: Number(yr), v: v != null ? Number(v) : null }))
      .filter((d) => !Number.isNaN(d.yr) && d.v !== null && !Number.isNaN(d.v) && d.v > 0)
      .sort((a, b) => a.yr - b.yr);
    if (pts.length < 2) return "";
    const w = 360, h = 78, padL = 24, padR = 24, padT = 22, padB = 20;
    const minY = pts[0].yr, maxY = pts[pts.length - 1].yr, spanY = Math.max(1, maxY - minY);
    const maxV = Math.max(...pts.map((d) => d.v)), minV = Math.min(...pts.map((d) => d.v)) * 0.85, spanV = Math.max(1, maxV - minV);
    const coords = pts.map((d) => ({
      yr: d.yr, v: d.v,
      x: padL + ((d.yr - minY) / spanY) * (w - padL - padR),
      y: h - padB - ((d.v - minV) / spanV) * (h - padT - padB),
      showLbl: true
    }));
    for (let i = coords.length - 2; i >= 1; i -= 1) {
      if (coords[coords.length - 1].x - coords[i].x < 38 || coords[i].x - coords[0].x < 38) coords[i].showLbl = false;
    }
    const pathD = coords.map((c, i) => `${i === 0 ? "M" : "L"}${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ");
    const stroke = S.isDark() ? "#d8a372" : "#743d25";
    const textCol = S.isDark() ? "#c1b8a5" : "#494339";
    return `
      <div class="sparkline-box">
        <div class="sparkline-head"><span>${esc(I.t("pop_series_title"))} (${pts[0].yr}–${pts[pts.length - 1].yr})</span><span class="mono-num">${growthPct != null ? esc(I.fmtPct(growthPct)) : ""}</span></div>
        <svg viewBox="0 0 ${w} ${h}" width="100%" height="${h}" aria-label="${esc(I.t("pop_series_title"))}">
          <path d="${pathD}" fill="none" stroke="${stroke}" stroke-width="1.8"/>
          ${coords.map((c) => `
            <circle cx="${c.x.toFixed(1)}" cy="${c.y.toFixed(1)}" r="3" fill="${stroke}"/>
            ${c.showLbl ? `<text x="${c.x.toFixed(1)}" y="${(c.y - 8).toFixed(1)}" text-anchor="middle" font-size="9.5" font-family="IBM Plex Mono, monospace" fill="${textCol}" paint-order="stroke" stroke="var(--panel-solid)" stroke-width="3">${esc(I.fmtInt(c.v))}</text>
            <text x="${c.x.toFixed(1)}" y="${h - 4}" text-anchor="middle" font-size="9" font-family="IBM Plex Mono, monospace" fill="${textCol}">${c.yr}</text>` : ""}
          `).join("")}
        </svg>
      </div>
    `;
  }

  function buildLivestockStackedBar(lb, pl, fp) {
    const src = lb || {};
    const items = [
      ["cattle", I.t("ls_cattle"), Number(src.cattle ?? fp.livestock_cattle ?? 0), S.LIVESTOCK_COLORS.cattle],
      ["sheep", I.t("ls_sheep"), Number(src.sheep ?? fp.livestock_sheep ?? 0), S.LIVESTOCK_COLORS.sheep],
      ["pigs", I.t("ls_pigs"), Number(src.pigs ?? fp.livestock_pigs ?? 0), S.LIVESTOCK_COLORS.pigs],
      ["horses", I.t("ls_horses"), Number(src.horses ?? fp.livestock_horses ?? 0), S.LIVESTOCK_COLORS.horses],
      ["goats", I.t("ls_goats"), Number(src.goats ?? fp.livestock_goats ?? 0), S.LIVESTOCK_COLORS.goats],
      ["bees", I.t("ls_bees"), Number(src.bees ?? src.beehives ?? fp.livestock_bees ?? 0), S.LIVESTOCK_COLORS.bees]
    ].filter((d) => d[2] > 0);
    const total = items.reduce((acc, d) => acc + d[2], 0);
    if (total <= 0) return "";
    const w = 360, h = 14;
    let x = 0;
    const rects = items.map(([, , val, col]) => {
      const rw = (val / total) * w;
      const out = `<rect x="${x.toFixed(1)}" y="0" width="${Math.max(1.5, rw).toFixed(1)}" height="${h}" fill="${col}"/>`;
      x += rw;
      return out;
    }).join("");
    const rawPer100 = src.per_100 ?? (pl && pl.livestock_per_100) ?? fp.livestock_per_100 ?? null;
    const per100 = rawPer100 != null ? ` (${Number(rawPer100) < 10 ? I.fmtDec(rawPer100, 1) : I.fmtInt(rawPer100)} / 100 ${I.t("units_inhabitants")})` : "";
    return `
      <div class="sparkline-box">
        <div class="sparkline-head"><span>${esc(I.t("livestock_bar_title"))}</span><span class="mono-num">${I.fmtInt(total)}${esc(per100)}</span></div>
        <svg viewBox="0 0 ${w} ${h}" width="100%" height="${h}" style="display:block;border:1px solid var(--rule-strong)" aria-label="${esc(I.t("livestock_bar_title"))}">${rects}</svg>
        <div class="livestock-legend">${items.map(([, lbl, val, col]) => `<span class="legend-row"><span class="legend-swatch" style="background:${col};width:9px;height:9px"></span><span>${esc(lbl)}: <span class="mono-num">${I.fmtInt(val)}</span></span></span>`).join("")}</div>
      </div>
    `;
  }

  function buildPlaceDomainDetails(pl, fp, tab) {
    const sections = [];
    const lu = pl.landuse || {};
    const eco = pl.economy || {};
    const soc = pl.society || {};
    const nat = pl.nature || {};
    const ebd = pl.entities_by_domain || {};

    if (tab === "all" || tab === "nature") {
      const rows = [];
      if (Array.isArray(nat.waters) && nat.waters.length) rows.push([I.t("entity_river"), nat.waters.join(", ")]);
      if (Array.isArray(nat.flora) && nat.flora.length) rows.push(["Flora", nat.flora.join(", ")]);
      if (Array.isArray(nat.fauna) && nat.fauna.length) rows.push(["Fauna", nat.fauna.join(", ")]);
      if (Array.isArray(nat.climate) && nat.climate.length) rows.push([I.t("pt_climate_stations"), nat.climate.join(", ")]);
      if (rows.length) sections.push(renderDlSection(I.t("tab_nature"), rows));
      if (Array.isArray(ebd.nature) && ebd.nature.length) sections.push(renderEntityChips(ebd.nature, tab === "nature" ? I.t("fact_related_entities") : ""));
    }

    if (tab === "all" || tab === "landuse") {
      const rows = [];
      const luCat = S.landuseCategory({ landuse_class: fp.landuse_class || lu.dominant_use });
      rows.push([I.t("fact_landuse"), I.t(luCat.i18n)]);
      if (lu.soil_quality || fp.soil_quality) rows.push([I.t("fact_soil"), lu.soil_quality || fp.soil_quality]);
      if (lu.flur_morgen || fp.flur_morgen) rows.push([I.t("fact_flur_area"), `${I.fmtInt(lu.flur_morgen || fp.flur_morgen)} ${I.t("units_morgen")}`]);
      if (fp.ponds_count) rows.push([I.t("pt_livestock_ponds"), `${I.fmtInt(fp.ponds_count)} ${I.t("fact_ponds_unit")}`]);
      if (Array.isArray(lu.arable_crops) && lu.arable_crops.length) rows.push([I.t("pt_crops_estates"), lu.arable_crops.join(", ")]);
      if (rows.length) sections.push(renderDlSection(I.t("tab_landuse"), rows));
      if (Array.isArray(ebd.landuse) && ebd.landuse.length) sections.push(renderEntityChips(ebd.landuse, tab === "landuse" ? I.t("fact_related_entities") : ""));
    }

    if (tab === "all" || tab === "economy") {
      const rows = [];
      if (Array.isArray(eco.mining) && eco.mining.length) rows.push([I.t("pt_mining_hammers"), eco.mining.join(", ")]);
      if (Array.isArray(eco.industry) && eco.industry.length) rows.push([I.t("pt_industry_mills"), eco.industry.join(", ")]);
      if (eco.mills || fp.mills_count) rows.push([I.t("fact_mills"), I.fmtInt(eco.mills || fp.mills_count)]);
      if (fp.weavers_village) {
        const isVillage = String(pl.kind || "").toLowerCase() === "dorf";
        rows.push([I.t("fact_weaving"), I.t(isVillage ? "fact_weaving_village" : "fact_weaving_town")]);
      }
      if (Array.isArray(eco.estates) && eco.estates.length) rows.push([I.t("fact_estates"), eco.estates.join(", ")]);
      if (Array.isArray(pl.facilities) && pl.facilities.length) {
        rows.push([I.t("fact_facilities"), pl.facilities.map((x) => typeof x === "string" ? x : (x.name || x.label || "")).filter(Boolean).slice(0, 10).join(", ")]);
      }
      if (rows.length) sections.push(renderDlSection(I.t("tab_economy"), rows));
      if (Array.isArray(ebd.economy) && ebd.economy.length) sections.push(renderEntityChips(ebd.economy, tab === "economy" ? I.t("fact_related_entities") : ""));
    }

    if (tab === "all" || tab === "society") {
      const rows = [];
      const inst = [];
      if (soc.church || fp.has_church) inst.push(I.getLang() === "de" ? "Kirche" : "Church");
      if (soc.school || fp.has_school) inst.push(I.getLang() === "de" ? "Schule" : "School");
      if (inst.length) rows.push([I.t("pt_institutions_monuments"), inst.join(", ")]);
      if (Array.isArray(soc.customs_sagen) && soc.customs_sagen.length) rows.push([I.t("pt_wuestungen_sagen"), soc.customs_sagen.join(", ")]);
      if (Array.isArray(soc.health) && soc.health.length) rows.push([I.getLang() === "de" ? "Gesundheit / Seuchen" : "Health / Epidemics", soc.health.join(", ")]);
      if (Array.isArray(pl.persons) && pl.persons.length) {
        rows.push([I.t("fact_persons"), pl.persons.map((x) => typeof x === "string" ? x : (x.name || x.label || "")).filter(Boolean).slice(0, 10).join(", ")]);
      }
      if (rows.length) sections.push(renderDlSection(I.t("tab_society"), rows));
      if (Array.isArray(ebd.society) && ebd.society.length) sections.push(renderEntityChips(ebd.society, tab === "society" ? I.t("fact_related_entities") : ""));
    }

    if (tab === "all" || tab === "history") {
      const evs = Array.isArray(pl.events) ? pl.events : [];
      if (evs.length) {
        const list = evs.slice(0, tab === "history" ? 28 : 10).map((ev) => {
          const yr = ev.year || ev.date || "";
          const txt = I.pick(ev, "summary") || ev.text || ev.title || ev.description || "";
          const pg = ev.page ? ` <a class="edition-link" href="${esc(ev.edition_url || editionUrl(ev.page))}" target="_blank" rel="noopener">${esc(I.t("open_edition"))} ${esc(ev.page)}</a>` : "";
          return `<div class="quote-item"><p class="quote-text">${yr ? `<strong class="mono-num">${esc(String(yr))}</strong> ` : ""}${esc(txt)}${pg}</p></div>`;
        }).join("");
        sections.push(`<div class="dossier-section"><h3 class="dossier-sec-title">${esc(I.t("fact_events_dated"))} <span class="dossier-sec-meta">${I.fmtInt(evs.length)}</span></h3><div class="quote-list">${list}</div></div>`);
      }
      if (Array.isArray(ebd.history) && ebd.history.length) sections.push(renderEntityChips(ebd.history, tab === "history" ? I.t("fact_related_entities") : ""));
    }

    /* Overview top linked entities if none shown per domain yet */
    if (tab === "all" && !Object.keys(ebd).length && Array.isArray(pl.entities) && pl.entities.length) {
      sections.push(renderEntityChips(pl.entities, I.t("fact_related_entities")));
    }

    return sections.join("");
  }

  function renderDlSection(title, rows) {
    return `
      <div class="dossier-section">
        <h3 class="dossier-sec-title">${esc(title)}</h3>
        <dl class="dossier-dl">
          ${rows.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(String(v))}</dd>`).join("")}
        </dl>
      </div>
    `;
  }

  function collectPlaceQuotes(pl, tab) {
    const raw = Array.isArray(pl.quotes) ? pl.quotes : [];
    if (tab === "all") return raw;
    return raw.filter((q) => domainOfQuote(q) === tab);
  }

  function quoteMatchesSpotlight(q) {
    if (!activeSpotlight || !q) return false;
    const lbl = normEntityKey(activeSpotlight.label || "");
    if (!lbl || lbl.length < 3) return false;
    const txt = String(q.text || q.quote || "").replace(/ß/g, "ss").toLowerCase();
    return txt.includes(lbl);
  }

  function renderQuotesBlock(quotes) {
    if (!quotes || !quotes.length) {
      return `<div class="dossier-section"><h3 class="dossier-sec-title">${esc(I.t("quotes_title"))}</h3><p class="quote-text" style="color:var(--muted)">${esc(I.t("no_quotes"))}</p></div>`;
    }
    const ordered = activeSpotlight
      ? [...quotes].sort((a, b) => Number(quoteMatchesSpotlight(b)) - Number(quoteMatchesSpotlight(a)))
      : quotes;
    const shown = quotesExpanded ? ordered : ordered.slice(0, DEFAULT_QUOTES_SHOWN);
    const hasMore = ordered.length > DEFAULT_QUOTES_SHOWN;
    const moreLabel = quotesExpanded
      ? I.t("quotes_show_less")
      : I.t("quotes_show_all").replace("{n}", I.fmtInt(ordered.length));

    return `
      <div class="dossier-section">
        <h3 class="dossier-sec-title">${esc(I.t("quotes_title"))} <span class="dossier-sec-meta">${I.fmtInt(ordered.length)}</span></h3>
        <div class="quote-list">
          ${shown.map((q) => {
            const page = q.page || (Array.isArray(q.pages) ? q.pages[0] : "");
            const url = q.url || q.edition_url || editionUrl(page);
            const txt = q.text || q.quote || "";
            const isMatch = quoteMatchesSpotlight(q);
            const block = q.block || q.block_id || "";
            const anchorLabel = page ? `${I.t("edition_page")} ${page}${block ? ` (${block})` : ""}` : "";
            const domKey = domainOfQuote(q);
            const domLabel = I.t(`domain_${domKey}`);
            return `
              <div class="quote-item${isMatch ? " is-spotlight-match" : ""}">
                <p class="quote-text">„${esc(txt)}“</p>
                <div class="quote-meta">
                  <span>${esc(domLabel)}</span>
                  ${page ? `<a class="edition-link" href="${esc(url)}" target="_blank" rel="noopener">${esc(anchorLabel)}</a>` : ""}
                </div>
              </div>
            `;
          }).join("")}
        </div>
        ${hasMore ? `<button type="button" class="quotes-more-btn" id="btn-quotes-toggle">${esc(moreLabel)}</button>` : ""}
      </div>
    `;
  }

  function renderAdminUnit(bcEl, titleEl, subEl, bodyEl) {
    const type = currentSelection.type;
    const feat = currentSelection.feature || window.REUSS_POLYGONS.findPolygonFeature(type, currentSelection.id);
    const p = (feat && feat.properties) || {};
    const name = I.pick(p, "name") || p.name || p.justizamt_1870 || p.parochie_1870 || p.landestheil || currentSelection.id;
    const dos = lookupPolygonDossier(type, currentSelection.id, name) || {};

    bcEl.textContent = I.t(`entity_${type}`);
    titleEl.textContent = name;
    subEl.innerHTML = p.landestheil && type !== "territory"
      ? `<button type="button" class="crumb-link" data-jump-type="territory" data-jump-id="${esc(p.landestheil)}">${esc(p.landestheil)}</button>`
      : "";

    const members = Object.values(bundle.places || {}).filter((pl) => {
      const needle = String(name).toLowerCase();
      if (type === "territory") return String(pl.exclave_group || "").toLowerCase() === needle || String(pl.landestheil || "").toLowerCase() === needle;
      if (type === "justizamt") return String(pl.justizamt || "").toLowerCase() === needle;
      if (type === "parochie") return String(pl.parochie || "").toLowerCase() === needle;
      return false;
    }).sort((a, b) => ((b.pop_series && b.pop_series["1867"]) || 0) - ((a.pop_series && a.pop_series["1867"]) || 0));

    const totalPop = p.pop_1867 ?? p.inhabitants_1867 ?? members.reduce((acc, m) => acc + Number((m.pop_series && m.pop_series["1867"]) || 0), 0);
    const meanElev = p.mean_elevation_m ?? (members.length ? Math.round(members.reduce((a, m) => a + Number(m.elevation_m || 0), 0) / (members.filter((m) => m.elevation_m).length || 1)) : null);

    const facts = `
      <div class="dossier-facts">
        <div class="fact-cell"><span class="fact-label">${esc(I.t("fact_villages"))}</span><span class="fact-val">${I.fmtInt(p.village_count || p.villages_count || members.length)}</span></div>
        <div class="fact-cell"><span class="fact-label">${esc(I.t("fact_pop_1867"))}</span><span class="fact-val">${I.fmtInt(totalPop)}</span></div>
        <div class="fact-cell"><span class="fact-label">${esc(I.t("col_elev"))}</span><span class="fact-val">${meanElev ? `${I.fmtInt(meanElev)} m` : "–"}</span></div>
        <div class="fact-cell"><span class="fact-label">${esc(p.area_km2 ? I.t("fact_area_1870") : I.t("fact_growth"))}</span><span class="fact-val">${p.area_km2 ? `${I.fmtDec(p.area_km2, 1)} km²` : I.fmtPct(p.pop_growth_pct)}</span></div>
      </div>
    `;

    const entitiesHtml = renderEntityChips(dos.entities || [], I.t("fact_related_entities"));
    const membersHtml = members.length ? `
      <div class="dossier-section">
        <h3 class="dossier-sec-title">${esc(I.t("member_places"))} <span class="dossier-sec-meta">${I.fmtInt(members.length)}</span></h3>
        <div class="member-list">
          ${members.map((m) => {
            const pop = getPlacePop1867(m);
            return `<button type="button" class="member-row" data-jump-type="place" data-jump-id="${esc(m.id)}"><span class="member-name">${esc(m.name)}</span><span class="member-stat">${pop ? I.fmtInt(pop) : "–"}${m.elevation_m ? ` / ${I.fmtInt(m.elevation_m)} m` : ""}</span></button>`;
          }).join("")}
        </div>
      </div>
    ` : "";

    const quotes = Array.isArray(dos.quotes) && dos.quotes.length ? dos.quotes : normalizeFeatureQuotes(p);
    bodyEl.innerHTML = facts + entitiesHtml + (quotes.length ? renderQuotesBlock(quotes) : "") + membersHtml;
    bindBodyEvents(bodyEl, subEl);
  }

  function renderThematicPolygon(bcEl, titleEl, subEl, bodyEl) {
    const type = currentSelection.type;
    const feat = currentSelection.feature || window.REUSS_POLYGONS.findPolygonFeature(type, currentSelection.id);
    const p = (feat && feat.properties) || {};
    const name = I.pick(p, "name") || p.name || currentSelection.id;
    const dos = lookupPolygonDossier(type, currentSelection.id, name) || {};

    bcEl.textContent = I.t(`entity_${type}`);
    titleEl.textContent = name;
    subEl.textContent = p.landestheil || "";

    const rows = [];
    if (type === "geology") {
      const rocks = I.pick(p, "rock_types") || p.rock_types;
      if (rocks) rows.push([I.t("fact_rocks"), Array.isArray(rocks) ? rocks.join(", ") : rocks]);
      if (I.pick(p, "soil_fertility")) rows.push([I.t("fact_soil"), I.pick(p, "soil_fertility")]);
      if (Array.isArray(p.mineral_resources) && p.mineral_resources.length) {
        const resTxt = p.mineral_resources.map((r) => typeof r === "string" ? r : ((I.pick(r, "resource") || r.resource_de || r.name || "") + (r.localities ? ` (${r.localities})` : ""))).filter(Boolean).slice(0, 8).join("; ");
        if (resTxt) rows.push([I.t("fact_minerals"), resTxt]);
      } else if (typeof p.mineral_resources === "string" && p.mineral_resources) {
        rows.push([I.t("fact_minerals"), p.mineral_resources]);
      }
      if (p.fossils_summary) rows.push([I.t("fact_fossils"), p.fossils_summary]);
    } else if (type === "forest") {
      const trees = I.pick(p, "dominant_species") || p.dominant_species || p.tree_class || p.dominant_trees;
      if (trees) rows.push([I.t("fact_dominant_trees"), trees]);
      const morgen = p.morgen_1870 || p.kammergut_forest_morgen;
      if (morgen) {
        const ha = p.kammergut_forest_ha || (Number(morgen) * 0.2553);
        rows.push([I.t("fact_flur_area"), `${I.fmtDec(morgen, 1)} ${I.t("units_morgen")} (${I.fmtDec(ha, 1)} ha)`]);
      } else if (p.area_km2) {
        rows.push([I.t("fact_flur_area"), `${I.fmtDec(p.area_km2, 1)} km²`]);
      }
      if (p.ownership_dominant || p.ownership) rows.push([I.t("fact_ownership"), p.ownership_dominant || p.ownership]);
      if (p.forstamt_inspection) rows.push([I.t("fact_forest_supervision"), p.forstamt_inspection]);
      if (Array.isArray(p.floesserei_rivers) && p.floesserei_rivers.length) rows.push([I.t("fact_floesse"), p.floesserei_rivers.join(", ")]);
      if (I.pick(p, "historic_notes")) rows.push([I.getLang() === "de" ? "Bestand & Geschichte" : "Woodland notes", I.pick(p, "historic_notes")]);
    } else if (type === "dialect") {
      if (I.pick(p, "house_form") || p.house_form) rows.push([I.t("fact_house_form"), I.pick(p, "house_form") || p.house_form]);
      if (I.pick(p, "dialect_features")) rows.push([I.t("fact_dialect"), I.pick(p, "dialect_features")]);
      if (Array.isArray(p.dialect_examples) && p.dialect_examples.length) {
        const ex = p.dialect_examples.map((e) => typeof e === "string" ? e : (e.word || e.text || e.example || "")).filter(Boolean).slice(0, 8).join(", ");
        if (ex) rows.push([I.getLang() === "de" ? "Beispiele" : "Examples", ex]);
      }
    }

    const dlHtml = rows.length ? renderDlSection(I.t(`entity_${type}`), rows) : "";
    const entitiesHtml = renderEntityChips(dos.entities || [], I.t("fact_related_entities"));
    const quotes = Array.isArray(dos.quotes) && dos.quotes.length ? dos.quotes : normalizeFeatureQuotes(p);
    if (type === "dialect" && p.housing_quote && !quotes.some((q) => (q.text || q.quote) === p.housing_quote)) {
      quotes.push({ text: p.housing_quote, page: p.page || "129", url: p.edition_url });
    }
    const memberIds = Array.isArray(p.member_place_ids) ? p.member_place_ids : (Array.isArray(p.place_ids) ? p.place_ids : []);
    const members = memberIds.map((id) => bundle.places && bundle.places[id]).filter(Boolean)
      .sort((a, b) => ((b.pop_series && b.pop_series["1867"]) || 0) - ((a.pop_series && a.pop_series["1867"]) || 0));
    const membersHtml = members.length ? `
      <div class="dossier-section">
        <h3 class="dossier-sec-title">${esc(I.t("member_places"))} <span class="dossier-sec-meta">${I.fmtInt(members.length)}</span></h3>
        <div class="member-list">
          ${members.slice(0, 40).map((m) => {
            const pop = getPlacePop1867(m);
            return `<button type="button" class="member-row" data-jump-type="place" data-jump-id="${esc(m.id)}"><span class="member-name">${esc(m.name)}</span><span class="member-stat">${pop ? I.fmtInt(pop) : "–"}${m.elevation_m ? ` / ${I.fmtInt(m.elevation_m)} m` : ""}</span></button>`;
          }).join("")}
        </div>
      </div>
    ` : "";

    bodyEl.innerHTML = dlHtml + entitiesHtml + renderQuotesBlock(quotes) + membersHtml;
    bindBodyEvents(bodyEl, bcEl);
  }

  function renderCorridor(bcEl, titleEl, subEl, bodyEl) {
    const type = currentSelection.type;
    const p = (currentSelection.feature && currentSelection.feature.properties) || {};
    const name = I.pick(p, "name") || p.name || currentSelection.id;
    bcEl.textContent = I.t(`entity_${type}`);
    titleEl.textContent = name;
    subEl.textContent = p.year || p.opened_year ? String(p.year || p.opened_year) : "";
    const rows = [];
    if (p.kind || p.type) rows.push([I.t("fact_type"), p.kind || p.type]);
    if (p.route || p.description) rows.push([I.t("fact_route"), p.route || p.description]);
    bodyEl.innerHTML = (rows.length ? renderDlSection(I.t(`entity_${type}`), rows) : "") + renderQuotesBlock(normalizeFeatureQuotes(p));
    bindBodyEvents(bodyEl, bcEl);
  }

  function renderOpenTerrain(bcEl, titleEl, subEl, bodyEl) {
    const { lat, lon, elevM, nearestPlace, distKm } = currentSelection;
    bcEl.textContent = I.t("entity_open_terrain");
    titleEl.textContent = `${lat.toFixed(4)}° N, ${lon.toFixed(4)}° E`;
    subEl.textContent = elevM != null ? I.fmtElevation(null, elevM) : "";
    const rows = [
      [I.t("fact_coords"), `${lat.toFixed(5)}° N, ${lon.toFixed(5)}° E`],
      [I.t("fact_dem_elev"), elevM != null ? I.fmtElevation(null, elevM) : "–"]
    ];
    const jumpHtml = nearestPlace ? `
      <div class="dossier-section">
        <h3 class="dossier-sec-title">${esc(I.t("nearest_village"))}</h3>
        <div class="member-list">
          <button type="button" class="member-row" data-jump-type="place" data-jump-id="${esc(nearestPlace.id)}">
            <span class="member-name">${esc(nearestPlace.name)} (${esc(nearestPlace.landestheil || "")})</span>
            <span class="member-stat">${I.fmtDec(distKm, 1)} km</span>
          </button>
        </div>
      </div>
    ` : "";
    bodyEl.innerHTML = renderDlSection(I.t("fact_dem_elev"), rows) + jumpHtml;
    bindBodyEvents(bodyEl, subEl);
  }

  function renderPointGroup(bcEl, titleEl, subEl, bodyEl) {
    const recs = currentSelection.records || [];
    bcEl.textContent = I.t(`pt_${currentSelection.layerId}`) || I.t("entity_point");
    titleEl.textContent = currentSelection.title || I.t("entity_point");
    subEl.textContent = `${I.fmtInt(recs.length)} ${I.getLang() === "de" ? "Belege" : "records"}`;
    const list = recs.map((r) => {
      const page = r.page || (Array.isArray(r.pages) ? r.pages[0] : "");
      const url = r.edition_url || r.url || editionUrl(page);
      const head = I.pick(r, "title") || r.title || r.name || r.category || "";
      const q = r.quote || r.text || r.summary || "";
      const yr = r.year || r.year_start ? `<span class="mono-num">${esc(String(r.year || r.year_start))}</span> ` : "";
      return `
        <div class="quote-item">
          <div style="font-weight:600;margin-bottom:2px">${yr}${esc(head)}</div>
          ${q ? `<p class="quote-text">„${esc(q)}“</p>` : ""}
          <div class="quote-meta"><span>${esc(r.status || r.value || "")}</span>${page ? `<a class="edition-link" href="${esc(url)}" target="_blank" rel="noopener">${esc(I.t("edition_page"))} ${esc(page)}</a>` : ""}</div>
        </div>
      `;
    }).join("");
    bodyEl.innerHTML = `<div class="quote-list">${list}</div>`;
  }

  function normalizeFeatureQuotes(p) {
    const out = [];
    const defaultPage = p.page || p.source_page || (Array.isArray(p.pages) ? p.pages[0] : p.pages);
    if (Array.isArray(p.quotes)) {
      for (const q of p.quotes) {
        if (typeof q === "string") out.push({ text: q, page: defaultPage, url: p.edition_url });
        else if (q && (q.text || q.quote)) out.push(q);
      }
    }
    const singleQuote = p.quote || p.quote_de || p.note_de;
    if (singleQuote && !out.length) out.push({ text: singleQuote, page: defaultPage, url: p.edition_url });
    return out;
  }

  function bindBodyEvents(bodyEl, extraEl) {
    const bindRoot = (root) => {
      if (!root) return;
      root.querySelectorAll("[data-jump-type]").forEach((btn) => {
        btn.addEventListener("click", () => {
          if (onNavigateEntity) {
            onNavigateEntity({ type: btn.dataset.jumpType, id: btn.dataset.jumpId, zoomTo: true });
          }
        });
      });
      root.querySelectorAll("[data-dossier-tab]").forEach((btn) => {
        btn.addEventListener("click", () => {
          activeTab = btn.dataset.dossierTab;
          quotesExpanded = false;
          render();
        });
      });
      root.querySelectorAll("[data-spotlight-id]").forEach((btn) => {
        btn.addEventListener("click", () => {
          if (onActivateSpotlight) onActivateSpotlight(btn.dataset.spotlightId);
        });
      });
      const moreBtn = root.querySelector("#btn-quotes-toggle");
      if (moreBtn) {
        moreBtn.addEventListener("click", () => {
          quotesExpanded = !quotesExpanded;
          render();
        });
      }
    };
    bindRoot(bodyEl);
    bindRoot(extraEl);
  }

  function esc(s) {
    return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  function truncate(s, max) {
    return s.length > max ? `${s.slice(0, max - 1)}…` : s;
  }

  return { init, setDossiers, setSpotlight, open, close, rerender, getSelection: () => currentSelection };
})();
