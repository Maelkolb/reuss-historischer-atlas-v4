(() => {
  const I = window.REUSS_I18N;
  const S = window.REUSS_SYMBOLOGY;
  const P = window.REUSS_POLYGONS;
  const Lyr = window.REUSS_LAYERS;
  const Prof = window.REUSS_PROFILER;
  const TL = window.REUSS_TIMELINE;
  const Insp = window.REUSS_INSPECTOR;
  const Dock = window.REUSS_DOCK;

  let bundle = null;
  let dossiers = null;
  let entityIndexById = new Map();
  let map = null;
  let defaultBounds = [[50.34, 11.42], [50.99, 12.18]];
  let searchIndex = [];
  let hoverCardEl = null;
  let searchFocusIdx = -1;

  const state = {
    plate: null,
    hillshade: true,
    contours: false,
    opacity: 65,
    poly: "territories_1870",
    corridors: ["rivers"],
    points: ["elevation_peaks", "climate_stations"],
    yearMin: 999,
    yearMax: 1870,
    status: "all",
    entity: null,
    spotlight: null,
    dock: null,
    corr: null
  };

  async function loadBundle() {
    if (window.REUSS_ATLAS_V4) {
      dossiers = window.REUSS_DOSSIERS_V4 || {};
      return window.REUSS_ATLAS_V4;
    }
    if (window.REUSS_ATLAS_V3) {
      dossiers = window.REUSS_DOSSIERS_V4 || {};
      return window.REUSS_ATLAS_V3;
    }
    const res = await fetch("data/atlas_v4_core.json");
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  }

  function normalizeBundleShape(b) {
    if (!b.places && b.places_summary) {
      b.places = b.places_summary;
    }
    entityIndexById.clear();
    if (Array.isArray(b.entity_index)) {
      for (const e of b.entity_index) {
        if (e && e.id) entityIndexById.set(String(e.id), e);
      }
    }
    return b;
  }

  async function bootstrap() {
    hoverCardEl = document.getElementById("hover-card");
    try {
      bundle = normalizeBundleShape(await loadBundle());
    } catch (err) {
      document.getElementById("map").innerHTML = `<div style="padding:72px 24px;font-family:var(--serif)">Atlas-Daten konnten nicht geladen werden (${String(err)}).</div>`;
      return;
    }

    if (bundle.meta && Array.isArray(bundle.meta.bounds)) {
      defaultBounds = bundle.meta.bounds;
    }
    if (bundle.meta && bundle.meta.edition_base_url) {
      const edLink = document.getElementById("link-edition");
      if (edLink) edLink.href = bundle.meta.edition_base_url;
    }

    initTheme();
    I.setLang("de");
    initMap();

    const sharedMapHandlers = {
      isProfiling: () => Prof.isActive(),
      onHover: showHoverCard,
      onHoverMove: positionHoverCard,
      onHoverOut: hideHoverCard,
      onFlurHover: (pid) => Dock.brushPlace(pid),
      onFlurHoverOut: () => Dock.clearBrush(),
      onMapFeatureClick: handleMapFeatureClick
    };

    P.init(map, bundle, sharedMapHandlers);
    Lyr.init(map, bundle, sharedMapHandlers);
    Prof.init(map, bundle, {
      onProfileChange: (tr) => {
        Dock.setCustomTransect(tr);
        if (tr) state.dock = "transect";
      }
    });
    TL.init((a, b) => {
      state.yearMin = a;
      state.yearMax = b;
      Lyr.setYearRange(a, b);
      updatePointCounts();
      renderLegend();
      writeHash();
    });
    Insp.init(bundle, {
      dossiers,
      onNavigateEntity: handleNavigateEntity,
      onActivateSpotlight: (eid) => activateSpotlight(eid, true)
    });
    Dock.init(bundle, {
      onSelectPlace: (placeId, zoomTo) => handleNavigateEntity({ type: "place", id: placeId, zoomTo }),
      onSelectEntity: (sel) => handleNavigateEntity(sel),
      onApplyThesisAction: applyThesisAction,
      onFilterEra: (a, b) => {
        if (!state.points.includes("historical_events")) {
          state.points = [...state.points, "historical_events"];
          Lyr.setPointLayers(state.points);
        }
        TL.pinVisible(true);
        TL.setRange(a, b, true);
        syncStudioState();
      },
      onCorrChange: (cid) => { state.corr = cid; writeHash(); },
      onResize: () => setTimeout(() => { map.invalidateSize(); Lyr.updateGraticule(); }, 60)
    });

    buildSearchIndex();
    buildStudioControls();
    bindChromeControls();
    bindKeyboard();

    const parsed = readHash();
    if (parsed.hasHash) {
      applyParsedState(parsed);
    } else if (Array.isArray(bundle.plates) && bundle.plates.length) {
      applyPlate(bundle.plates[0].id, false);
    } else {
      syncAllViews(false);
    }

    window.addEventListener("hashchange", () => {
      const next = readHash();
      if (next.hasHash) applyParsedState(next);
    });

    if (window.innerWidth <= 960) {
      document.getElementById("btn-studio-toggle").setAttribute("aria-expanded", "false");
    }
    const syncResponsiveLegend = () => {
      if (window.innerWidth < 720) {
        const plate = document.getElementById("legend-plate");
        if (plate && !plate.classList.contains("is-collapsed")) {
          plate.classList.add("is-collapsed");
          const legBtn = document.getElementById("btn-legend-toggle");
          if (legBtn) legBtn.setAttribute("aria-expanded", "false");
        }
      }
      Lyr.updateGraticule();
    };
    syncResponsiveLegend();
    window.addEventListener("resize", syncResponsiveLegend);
  }

  function initTheme() {
    const saved = safeStorageGet("reuss_atlas_v4_theme");
    if (saved === "dark" || saved === "light") {
      document.documentElement.setAttribute("data-theme", saved);
    }
    if (window.matchMedia) {
      window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
        if (!document.documentElement.getAttribute("data-theme") && map) {
          refreshAllThemes();
        }
      });
    }
  }

  function refreshAllThemes() {
    P.refreshTheme();
    Lyr.refreshTheme();
    Prof.refreshTheme();
    renderLegend();
    Insp.rerender();
    if (Dock.isOpen()) Dock.render();
  }

  function safeStorageGet(k) {
    try { return localStorage.getItem(k); } catch { return null; }
  }

  function safeStorageSet(k, v) {
    try { localStorage.setItem(k, v); } catch { }
  }

  function initMap() {
    map = L.map("map", {
      zoomControl: false,
      zoomSnap: 0.25,
      minZoom: 8,
      maxZoom: 16,
      preferCanvas: true,
      maxBounds: [[49.90, 10.60], [51.40, 13.00]],
      maxBoundsViscosity: 0.7
    });

    map.fitBounds(defaultBounds, { paddingTopLeft: [316, 62], paddingBottomRight: [44, 44] });
    if (window.innerWidth <= 960) {
      map.fitBounds(defaultBounds, { paddingTopLeft: [18, 56], paddingBottomRight: [22, 96] });
    }

    const coordEl = document.getElementById("coord-readout");
    map.on("mousemove", (ev) => {
      if (!coordEl) return;
      const elev = Prof.sampleElevation(ev.latlng.lat, ev.latlng.lng);
      const elevTxt = elev != null ? `  ${I.fmtInt(elev)} m` : "";
      coordEl.textContent = `${ev.latlng.lat.toFixed(4)}° N  ${ev.latlng.lng.toFixed(4)}° E${elevTxt}`;
    });

    map.on("zoomstart movestart", hideHoverCard);

    map.on("click", (ev) => {
      if (Prof.isActive()) return;
      handleMapBackgroundClick(ev.latlng);
    });
  }

  function showHoverCard(html, domEvent) {
    if (!hoverCardEl || !html) return;
    hoverCardEl.innerHTML = html;
    hoverCardEl.hidden = false;
    if (domEvent) positionHoverCard(domEvent);
  }

  function positionHoverCard(domEvent) {
    if (!hoverCardEl || hoverCardEl.hidden || !domEvent) return;
    const pad = 14;
    const x = domEvent.clientX + pad;
    const y = domEvent.clientY + pad;
    const inspEl = document.getElementById("inspector");
    const inspOpen = window.innerWidth > 960 && inspEl && !inspEl.hidden;
    const rightLimit = inspOpen ? (window.innerWidth - 454 - 16) : window.innerWidth;
    const maxW = rightLimit - 280;
    const maxH = window.innerHeight - 120;
    hoverCardEl.style.left = `${Math.max(10, Math.min(maxW, x))}px`;
    hoverCardEl.style.top = `${Math.max(54, Math.min(maxH, y))}px`;
  }

  function hideHoverCard() {
    if (hoverCardEl) hoverCardEl.hidden = true;
  }

  function handleMapFeatureClick(latlng, primaryHit) {
    hideHoverCard();
    const polyHits = P.collectHitsAtLatLng(latlng);
    const nearbyCorridors = Lyr.findNearbyCorridorHits ? Lyr.findNearbyCorridorHits(latlng, 14) : [];
    const stack = [];
    const seen = new Set();

    const pushHit = (h) => {
      if (!h) return;
      const k = `${h.type}:${String(h.id).toLowerCase()}`;
      if (seen.has(k)) return;
      seen.add(k);
      stack.push(h);
    };

    /* Smart 14 px snap: if a polygon was clicked right on top of a pond/river/watershed, promote water to top */
    let activeHit = primaryHit;
    const isPrimaryWater = primaryHit && ["river", "pond", "watershed", "transport", "isogloss"].includes(primaryHit.type);
    if (!isPrimaryWater && nearbyCorridors.length) {
      const topW = nearbyCorridors[0];
      if ((topW.type === "pond" && topW.distPx === 0) || (topW.distPx <= 8 && (topW.type === "river" || topW.type === "watershed"))) {
        activeHit = topW;
      }
      pushHit(activeHit);
      for (const ch of nearbyCorridors) pushHit(ch);
      pushHit(primaryHit);
    } else {
      pushHit(primaryHit);
      for (const ch of nearbyCorridors) pushHit(ch);
    }
    for (const h of polyHits) pushHit(h);

    applyHighlightForHit(activeHit, false);
    Insp.open(activeHit, stack);
    state.entity = `${activeHit.type}:${activeHit.id}`;
    writeHash();
  }

  function applyHighlightForHit(hit, zoomTo = false) {
    if (!hit) return;
    if (["river", "pond", "watershed", "transport", "isogloss"].includes(hit.type)) {
      P.clearHighlight();
      if (Lyr.highlightCorridor && hit.feature) {
        Lyr.highlightCorridor(hit.feature, hit.type);
        if (zoomTo) {
          const b = L.geoJSON(hit.feature).getBounds();
          if (b && b.isValid()) map.fitBounds(b.pad(0.28), { maxZoom: 13 });
        }
      }
      return;
    }
    if (Lyr.clearCorridorHighlight) Lyr.clearCorridorHighlight();
    if (hit.feature) {
      P.highlightFeature(hit.feature, zoomTo);
    } else if (hit.type === "place") {
      P.highlightPlace(hit.id, zoomTo);
    } else if (["territory", "justizamt", "parochie", "geology", "forest", "dialect"].includes(hit.type)) {
      P.highlightEntity(hit.type, hit.id, zoomTo);
    } else {
      P.clearHighlight();
    }
  }

  function handleMapBackgroundClick(latlng) {
    hideHoverCard();
    const nearbyCorridors = Lyr.findNearbyCorridorHits ? Lyr.findNearbyCorridorHits(latlng, 14) : [];
    if (nearbyCorridors.length) {
      handleMapFeatureClick(latlng, nearbyCorridors[0]);
      return;
    }
    const polyHits = P.collectHitsAtLatLng(latlng);
    if (polyHits.length) {
      handleMapFeatureClick(latlng, polyHits[0]);
      return;
    }

    P.clearHighlight();
    Lyr.clearParishHighlight();
    if (Lyr.clearCorridorHighlight) Lyr.clearCorridorHighlight();
    const elevM = Prof.sampleElevation(latlng.lat, latlng.lng);
    let nearest = null;
    let bestDist = Infinity;
    for (const pl of Object.values(bundle.places || {})) {
      if (pl.lat == null || pl.lon == null) continue;
      const d = map.distance(latlng, [pl.lat, pl.lon]);
      if (d < bestDist) {
        bestDist = d;
        nearest = pl;
      }
    }

    Insp.open({
      type: "open_terrain",
      id: `${latlng.lat.toFixed(4)},${latlng.lng.toFixed(4)}`,
      lat: latlng.lat,
      lon: latlng.lng,
      elevM,
      nearestPlace: nearest,
      distKm: bestDist / 1000
    });
    state.entity = null;
    writeHash();
  }

  function handleNavigateEntity(sel) {
    if (!sel) return;
    hideHoverCard();
    if (sel.type === "spotlight") {
      activateSpotlight(sel.id, true);
      return;
    }
    if (["river", "pond", "watershed", "transport", "isogloss"].includes(sel.type)) {
      const feat = Lyr.findCorridorFeature ? Lyr.findCorridorFeature(sel.type, sel.id) : null;
      const hit = { type: sel.type, id: sel.id, label: sel.label || sel.id, feature: feat };
      applyHighlightForHit(hit, Boolean(sel.zoomTo));
      Insp.open(hit);
    } else if (sel.type === "place") {
      if (Lyr.clearCorridorHighlight) Lyr.clearCorridorHighlight();
      const found = P.highlightPlace(sel.id, Boolean(sel.zoomTo));
      const pl = bundle.places && bundle.places[sel.id];
      if (!found && pl && pl.lat != null && pl.lon != null && sel.zoomTo) {
        map.setView([pl.lat, pl.lon], 13);
      }
      Insp.open({ type: "place", id: sel.id });
    } else {
      if (Lyr.clearCorridorHighlight) Lyr.clearCorridorHighlight();
      const feat = P.highlightEntity(sel.type, sel.id, Boolean(sel.zoomTo));
      Insp.open({ type: sel.type, id: sel.id, feature: feat });
    }
    state.entity = `${sel.type}:${sel.id}`;
    writeHash();
  }

  function normEntityText(s) {
    return String(s || "").replace(/\(.*?\)/g, "").replace(/ß/g, "ss").toLowerCase().trim();
  }

  function activateSpotlight(entityId, pushHash = true) {
    if (!entityId) {
      clearSpotlight(pushHash);
      return;
    }
    const needle = normEntityText(entityId);
    const ent = entityIndexById.get(String(entityId))
      || (Array.isArray(bundle.entity_index) && bundle.entity_index.find((e) => normEntityText(e.label || "") === needle || normEntityText(e.id || "") === needle));
    if (!ent) return;

    state.spotlight = ent.id;
    P.setSpotlight(ent);
    Lyr.setSpotlight(ent);
    Insp.setSpotlight(ent);

    const banner = document.getElementById("spotlight-banner");
    const titleEl = document.getElementById("spotlight-title");
    const statsEl = document.getElementById("spotlight-stats");
    if (banner && titleEl && statsEl) {
      titleEl.textContent = ent.label || ent.id;
      const parts = [];
      const nPlaces = Array.isArray(ent.place_ids) ? ent.place_ids.length : 0;
      const nRivers = Array.isArray(ent.river_ids) ? ent.river_ids.length : 0;
      const nPonds = Array.isArray(ent.pond_ids) ? ent.pond_ids.length : 0;
      const nPages = Array.isArray(ent.pages) ? ent.pages.length : 0;
      if (nPlaces) parts.push(`${I.fmtInt(nPlaces)} ${I.t("spotlight_places")}`);
      if (nRivers) parts.push(`${I.fmtInt(nRivers)} ${I.t("spotlight_rivers")}`);
      if (nPonds) parts.push(`${I.fmtInt(nPonds)} ${I.t("spotlight_ponds")}`);
      if (nPages) parts.push(`${I.fmtInt(nPages)} ${I.t("spotlight_pages")}`);
      statsEl.textContent = parts.join(", ");
      banner.hidden = false;
    }
    if (pushHash) writeHash();
  }

  function clearSpotlight(pushHash = true) {
    state.spotlight = null;
    P.clearSpotlight();
    if (Lyr.clearSpotlight) Lyr.clearSpotlight();
    Insp.setSpotlight(null);
    const banner = document.getElementById("spotlight-banner");
    if (banner) banner.hidden = true;
    if (pushHash) writeHash();
  }

  function normalizePolyMode(mode) {
    const alias = {
      forests_organic_1870: "forests_1870",
      landuse_class: "landuse_soil",
      pop_growth_pct: "pop_growth_1647_1867",
      first_mention_year: "colonization_year",
      livestock_per_100: "livestock_density"
    };
    return alias[mode] || mode || "territories_1870";
  }

  function normalizeCorridors(list) {
    const valid = new Set(S.CORRIDOR_LAYERS.map((c) => c.id));
    const out = [];
    for (const c of (list || [])) {
      const mapped = c === "watershed" ? "rivers" : c;
      if (valid.has(mapped) && !out.includes(mapped)) out.push(mapped);
    }
    return out;
  }

  function applyThesisAction(act) {
    if (!act) return;
    if (act.plate) {
      applyPlate(act.plate, false);
    }
    if (act.polygon_mode) {
      state.poly = normalizePolyMode(act.polygon_mode);
      if (!act.plate) state.plate = null;
    }
    if (Array.isArray(act.corridors)) state.corridors = normalizeCorridors(act.corridors);
    if (Array.isArray(act.points)) state.points = [...act.points];
    syncAllViews(true);
    if (Array.isArray(act.focus_bounds) && act.focus_bounds.length === 2) {
      map.fitBounds(act.focus_bounds, { padding: [50, 50], maxZoom: 12 });
    }
  }

  function buildStudioControls() {
    const counts = (bundle.meta && bundle.meta.counts) || {};
    const cEl = document.getElementById("studio-corpus-count");
    if (cEl && (counts.villages_fluren || counts.fluren)) {
      cEl.textContent = `${I.fmtInt(counts.villages_fluren || counts.fluren)} Fluren`;
    }

    const platesEl = document.getElementById("plates-list");
    const plates = Array.isArray(bundle.plates) ? bundle.plates : [];
    platesEl.innerHTML = plates.map((pl) => {
      const title = I.getLang() === "en" ? (pl.en || pl.title_en || pl.de || pl.title_de) : (pl.de || pl.title_de || pl.en || pl.title_en);
      const isBiv = S.isBivariateMode(pl.polygon_mode || pl.polygon_layer);
      return `
        <button type="button" class="plate-btn" data-plate-id="${esc(pl.id)}" role="option" aria-selected="false">
          <span class="plate-num">${esc(pl.num || "")}</span>
          <span>${esc(title)}</span>
          <span class="plate-sig${isBiv ? " is-biv" : ""}" style="background:${S.plateSignature(pl)}" aria-hidden="true"></span>
        </button>
      `;
    }).join("");

    platesEl.querySelectorAll(".plate-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        applyPlate(btn.dataset.plateId, true);
        closeMobileStudio();
      });
    });

    const polyEl = document.getElementById("polygon-modes");
    polyEl.innerHTML = S.POLYGON_MODES.map((m) => `
      <label class="mode-row" data-poly-row="${esc(m.id)}">
        <input type="radio" name="poly-mode" value="${esc(m.id)}">
        <span class="mode-swatch" style="background:${m.swatch}"></span>
        <span class="mode-label">${esc(I.t(m.i18n))}</span>
      </label>
    `).join("");

    const bivEl = document.getElementById("bivariate-modes");
    bivEl.innerHTML = S.BIVARIATE_MODES.map((m) => `
      <label class="mode-row" data-poly-row="${esc(m.id)}">
        <input type="radio" name="poly-mode" value="${esc(m.id)}">
        <span class="mode-swatch is-biv" style="background:${m.swatch}"></span>
        <span class="mode-label">${esc(I.t(m.i18n))}</span>
      </label>
    `).join("");

    document.querySelectorAll("input[name='poly-mode']").forEach((inp) => {
      inp.addEventListener("change", () => {
        state.plate = null;
        state.poly = inp.value;
        P.setMode(state.poly);
        Lyr.setContext(state.poly, state.plate);
        syncStudioState();
        renderLegend();
        writeHash();
      });
    });

    const corrEl = document.getElementById("corridor-list");
    corrEl.innerHTML = S.CORRIDOR_LAYERS.map((c) => `
      <label class="check-row" data-corr-row="${esc(c.id)}">
        <input type="checkbox" name="corridor-${esc(c.id)}" value="${esc(c.id)}">
        <span class="legend-line${c.id === "isoglosses" || c.id === "parish_links" ? " is-dashed" : ""}" style="border-top-color:${c.color}"></span>
        <span class="check-label">${esc(I.t(c.i18n))}</span>
      </label>
    `).join("");

    corrEl.querySelectorAll("input[type='checkbox']").forEach((inp) => {
      inp.addEventListener("change", () => {
        state.plate = null;
        Lyr.toggleCorridor(inp.value, inp.checked);
        state.corridors = Lyr.getActiveCorridors();
        syncStudioState();
        renderLegend();
        writeHash();
      });
    });

    const ptsEl = document.getElementById("point-layers-list");
    ptsEl.innerHTML = S.POINT_LAYERS.map((l) => `
      <label class="check-row" data-pt-row="${esc(l.id)}">
        <input type="checkbox" name="point-${esc(l.id)}" value="${esc(l.id)}">
        <span class="layer-glyph">${S.pointGlyphSvg(l.id, 15)}</span>
        <span class="check-label">${esc(I.t(l.i18n))}</span>
        <span class="row-count" data-pt-count="${esc(l.id)}"></span>
      </label>
    `).join("");

    ptsEl.querySelectorAll("input[type='checkbox']").forEach((inp) => {
      inp.addEventListener("change", () => {
        state.plate = null;
        Lyr.togglePointLayer(inp.value, inp.checked);
        state.points = Lyr.getActivePointLayers();
        syncTimelineVisibility();
        syncStudioState();
        renderLegend();
        writeHash();
      });
    });
  }

  function bindChromeControls() {
    document.querySelectorAll(".studio-tab").forEach((tab) => {
      tab.addEventListener("click", () => {
        const target = tab.dataset.studioTab;
        document.querySelectorAll(".studio-tab").forEach((tEl) => {
          const on = tEl.dataset.studioTab === target;
          tEl.classList.toggle("is-active", on);
          tEl.setAttribute("aria-selected", String(on));
        });
        document.querySelectorAll(".studio-pane").forEach((pane) => {
          pane.hidden = pane.id !== `studio-pane-${target}`;
        });
      });
    });

    document.getElementById("btn-studio-toggle").addEventListener("click", () => {
      const stage = document.getElementById("atlas-stage");
      const bd = document.getElementById("studio-backdrop");
      const btn = document.getElementById("btn-studio-toggle");
      if (window.innerWidth <= 960) {
        const open = stage.classList.toggle("is-studio-open");
        bd.hidden = !open;
        btn.setAttribute("aria-expanded", String(open));
      } else {
        const collapsed = stage.classList.toggle("is-studio-collapsed");
        btn.setAttribute("aria-expanded", String(!collapsed));
        setTimeout(() => Lyr.updateGraticule(), 210);
      }
    });
    document.getElementById("studio-backdrop").addEventListener("click", closeMobileStudio);

    document.getElementById("chk-hillshade").addEventListener("change", (ev) => {
      state.hillshade = ev.target.checked;
      P.setHillshade(state.hillshade);
      document.getElementById("row-hillshade").classList.toggle("is-active", state.hillshade);
      writeHash();
    });

    document.getElementById("chk-contours").addEventListener("change", (ev) => {
      state.contours = ev.target.checked;
      P.setContours(state.contours);
      document.getElementById("row-contours").classList.toggle("is-active", state.contours);
      writeHash();
    });

    const opSlider = document.getElementById("poly-opacity");
    const opVal = document.getElementById("poly-opacity-val");
    opSlider.addEventListener("input", () => {
      state.opacity = Number(opSlider.value);
      opVal.textContent = `${state.opacity} %`;
      P.setOverlayOpacity(state.opacity);
      writeHash();
    });

    const toggleProfile = () => Prof.toggle();
    document.getElementById("btn-profile-toggle").addEventListener("click", toggleProfile);
    document.getElementById("btn-profile-ctrl").addEventListener("click", toggleProfile);
    document.getElementById("btn-profile-undo").addEventListener("click", () => Prof.undoWaypoint());
    document.getElementById("btn-profile-clear").addEventListener("click", () => Prof.clear());
    document.getElementById("btn-profile-done").addEventListener("click", () => Prof.setActive(false));

    document.getElementById("btn-zoom-in").addEventListener("click", () => map.zoomIn());
    document.getElementById("btn-zoom-out").addEventListener("click", () => map.zoomOut());
    document.getElementById("btn-zoom-reset").addEventListener("click", () => {
      hideHoverCard();
      const inspEl = document.getElementById("inspector");
      const inspOpen = window.innerWidth > 960 && inspEl && !inspEl.hidden;
      map.fitBounds(defaultBounds, window.innerWidth <= 960
        ? { paddingTopLeft: [18, 56], paddingBottomRight: [22, 96] }
        : { paddingTopLeft: [316, 62], paddingBottomRight: [inspOpen ? 468 : 44, 44] });
    });

    document.getElementById("btn-legend-toggle").addEventListener("click", () => {
      const plate = document.getElementById("legend-plate");
      const collapsed = plate.classList.toggle("is-collapsed");
      document.getElementById("btn-legend-toggle").setAttribute("aria-expanded", String(!collapsed));
      requestAnimationFrame(() => Lyr.updateGraticule());
    });

    document.getElementById("btn-spotlight-close").addEventListener("click", () => clearSpotlight(true));

    document.getElementById("btn-inspector-close").addEventListener("click", () => {
      P.clearHighlight();
      if (Lyr.clearCorridorHighlight) Lyr.clearCorridorHighlight();
      Insp.close();
      state.entity = null;
      writeHash();
    });

    document.getElementById("btn-dock-toggle").addEventListener("click", () => {
      hideHoverCard();
      if (Dock.isOpen()) {
        Dock.close();
        state.dock = null;
      } else {
        Dock.open(state.dock || "theses");
        state.dock = Dock.getTab();
      }
      writeHash();
    });

    document.getElementById("btn-dock-close").addEventListener("click", () => {
      Dock.close();
      state.dock = null;
      writeHash();
    });

    document.querySelectorAll(".dock-tab").forEach((tab) => {
      tab.addEventListener("click", () => {
        Dock.setTab(tab.dataset.dock);
        state.dock = tab.dataset.dock;
        writeHash();
      });
    });

    document.getElementById("btn-clear-points").addEventListener("click", () => {
      state.plate = null;
      state.points = [];
      Lyr.setPointLayers([]);
      syncTimelineVisibility();
      syncStudioState();
      renderLegend();
      writeHash();
    });

    document.querySelectorAll("input[name='status-filter']").forEach((inp) => {
      inp.addEventListener("change", () => {
        state.status = inp.value;
        Lyr.setStatusFilter(state.status);
        document.querySelectorAll("input[name='status-filter']").forEach((r) => {
          r.closest(".mode-row").classList.toggle("is-active", r.checked);
        });
        updatePointCounts();
        renderLegend();
        writeHash();
      });
    });

    document.getElementById("btn-lang").addEventListener("click", () => {
      I.setLang(I.getLang() === "de" ? "en" : "de");
      buildSearchIndex();
      buildStudioControls();
      syncStudioState();
      Lyr.updateDualScale();
      TL.refreshLang();
      renderLegend();
      Insp.rerender();
      if (Dock.isOpen()) Dock.render();
    });

    document.getElementById("btn-theme").addEventListener("click", () => {
      const next = S.isDark() ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      safeStorageSet("reuss_atlas_v4_theme", next);
      refreshAllThemes();
    });

    bindTopbarSearch();
  }

  function closeMobileStudio() {
    const stage = document.getElementById("atlas-stage");
    if (stage.classList.contains("is-studio-open")) {
      stage.classList.remove("is-studio-open");
      document.getElementById("studio-backdrop").hidden = true;
      document.getElementById("btn-studio-toggle").setAttribute("aria-expanded", "false");
    }
  }

  /* Always-Accessible Topbar Unified Search across 1870 corpus */
  function buildSearchIndex() {
    searchIndex = [];
    for (const pl of Object.values(bundle.places || {})) {
      const dosP = (dossiers && dossiers.places && dossiers.places[pl.id]) || {};
      const qList = Array.isArray(dosP.quotes) && dosP.quotes.length ? dosP.quotes : (pl.quotes || []);
      const qHay = qList.slice(0, 12).map((q) => q.text || q.quote || "").join(" ");
      searchIndex.push({
        type: "place",
        id: pl.id,
        name: pl.name,
        meta: [pl.landestheil, pl.justizamt].filter(Boolean).join(" / "),
        hay: `${pl.name} ${pl.landestheil || ""} ${pl.justizamt || ""} ${pl.parochie || ""} ${qHay}`.toLowerCase()
      });
    }

    const addPoly = (key, type, labelKey, fallbackKey) => {
      let fc = bundle.polygons && bundle.polygons[key];
      if ((!fc || !Array.isArray(fc.features)) && fallbackKey) fc = bundle.polygons && bundle.polygons[fallbackKey];
      if (!fc || !Array.isArray(fc.features)) return;
      for (const f of fc.features) {
        const p = f.properties || {};
        const name = p.name_de || p.name || p.justizamt_1870 || p.parochie_1870 || p.unit_id || p.id;
        if (!name) continue;
        searchIndex.push({
          type,
          id: String(p.unit_id || p.revier_id || p.id || name),
          name: String(name),
          meta: I.t(labelKey),
          hay: `${name} ${p.name_en || ""} ${p.landestheil || ""} ${p.rock_types_de || ""} ${p.dominant_species || ""}`.toLowerCase()
        });
      }
    };
    addPoly("justizaemter_1870", "justizamt", "entity_justizamt");
    addPoly("parochien_1870", "parochie", "entity_parochie");
    addPoly("forests_organic_1870", "forest", "entity_forest", "forests_1870");
    addPoly("geology_1870", "geology", "entity_geology");

    if (Array.isArray(bundle.entity_index)) {
      for (const ent of bundle.entity_index) {
        const lbl = ent.label || ent.id;
        if (!lbl) continue;
        const nP = Array.isArray(ent.place_ids) ? ent.place_ids.length : 0;
        searchIndex.push({
          type: "spotlight",
          id: String(ent.id),
          name: String(lbl),
          meta: `${ent.kind || I.t("entity_subject")}${nP ? ` (${nP} ${I.t("spotlight_places")})` : ""}`,
          hay: `${lbl} ${ent.kind || ""} ${ent.domain || ""}`.toLowerCase()
        });
      }
    }

    const ponds = bundle.basemap && bundle.basemap.ponds && bundle.basemap.ponds.features;
    if (Array.isArray(ponds)) {
      const seenPond = new Set();
      ponds.forEach((f, idx) => {
        const p = f.properties || {};
        const name = p.name_de || p.name;
        if (!name || seenPond.has(name)) return;
        seenPond.add(name);
        const pid = p.id || `pond_${String(name).toLowerCase().replace(/[^a-z0-9äöüß]+/g, "_").replace(/^_|_$/g, "") || idx}`;
        searchIndex.push({
          type: "pond",
          id: String(pid),
          name: String(name),
          meta: p.cluster ? `${I.t("entity_pond")} (${p.cluster})` : I.t("entity_pond"),
          hay: `${name} ${p.cluster || ""} teich`.toLowerCase()
        });
      });
    }

    const watersheds = bundle.basemap && bundle.basemap.watershed && bundle.basemap.watershed.features;
    if (Array.isArray(watersheds)) {
      for (const f of watersheds) {
        const p = f.properties || {};
        const name = p.name_de || p.name;
        if (!name) continue;
        searchIndex.push({
          type: "watershed",
          id: String(p.id || name),
          name: String(name),
          meta: I.t("entity_watershed"),
          hay: `${name} ${p.basins_de || ""} wasserscheide`.toLowerCase()
        });
      }
    }

    const rivers = bundle.basemap && bundle.basemap.rivers && bundle.basemap.rivers.features;
    if (Array.isArray(rivers)) {
      for (const f of rivers) {
        const p = f.properties || {};
        const name = p.name_de || p.name;
        if (!name) continue;
        searchIndex.push({
          type: "river",
          id: String(p.id || name),
          name: String(name),
          meta: I.t("entity_river"),
          hay: `${name} ${p.basin || ""} ${p.floesse ? "flößerei" : ""} ${p.perlmuschel ? "perlmuschel" : ""}`.toLowerCase()
        });
      }
    }

    for (const lid of ["flora_fauna", "mining_hammers", "industry_mills", "wuestungen_sagen", "historical_events"]) {
      const arr = (bundle.point_layers && bundle.point_layers[lid]) || [];
      for (const r of arr) {
        const title = r.title_de || r.title || r.name || "";
        if (!title || !r.place_id) continue;
        const pl = bundle.places && bundle.places[r.place_id];
        const yr = r.year || r.year_start ? `${r.year || r.year_start} ` : "";
        searchIndex.push({
          type: "place",
          id: r.place_id,
          name: `${yr}${title}${pl ? ` (${pl.name})` : ""}`,
          meta: I.t(`pt_${lid}`),
          hay: `${yr}${title} ${r.title_en || ""} ${r.quote || ""} ${pl ? pl.name : ""}`.toLowerCase()
        });
      }
    }
  }

  function bindTopbarSearch() {
    const input = document.getElementById("atlas-search");
    const box = document.getElementById("search-results");
    let currentHits = [];

    const closeDrop = () => {
      box.hidden = true;
      input.setAttribute("aria-expanded", "false");
      searchFocusIdx = -1;
    };

    const selectHit = (hit) => {
      if (!hit) return;
      handleNavigateEntity({ type: hit.type, id: hit.id, zoomTo: true });
      input.value = "";
      closeDrop();
      input.blur();
    };

    const renderHits = (q) => {
      if (!q) {
        closeDrop();
        return;
      }
      currentHits = searchIndex
        .filter((item) => item.hay.includes(q))
        .sort((a, b) => Number(b.name.toLowerCase().startsWith(q)) - Number(a.name.toLowerCase().startsWith(q)))
        .slice(0, 14);
      searchFocusIdx = -1;

      if (!currentHits.length) {
        box.innerHTML = `<div class="search-item"><span class="search-item-meta">${esc(I.t("search_empty"))}</span></div>`;
      } else {
        box.innerHTML = currentHits.map((h, idx) => `
          <button type="button" class="search-item" role="option" data-hit-idx="${idx}">
            <span class="search-item-name">${esc(h.name)}</span>
            <span class="search-item-meta">${esc(h.meta)}</span>
          </button>
        `).join("");
        box.querySelectorAll("[data-hit-idx]").forEach((btn) => {
          btn.addEventListener("click", () => selectHit(currentHits[Number(btn.dataset.hitIdx)]));
        });
      }
      box.hidden = false;
      input.setAttribute("aria-expanded", "true");
    };

    input.addEventListener("input", () => renderHits(input.value.trim().toLowerCase()));
    input.addEventListener("focus", () => {
      const q = input.value.trim().toLowerCase();
      if (q) renderHits(q);
    });
    input.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") {
        closeDrop();
        input.blur();
        return;
      }
      if (!currentHits.length || box.hidden) return;
      if (ev.key === "ArrowDown") {
        ev.preventDefault();
        searchFocusIdx = (searchFocusIdx + 1) % currentHits.length;
        updateFocus();
      } else if (ev.key === "ArrowUp") {
        ev.preventDefault();
        searchFocusIdx = (searchFocusIdx - 1 + currentHits.length) % currentHits.length;
        updateFocus();
      } else if (ev.key === "Enter" && searchFocusIdx >= 0) {
        ev.preventDefault();
        selectHit(currentHits[searchFocusIdx]);
      }
    });

    function updateFocus() {
      box.querySelectorAll(".search-item").forEach((el, idx) => {
        el.classList.toggle("is-focused", idx === searchFocusIdx);
        if (idx === searchFocusIdx) el.scrollIntoView({ block: "nearest" });
      });
    }

    document.addEventListener("click", (ev) => {
      if (!document.getElementById("topbar-search").contains(ev.target)) closeDrop();
    });
  }

  function bindKeyboard() {
    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") {
        if (Prof.isActive()) {
          Prof.setActive(false);
          return;
        }
        if (Insp.getSelection()) {
          P.clearHighlight();
          if (Lyr.clearCorridorHighlight) Lyr.clearCorridorHighlight();
          Insp.close();
          state.entity = null;
          writeHash();
          return;
        }
        if (state.spotlight) {
          clearSpotlight(true);
        }
      } else if (ev.key === "/" && !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) {
        ev.preventDefault();
        document.getElementById("atlas-search").focus();
      }
    });
  }

  function syncTimelineVisibility() {
    const isTimelinePlate = Boolean(state.plate && /history_chronicle|settlement_toponymy|plate_8|plate_10/i.test(state.plate));
    const hasEvents = state.points.includes("historical_events");
    TL.setVisible(isTimelinePlate || hasEvents);
  }

  function applyPlate(plateId, pushHash = true) {
    const plates = Array.isArray(bundle.plates) ? bundle.plates : [];
    const pl = plates.find((x) => x.id === plateId);
    if (!pl) return;
    TL.stopPlay();
    TL.pinVisible(false);
    state.plate = pl.id;
    state.poly = normalizePolyMode(pl.polygon_mode || pl.polygon_layer);
    state.corridors = normalizeCorridors(Array.isArray(pl.corridors) ? pl.corridors : ["rivers"]);
    state.points = Array.isArray(pl.points) ? [...pl.points] : [];
    if (pl.show_contours != null) state.contours = Boolean(pl.show_contours);
    else if (pl.contours != null) state.contours = Boolean(pl.contours);
    if (pl.hillshade != null) state.hillshade = Boolean(pl.hillshade);
    syncAllViews(pushHash);
  }

  function syncAllViews(pushHash = true) {
    const activePlate = (bundle.plates || []).find((x) => x.id === state.plate) || null;
    P.setHillshade(state.hillshade);
    P.setContours(state.contours);
    P.setOverlayOpacity(state.opacity);
    P.setMode(state.poly);
    Lyr.setContext(state.poly, state.plate, activePlate ? activePlate.glyph_mode : null);
    Lyr.setCorridors(state.corridors);
    Lyr.setYearRange(state.yearMin, state.yearMax);
    Lyr.setStatusFilter(state.status);
    Lyr.setPointLayers(state.points);
    syncTimelineVisibility();
    syncStudioState();
    renderLegend();
    if (pushHash) writeHash();
  }

  function syncStudioState() {
    const plates = Array.isArray(bundle.plates) ? bundle.plates : [];
    document.querySelectorAll(".plate-btn").forEach((btn) => {
      const on = btn.dataset.plateId === state.plate;
      btn.classList.toggle("is-active", on);
      btn.setAttribute("aria-selected", String(on));
    });
    const noteEl = document.getElementById("plate-note");
    const activePlate = plates.find((p) => p.id === state.plate);
    const noteText = activePlate ? I.pick(activePlate, "note") : "";
    if (noteEl) {
      noteEl.textContent = noteText;
      noteEl.hidden = !noteText;
    }

    const hs = document.getElementById("chk-hillshade");
    if (hs) {
      hs.checked = state.hillshade;
      document.getElementById("row-hillshade").classList.toggle("is-active", state.hillshade);
    }
    const ct = document.getElementById("chk-contours");
    if (ct) {
      ct.checked = state.contours;
      document.getElementById("row-contours").classList.toggle("is-active", state.contours);
    }
    const opSlider = document.getElementById("poly-opacity");
    const opVal = document.getElementById("poly-opacity-val");
    if (opSlider) opSlider.value = String(state.opacity);
    if (opVal) opVal.textContent = `${state.opacity} %`;

    document.querySelectorAll("input[name='poly-mode']").forEach((inp) => {
      inp.checked = inp.value === state.poly;
      inp.closest(".mode-row").classList.toggle("is-active", inp.checked);
    });

    const corrSet = new Set(state.corridors);
    document.querySelectorAll("#corridor-list input[type='checkbox']").forEach((inp) => {
      inp.checked = corrSet.has(inp.value);
      inp.closest(".check-row").classList.toggle("is-active", inp.checked);
    });

    const ptSet = new Set(state.points);
    document.querySelectorAll("#point-layers-list input[type='checkbox']").forEach((inp) => {
      inp.checked = ptSet.has(inp.value);
      inp.closest(".check-row").classList.toggle("is-active", inp.checked);
    });

    updatePointCounts();
  }

  function updatePointCounts() {
    const stats = Lyr.getLayerStats();
    for (const [id, st] of Object.entries(stats)) {
      const el = document.querySelector(`[data-pt-count="${id}"]`);
      if (el) {
        el.textContent = st.mapped === st.total ? I.fmtInt(st.mapped) : `${I.fmtInt(st.mapped)}/${I.fmtInt(st.total)}`;
      }
    }
  }

  function renderLegend() {
    const titleEl = document.getElementById("legend-title");
    const bodyEl = document.getElementById("legend-body");
    const modeDef = S.ALL_POLYGON_MODES.find((m) => m.id === state.poly);
    titleEl.textContent = modeDef && state.poly !== "none" ? I.t(modeDef.i18n) : I.t("legend_default");

    const blocks = [];

    if (S.isBivariateMode(state.poly)) {
      blocks.push(buildBivariateLegendMatrix(state.poly));
    } else if (state.poly === "territories_1870") {
      blocks.push(swatchGroup([
        [S.TERRITORY_COLORS.gera.fill, "Gera (Unterland)"],
        [S.TERRITORY_COLORS.lichtenberg.fill, "Exklave Lichtenberg"],
        [S.TERRITORY_COLORS.reichenfels.fill, "Pflege Reichenfels"],
        [S.TERRITORY_COLORS.schleiz.fill, "Schleiz (Wisentaland)"],
        [S.TERRITORY_COLORS.lobenstein.fill, "Lobenstein-Ebersdorf"]
      ]));
    } else if (state.poly === "justizaemter_1870") {
      const jaFc = bundle.polygons && bundle.polygons.justizaemter_1870;
      if (jaFc && Array.isArray(jaFc.features) && jaFc.features.length) {
        blocks.push(swatchGroup(jaFc.features.map((f) => {
          const p = f.properties || {};
          const lbl = p.justizamt_1870 || p.name_de || p.name || p.id;
          return [S.justizamtStyle(lbl).fill, lbl];
        })));
      }
    } else if (state.poly === "geology_1870") {
      const gFc = bundle.polygons && bundle.polygons.geology_1870;
      if (gFc && Array.isArray(gFc.features) && gFc.features.length) {
        blocks.push(swatchGroup(gFc.features.map((f) => {
          const p = f.properties || {};
          const cat = S.geologyCategory(p);
          return [cat.color, I.pick(p, "name") || (I.getLang() === "en" ? cat.en : cat.de)];
        })));
      }
    } else if (state.poly === "forests_1870") {
      blocks.push(swatchGroup([
        ["#325e43", I.t("forest_conifer")],
        ["#6b884c", I.t("forest_pine")],
        ["#8ba364", I.t("forest_broadleaf")]
      ]));
    } else if (state.poly === "landuse_soil") {
      blocks.push(swatchGroup(S.LANDUSE_CATS.map((c) => [c.color, I.t(c.i18n)])));
    } else if (state.poly === "livestock_density") {
      blocks.push(rampGroup(S.SEQ_LIVESTOCK.colors, ["< 50", "90", "140", "200", "280+"]));
    } else if (state.poly === "toponym_layer") {
      blocks.push(swatchGroup(S.TOPONYM_CATS.map((c) => [c.color, I.t(c.i18n)])));
    } else if (state.poly === "dialect_zones_1870") {
      blocks.push(swatchGroup(S.DIALECT_CATS.map((c) => [c.color, I.getLang() === "en" ? c.en : c.de])));
    } else if (state.poly === "pop_density_1867") {
      blocks.push(rampGroup(S.SEQ_DENSITY.colors, ["< 40", "75", "130", "250", "500+"]));
    } else if (state.poly === "pop_growth_1647_1867") {
      blocks.push(rampGroup(S.DIV_GROWTH.colors, ["< 0 %", "+50 %", "+120 %", "+220 %", "+350 %"]));
    } else if (state.poly === "colonization_year") {
      blocks.push(rampGroup(S.SEQ_COLONIZATION.colors, ["< 1150", "1250", "1350", "1450", "1550+"]));
    } else if (state.poly === "none") {
      const pal = S.isDark() ? S.RELIEF_BANDS.dark : S.RELIEF_BANDS.light;
      blocks.push(`<div class="legend-subhead">${esc(I.t("legend_relief"))}</div>` + rampGroup(pal, ["< 300", "400", "500", "600", "700+"]));
    }

    /* Multivariate glyph keys */
    const glyphRows = [];
    if (Lyr.hasPopRings()) {
      glyphRows.push(`<div class="legend-row"><svg viewBox="0 0 18 18" width="14" height="14" aria-hidden="true"><circle cx="9" cy="9" r="6.5" fill="none" stroke="currentColor" stroke-width="1.4"/></svg><span>${esc(I.t("legend_pop_rings"))}</span></div>`);
    }
    if (Lyr.hasLivestockGlyphs()) {
      glyphRows.push(`<div class="legend-row">${S.livestockDonutSvg({ cattle: 50, sheep: 30, pigs: 20 }, 15)}<span>${esc(I.t("legend_livestock_glyph"))}</span></div>`);
      glyphRows.push(`<div class="legend-sub-key">` +
        [["cattle", I.t("ls_cattle")], ["sheep", I.t("ls_sheep")], ["pigs", I.t("ls_pigs")], ["horses", I.t("ls_horses")]].map(([k, lbl]) =>
          `<span class="legend-row"><span class="legend-swatch" style="background:${S.LIVESTOCK_COLORS[k]};width:8px;height:8px"></span><span>${esc(lbl)}</span></span>`
        ).join("") + `</div>`);
    }
    if (glyphRows.length) {
      blocks.push(`<div class="legend-group"><div class="legend-subhead">${esc(I.t("legend_glyphs"))}</div>${glyphRows.join("")}</div>`);
    }

    if (state.corridors.length) {
      const cRows = [];
      if (state.corridors.includes("rivers")) {
        cRows.push(`<div class="legend-row"><span class="legend-line" style="border-top-color:var(--water)"></span><span>${esc(I.t("entity_river"))}</span></div>`);
        if (state.plate === "hydrology_forests" || state.poly === "forests_1870") {
          cRows.push(`<div class="legend-row"><span class="legend-line" style="border-top-color:#8c5a2b;border-top-width:3px"></span><span>${esc(I.t("legend_floesse"))}</span></div>`);
          cRows.push(`<div class="legend-row"><span class="legend-line" style="border-top-color:#125c8f;border-top-width:3px"></span><span>${esc(I.t("legend_perlmuschel"))}</span></div>`);
        }
        if (state.plate === "nature_geology" || state.plate === "hydrology_forests" || state.plate === "overview" || state.poly === "geology_1870" || state.poly === "forests_1870" || state.poly === "territories_1870") {
          cRows.push(`<div class="legend-row"><span class="legend-line is-dashed" style="border-top-color:#7c4c34"></span><span>${esc(I.t("watershed_line"))}</span></div>`);
        }
      }
      if (state.corridors.includes("transport")) {
        cRows.push(`<div class="legend-row"><span class="legend-line is-dashed" style="border-top-color:var(--ink)"></span><span>${esc(I.t("rail_line"))}</span></div>`);
        cRows.push(`<div class="legend-row"><span class="legend-line" style="border-top-color:#7a4e32"></span><span>${esc(I.t("chaussee_line"))}</span></div>`);
      }
      if (state.corridors.includes("isoglosses")) {
        cRows.push(`<div class="legend-row"><span class="legend-line is-dashed" style="border-top-color:#8f3b3e"></span><span>${esc(I.t("corr_isoglosses"))}</span></div>`);
      }
      if (state.corridors.includes("parish_links")) {
        cRows.push(`<div class="legend-row"><span class="legend-line" style="border-top-color:#5b486b"></span><span>${esc(I.t("legend_parish_dom"))}</span></div>`);
        cRows.push(`<div class="legend-row"><span class="legend-line is-dashed" style="border-top-color:var(--gold)"></span><span>${esc(I.t("legend_parish_foreign"))}</span></div>`);
      }
      blocks.push(`<div class="legend-group"><div class="legend-subhead">${esc(I.t("legend_corridors"))}</div>${cRows.join("")}</div>`);
    }

    if (state.points.length) {
      const stats = Lyr.getLayerStats();
      const pRows = state.points.map((id) => {
        const st = stats[id] || { mapped: 0, total: 0 };
        const cnt = st.mapped === st.total ? I.fmtInt(st.mapped) : `${I.fmtInt(st.mapped)}/${I.fmtInt(st.total)}`;
        return `<div class="legend-row"><span class="layer-glyph">${S.pointGlyphSvg(id, 13)}</span><span>${esc(I.t(`pt_${id}`))}</span><span class="legend-row-val">${cnt}</span></div>`;
      }).join("");
      blocks.push(`<div class="legend-group"><div class="legend-subhead">${esc(I.t("legend_points"))}</div>${pRows}</div>`);
    }

    bodyEl.innerHTML = blocks.join("");

    if (S.isBivariateMode(state.poly)) {
      bindBivariateLegendInteractions(bodyEl, state.poly);
    }
    requestAnimationFrame(() => Lyr.updateGraticule());
  }

  /* Interactive 3x3 Bivariate Legend Matrix */
  function buildBivariateLegendMatrix(modeId) {
    const def = S.BIVARIATE_DEFS[modeId];
    const meta = bundle.analytics && bundle.analytics.bivariate_meta && bundle.analytics.bivariate_meta[modeId];
    const mat = S.BIV_MATRICES[def.palette] || S.BIV_MATRICES.terracotta_teal;
    const counts = P.getBivariateCounts(modeId);

    const xLabel = (meta && I.pick(meta, "x_label")) || (I.getLang() === "en" ? def.x_en : def.x_de);
    const yLabel = (meta && I.pick(meta, "y_label")) || (I.getLang() === "en" ? def.y_en : def.y_de);

    const cells = [];
    /* Top row = yBin 2, middle = yBin 1, bottom = yBin 0 */
    for (let y = 2; y >= 0; y -= 1) {
      for (let x = 0; x <= 2; x += 1) {
        const key = `${x}-${y}`;
        const col = mat[y][x];
        const cnt = counts[key] || 0;
        const darkText = (y === 2 || (x === 2 && y >= 1));
        cells.push(`
          <button type="button"
                  class="biv-cell${darkText ? " is-dark-cell" : ""}"
                  style="background:${col}"
                  data-biv-cell="${key}"
                  data-biv-count="${cnt}"
                  aria-label="${esc(xLabel)} ${x + 1}/3, ${esc(yLabel)} ${y + 1}/3: ${cnt} Fluren">${cnt}</button>
        `);
      }
    }

    return `
      <div class="biv-legend">
        <div class="biv-grid-wrap">
          <div class="biv-y-col">
            <span class="biv-y-bound">${esc(I.t("biv_high"))}</span>
            <span class="biv-y-axis">${esc(yLabel)} ↑</span>
            <span class="biv-y-bound">${esc(I.t("biv_low"))}</span>
          </div>
          <div class="biv-matrix" role="grid" aria-label="${esc(I.t(modeId))}">${cells.join("")}</div>
        </div>
        <div class="biv-x-axis">
          <div class="biv-x-bounds"><span>${esc(I.t("biv_low"))}</span><span>${esc(I.t("biv_high"))}</span></div>
          <div class="biv-x-title">${esc(xLabel)} →</div>
        </div>
        <div class="biv-cell-status" id="biv-cell-status">${esc(I.t("biv_hover_hint"))}</div>
      </div>
    `;
  }

  function bindBivariateLegendInteractions(root, modeId) {
    const statusEl = root.querySelector("#biv-cell-status");
    const def = S.BIVARIATE_DEFS[modeId];
    const meta = bundle.analytics && bundle.analytics.bivariate_meta && bundle.analytics.bivariate_meta[modeId];
    const xBins = (meta && (I.getLang() === "en" ? meta.x_bins_en : meta.x_bins_de)) || [I.t("biv_low"), I.t("biv_mid"), I.t("biv_high")];
    const yBins = (meta && (I.getLang() === "en" ? meta.y_bins_en : meta.y_bins_de)) || [I.t("biv_low"), I.t("biv_mid"), I.t("biv_high")];
    let lockedCell = null;

    const activate = (cellBtn) => {
      const key = cellBtn.dataset.bivCell;
      const [x, y] = key.split("-").map(Number);
      P.setBivariateFilter(key);
      root.querySelectorAll(".biv-cell").forEach((c) => c.classList.toggle("is-active", c.dataset.bivCell === key));
      if (statusEl) {
        statusEl.textContent = `${xBins[x] || x} × ${yBins[y] || y} (${cellBtn.dataset.bivCount} Fluren)`;
      }
    };

    const reset = () => {
      if (lockedCell) {
        const lockedBtn = root.querySelector(`[data-biv-cell="${lockedCell}"]`);
        if (lockedBtn) activate(lockedBtn);
        return;
      }
      P.setBivariateFilter(null);
      root.querySelectorAll(".biv-cell").forEach((c) => c.classList.remove("is-active"));
      if (statusEl) statusEl.textContent = I.t("biv_hover_hint");
    };

    root.querySelectorAll(".biv-cell").forEach((btn) => {
      btn.addEventListener("mouseenter", () => activate(btn));
      btn.addEventListener("focus", () => activate(btn));
      btn.addEventListener("mouseleave", reset);
      btn.addEventListener("blur", reset);
      btn.addEventListener("click", () => {
        const key = btn.dataset.bivCell;
        lockedCell = (lockedCell === key) ? null : key;
        if (lockedCell) activate(btn);
        else reset();
      });
    });
  }

  function swatchGroup(items) {
    return `<div class="legend-group">${items.map(([color, label]) => `<div class="legend-row"><span class="legend-swatch" style="background:${color}"></span><span>${esc(label)}</span></div>`).join("")}</div>`;
  }

  function rampGroup(colors, ticks) {
    return `
      <div class="legend-ramp">
        <div class="legend-ramp-bar">${colors.map((c) => `<span style="background:${c}"></span>`).join("")}</div>
        <div class="legend-ramp-ticks">${ticks.map((tk) => `<span>${esc(tk)}</span>`).join("")}</div>
      </div>
    `;
  }

  function readHash() {
    const raw = (location.hash || "").replace(/^#/, "");
    if (!raw) return { hasHash: false };
    return { hasHash: true, params: new URLSearchParams(raw) };
  }

  function applyParsedState(parsed) {
    const p = parsed.params;
    state.plate = null;
    state.hillshade = true;
    state.contours = false;
    state.opacity = 65;
    state.yearMin = 999;
    state.yearMax = 1870;
    state.status = "all";
    state.entity = null;
    state.dock = null;
    state.corr = null;

    if (p.get("plate")) applyPlate(p.get("plate"), false);
    if (p.has("hillshade")) state.hillshade = p.get("hillshade") !== "0";
    if (p.has("contours")) state.contours = p.get("contours") === "1";
    if (p.get("opacity")) state.opacity = Number(p.get("opacity")) || 65;
    if (p.get("poly")) state.poly = normalizePolyMode(p.get("poly"));
    if (p.has("corridors")) state.corridors = normalizeCorridors(p.get("corridors") ? p.get("corridors").split(",").filter(Boolean) : []);
    if (p.has("points")) state.points = p.get("points") ? p.get("points").split(",").filter(Boolean) : [];
    if (p.get("status")) state.status = p.get("status");
    if (p.get("year")) {
      const m = p.get("year").match(/^(\d+)-(\d+)$/);
      if (m) {
        state.yearMin = Number(m[1]);
        state.yearMax = Number(m[2]);
      }
    }

    TL.setRange(state.yearMin, state.yearMax, false);
    syncAllViews(false);

    if (p.get("corr")) {
      state.corr = p.get("corr");
      Dock.setCorrId(state.corr);
    }
    if (p.get("dock")) {
      state.dock = p.get("dock");
      Dock.open(state.dock);
    } else if (Dock.isOpen()) {
      Dock.close();
    }
    if (p.get("spotlight")) {
      activateSpotlight(p.get("spotlight"), false);
    } else {
      clearSpotlight(false);
    }
    if (p.get("place")) {
      handleNavigateEntity({ type: "place", id: p.get("place"), zoomTo: true });
    } else if (p.get("entity")) {
      const idx = p.get("entity").indexOf(":");
      if (idx > 0) {
        handleNavigateEntity({
          type: p.get("entity").slice(0, idx),
          id: p.get("entity").slice(idx + 1),
          zoomTo: true
        });
      }
    } else {
      P.clearHighlight();
      Insp.close();
    }
  }

  function writeHash() {
    const p = new URLSearchParams();
    if (state.plate) p.set("plate", state.plate);
    if (!state.hillshade) p.set("hillshade", "0");
    if (state.contours) p.set("contours", "1");
    if (state.opacity !== 65) p.set("opacity", String(state.opacity));
    p.set("poly", state.poly);
    p.set("corridors", state.corridors.join(","));
    p.set("points", state.points.join(","));
    if (state.status !== "all") p.set("status", state.status);
    if (state.yearMin > 999 || state.yearMax < 1870) p.set("year", `${state.yearMin}-${state.yearMax}`);
    if (state.entity) {
      if (state.entity.startsWith("place:")) p.set("place", state.entity.slice(6));
      else p.set("entity", state.entity);
    }
    if (state.spotlight) p.set("spotlight", state.spotlight);
    if (state.dock) p.set("dock", state.dock);
    if (state.corr && state.dock === "corr") p.set("corr", state.corr);
    const next = `#${p.toString()}`;
    if (location.hash !== next) {
      history.replaceState(null, "", next);
    }
  }

  function esc(s) {
    return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  document.addEventListener("DOMContentLoaded", bootstrap);
})();
