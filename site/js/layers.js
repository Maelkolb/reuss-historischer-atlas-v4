window.REUSS_LAYERS = (() => {
  const S = window.REUSS_SYMBOLOGY;
  const I = window.REUSS_I18N;

  let map = null;
  let bundle = null;
  let handlers = {};

  let corridorGroups = { rivers: null, watershed: null, transport: null, isoglosses: null, parish_links: null };
  let corridorHoverGroup = null;
  let corridorSelectedGroup = null;
  let corridorSpotlightGroup = null;
  let parishHighlightGroup = null;
  let multivariateGroup = null;
  let labelsGroup = null;
  let pointsGroup = null;
  let transectMarker = null;
  let activeCorridorIndex = { rivers: [], watershed: [], transport: [], isoglosses: [], ponds: [] };
  let activeSpotlightEntity = null;
  let selectedCorridor = null;

  let activeCorridors = new Set(["rivers"]);
  let activePointLayers = new Set(["elevation_peaks", "climate_stations"]);
  let activePolyMode = "territories_1870";
  let activePlateId = null;
  let activeGlyphMode = null;
  let yearRange = [999, 1870];
  let statusFilter = "all";
  let layerStats = {};

  function init(leafletMap, atlasBundle, cb) {
    map = leafletMap;
    bundle = atlasBundle;
    handlers = cb || {};

    corridorHoverGroup = L.layerGroup().addTo(map);
    corridorSelectedGroup = L.layerGroup().addTo(map);
    corridorSpotlightGroup = L.layerGroup().addTo(map);
    parishHighlightGroup = L.layerGroup().addTo(map);
    multivariateGroup = L.layerGroup().addTo(map);
    labelsGroup = L.layerGroup().addTo(map);
    pointsGroup = L.layerGroup().addTo(map);

    buildCorridors();
    buildCartographicLabels();
    renderMultivariateOverlays();

    map.on("zoomend", () => {
      buildCartographicLabels();
      renderMultivariateOverlays();
      renderPoints();
      updateDualScale();
      updateGraticule();
    });
    map.on("moveend", () => {
      buildCartographicLabels();
      updateDualScale();
      updateGraticule();
    });
    map.on("resize", () => {
      updateGraticule();
    });

    updateDualScale();
    updateGraticule();
  }

  /* Dynamic Engraved Copperplate Graticule Ticks aligned to Leaflet viewport */
  function updateGraticule() {
    if (!map) return;
    const topEl = document.getElementById("graticule-top");
    const botEl = document.getElementById("graticule-bottom");
    const leftEl = document.getElementById("graticule-left");
    const rightEl = document.getElementById("graticule-right");
    if (!topEl || !botEl || !leftEl || !rightEl) return;

    const bounds = map.getBounds();
    const zoom = map.getZoom();
    const stepDeg = zoom >= 12 ? (5 / 60) : (zoom >= 11 ? (10 / 60) : (15 / 60));

    const fmtDms = (deg, posHem, negHem) => {
      const hem = deg >= 0 ? posHem : negHem;
      const abs = Math.abs(deg);
      const d = Math.floor(abs + 1e-6);
      const m = Math.round((abs - d) * 60);
      const dd = m === 60 ? d + 1 : d;
      const mm = m === 60 ? 0 : m;
      return `${dd}°${String(mm).padStart(2, "0")}' ${hem}`;
    };

    const hostRect = document.getElementById("copperplate-frame")?.getBoundingClientRect();
    const topOffset = hostRect ? hostRect.top : 44;

    const stage = document.getElementById("atlas-stage");
    const studioVisible = window.innerWidth > 960 && stage && !stage.classList.contains("is-studio-collapsed");
    const inspectorVisible = window.innerWidth > 960 && stage && stage.classList.contains("is-inspector-open");
    const minLeftX = studioVisible ? 316 : 72;
    const maxRightX = inspectorVisible ? (map.getSize().x - 436) : (map.getSize().x - 72);
    const hudBr = document.getElementById("map-hud-br")?.getBoundingClientRect();
    const tlEl = document.getElementById("timeline-bar");
    const tlRect = (tlEl && !tlEl.hidden) ? tlEl.getBoundingClientRect() : null;

    const lonStart = Math.ceil(bounds.getWest() / stepDeg) * stepDeg;
    const lonEnd = Math.floor(bounds.getEast() / stepDeg) * stepDeg;
    const hTicksTop = [];
    const hTicksBot = [];
    for (let lon = lonStart; lon <= lonEnd + 1e-6; lon += stepDeg) {
      const pt = map.latLngToContainerPoint([bounds.getNorth(), lon]);
      if (pt.x >= minLeftX && pt.x <= maxRightX) {
        hTicksTop.push(`<span class="grat-tick-h" style="left:${(pt.x - 8).toFixed(1)}px"><span class="grat-tick-mark-h"></span><span class="grat-tick-lbl">${fmtDms(lon, "E", "W")}</span></span>`);
      }
      const inTl = Boolean(tlRect && pt.x >= tlRect.left - 18 && pt.x <= tlRect.right + 18);
      if (pt.x >= 260 && pt.x <= map.getSize().x - 300 && !inTl) {
        hTicksBot.push(`<span class="grat-tick-h" style="left:${(pt.x - 8).toFixed(1)}px"><span class="grat-tick-mark-h"></span><span class="grat-tick-lbl">${fmtDms(lon, "E", "W")}</span></span>`);
      }
    }
    topEl.innerHTML = hTicksTop.join("");
    botEl.innerHTML = hTicksBot.join("");

    const latStart = Math.ceil(bounds.getSouth() / stepDeg) * stepDeg;
    const latEnd = Math.floor(bounds.getNorth() / stepDeg) * stepDeg;
    const vTicksLeft = [];
    const vTicksRight = [];
    const frameH = hostRect ? hostRect.height : (map.getSize().y - 44);
    const rightLimitY = hudBr && hudBr.height > 0 ? (hudBr.top - topOffset - 18) : (frameH - 220);
    for (let lat = latStart; lat <= latEnd + 1e-6; lat += stepDeg) {
      const pt = map.latLngToContainerPoint([lat, bounds.getWest()]);
      const yInFrame = pt.y - topOffset - 8;
      if (yInFrame < 36 || yInFrame > frameH - 70) continue;
      const html = `<span class="grat-tick-v" style="top:${yInFrame.toFixed(1)}px"><span class="grat-tick-mark-v"></span><span class="grat-tick-lbl">${fmtDms(lat, "N", "S")}</span></span>`;
      if (!studioVisible) vTicksLeft.push(html);
      if (!inspectorVisible && yInFrame < rightLimitY) vTicksRight.push(html);
    }
    leftEl.innerHTML = vTicksLeft.join("");
    rightEl.innerHTML = vTicksRight.join("");
  }

  function isFloesse(p) {
    const v = p && (p.floesse ?? p.floesse_timber ?? p.timber_floating);
    if (v === true) return true;
    const s = String(v || "").toLowerCase().trim();
    return Boolean(s && s !== "none" && s !== "false" && s !== "0" && s !== "nein");
  }

  function isPearl(p) {
    const v = p && (p.perlmuschel ?? p.pearl_mussel);
    if (v === true) return true;
    const s = String(v || "").toLowerCase().trim();
    return Boolean(s && s !== "none" && s !== "false" && s !== "0" && s !== "nein");
  }

  function pondKey(p, idx) {
    if (p && p.id) return String(p.id);
    const nm = String((p && p.name) || `pond_${idx}`).toLowerCase().replace(/[^a-z0-9äöüß]+/g, "_").replace(/^_|_$/g, "");
    return `pond_${nm || idx}`;
  }

  function showCorridorHalo(feature, color, baseWeight) {
    if (!corridorHoverGroup || !feature) return;
    corridorHoverGroup.clearLayers();
    const g = feature.geometry;
    if (!g) return;
    const isPoly = g.type === "Polygon" || g.type === "MultiPolygon";
    L.geoJSON(feature, {
      pane: "pane-corridors",
      interactive: false,
      style: isPoly ? {
        color,
        weight: 3.5,
        opacity: 0.72,
        fillColor: color,
        fillOpacity: 0.35
      } : {
        color,
        weight: baseWeight + 4.5,
        opacity: 0.38,
        lineCap: "round",
        lineJoin: "round"
      }
    }).addTo(corridorHoverGroup);
    if (map && map.getContainer()) map.getContainer().classList.add("has-pointer-hover");
  }

  function clearCorridorHalo() {
    if (corridorHoverGroup) corridorHoverGroup.clearLayers();
    if (map && map.getContainer()) map.getContainer().classList.remove("has-pointer-hover");
  }

  function highlightCorridor(feature, type = "river") {
    selectedCorridor = feature ? { feature, type } : null;
    if (!corridorSelectedGroup) return;
    corridorSelectedGroup.clearLayers();
    if (!feature) return;
    const dark = S.isDark();
    const color = type === "watershed"
      ? (dark ? "#d8a372" : "#7c4c34")
      : (type === "isogloss" ? (dark ? "#e0958d" : "#8f3b3e") : (dark ? "#8bc4f2" : "#1a5382"));
    const isPoly = feature.geometry && (feature.geometry.type === "Polygon" || feature.geometry.type === "MultiPolygon");
    L.geoJSON(feature, {
      pane: "pane-highlight",
      interactive: false,
      style: isPoly ? {
        color,
        weight: 2.6,
        opacity: 1,
        fillColor: color,
        fillOpacity: 0.42
      } : {
        color,
        weight: 6.2,
        opacity: 0.44,
        lineCap: "round",
        lineJoin: "round"
      }
    }).addTo(corridorSelectedGroup);
    if (!isPoly) {
      L.geoJSON(feature, {
        pane: "pane-highlight",
        interactive: false,
        style: {
          color: dark ? "#e3f2ff" : "#123c60",
          weight: 2.4,
          opacity: 0.96,
          lineCap: "round",
          lineJoin: "round"
        }
      }).addTo(corridorSelectedGroup);
    }
  }

  function clearCorridorHighlight() {
    selectedCorridor = null;
    if (corridorSelectedGroup) corridorSelectedGroup.clearLayers();
  }

  function findCorridorFeature(type, id) {
    const list = type === "pond" ? activeCorridorIndex.ponds
      : type === "river" ? activeCorridorIndex.rivers
      : type === "watershed" ? activeCorridorIndex.watershed
      : type === "transport" ? activeCorridorIndex.transport
      : type === "isogloss" ? activeCorridorIndex.isoglosses
      : [];
    const needle = String(id || "").toLowerCase().trim();
    const exact = list.find((it) => String(it.id).toLowerCase() === needle || String(it.label).toLowerCase() === needle);
    if (exact) return exact.feature;
    const partial = list.find((it) => String(it.label).toLowerCase().includes(needle) || String(it.id).toLowerCase().includes(needle));
    return partial ? partial.feature : null;
  }

  function setSpotlight(entityRec) {
    activeSpotlightEntity = entityRec || null;
    if (!corridorSpotlightGroup) return;
    corridorSpotlightGroup.clearLayers();
    if (!entityRec) return;

    const dark = S.isDark();
    const glowCol = dark ? "#e5a66c" : "#9e3f28";
    const riverSet = new Set((entityRec.river_ids || []).map((x) => String(x).toLowerCase()));
    const pondSet = new Set((entityRec.pond_ids || []).map((x) => String(x).toLowerCase()));

    if (riverSet.size) {
      for (const item of activeCorridorIndex.rivers) {
        if (!riverSet.has(String(item.id).toLowerCase()) && !riverSet.has(String(item.label).toLowerCase())) continue;
        L.geoJSON(item.feature, {
          pane: "pane-spotlight",
          interactive: false,
          style: { color: glowCol, weight: 6.5, opacity: 0.42, lineCap: "round", lineJoin: "round" }
        }).addTo(corridorSpotlightGroup);
        L.geoJSON(item.feature, {
          pane: "pane-spotlight",
          interactive: false,
          style: { color: dark ? "#f5d7b0" : "#742614", weight: 2.3, opacity: 0.96, lineCap: "round", lineJoin: "round" }
        }).addTo(corridorSpotlightGroup);
      }
    }
    if (pondSet.size) {
      for (const item of activeCorridorIndex.ponds) {
        if (!pondSet.has(String(item.id).toLowerCase()) && !pondSet.has(String(item.label).toLowerCase())) continue;
        L.geoJSON(item.feature, {
          pane: "pane-spotlight",
          interactive: false,
          style: { color: dark ? "#f5d7b0" : "#742614", weight: 2.4, opacity: 1, fillColor: glowCol, fillOpacity: 0.55 }
        }).addTo(corridorSpotlightGroup);
      }
    }
  }

  function buildCorridors() {
    Object.values(corridorGroups).forEach((g) => {
      if (g && map.hasLayer(g)) map.removeLayer(g);
    });
    activeCorridorIndex = { rivers: [], watershed: [], transport: [], isoglosses: [], ponds: [] };
    clearCorridorHalo();

    const dark = S.isDark();
    const waterColor = dark ? "#7eb0db" : "#1e4b73";
    const waterWash = dark ? "#53799b" : "#4d789d";
    const floesseColor = dark ? "#c2a06c" : "#8c5a2b";
    const pearlColor = dark ? "#9ed0f5" : "#125c8f";
    const haloWater = dark ? "#7eb0db" : "#1e4b73";

    const riversGrp = L.layerGroup();
    const bm = bundle.basemap || {};

    if (bm.ponds && Array.isArray(bm.ponds.features)) {
      bm.ponds.features.forEach((f, idx) => {
        const p = f.properties || {};
        const pid = pondKey(p, idx);
        const name = I.pick(p, "name") || p.name || "Teich";
        const cluster = p.cluster ? String(p.cluster) : "";
        const areaHa = p.area_ha != null ? `${I.fmtDec(p.area_ha, 1)} ha` : "";
        activeCorridorIndex.ponds.push({ id: pid, label: name, feature: f });

        const polyLayer = L.geoJSON(f, {
          pane: "pane-corridors",
          className: "pond-poly",
          style: {
            fillColor: waterColor,
            fillOpacity: dark ? 0.62 : 0.54,
            color: waterColor,
            weight: 1.0,
            opacity: 0.92
          }
        });
        polyLayer.eachLayer((lyr) => {
          const metaParts = [cluster, areaHa].filter(Boolean);
          bindHover(
            lyr,
            `<div class="hc-title">${esc(name)}</div>` +
            (metaParts.length ? `<div class="hc-accent">${esc(metaParts.join(", "))}</div>` : "") +
            (p.parent_place_name ? `<div class="hc-line">${esc(p.parent_place_name)}</div>` : ""),
            () => showCorridorHalo(f, haloWater, 2),
            clearCorridorHalo
          );
          lyr.on("click", (ev) => {
            if (handlers.isProfiling && handlers.isProfiling()) return;
            L.DomEvent.stopPropagation(ev);
            if (handlers.onMapFeatureClick) {
              handlers.onMapFeatureClick(ev.latlng, { type: "pond", id: pid, label: name, feature: f });
            }
          });
        });
        polyLayer.addTo(riversGrp);
      });
    }

    if (bm.rivers && Array.isArray(bm.rivers.features)) {
      /* Under-casing strictly for verified Flößerei and Flußperlmuschel stretches */
      const specialReaches = bm.rivers.features.filter((f) => {
        const p = f.properties || {};
        return isFloesse(p) || isPearl(p);
      });
      if (specialReaches.length) {
        L.geoJSON({ type: "FeatureCollection", features: specialReaches }, {
          pane: "pane-corridors",
          interactive: false,
          style: (f) => {
            const p = f.properties || {};
            const pearl = isPearl(p);
            return {
              color: pearl ? pearlColor : floesseColor,
              weight: pearl ? 5.6 : 4.6,
              opacity: dark ? 0.36 : 0.32,
              lineCap: "round"
            };
          }
        }).addTo(riversGrp);
      }

      /* Sort so minor brooks draw first and rank-1 main rivers (Saale, Weiße Elster) always draw LAST on top */
      const sortedRivers = [...bm.rivers.features].sort((a, b) => {
        const ra = Number((a.properties && (a.properties.rank || a.properties.order)) || 2);
        const rb = Number((b.properties && (b.properties.rank || b.properties.order)) || 2);
        if (rb !== ra) return rb - ra;
        const la = Number((a.properties && a.properties.length_km) || 0);
        const lb = Number((b.properties && b.properties.length_km) || 0);
        return la - lb;
      });
      sortedRivers.forEach((f) => {
        const p = f.properties || {};
        const rid = String(p.id || p.name || "");
        const name = I.pick(p, "name") || p.name || "Gewässer";
        const rank = Number(p.rank || p.order || 2);
        const fl = isFloesse(p);
        const pm = isPearl(p);
        const baseW = rank === 1 ? 2.6 : (fl || pm ? 2.1 : 1.4);
        activeCorridorIndex.rivers.push({ id: rid, label: name, feature: f });

        /* Visible engraved watercourse line */
        L.geoJSON(f, {
          pane: "pane-corridors",
          interactive: false,
          style: {
            color: pm ? pearlColor : (rank === 1 ? waterColor : waterWash),
            weight: baseW,
            opacity: rank === 1 ? 0.96 : 0.88,
            dashArray: fl && rank > 1 ? "7 3" : null,
            lineCap: "round",
            lineJoin: "round"
          }
        }).addTo(riversGrp);

        /* Wide invisible 16 px hit-target buffer for effortless clicking */
        const hitLayer = L.geoJSON(f, {
          pane: "pane-corridor-hits",
          className: "corridor-hit-target",
          style: {
            color: waterColor,
            weight: 16,
            opacity: 0.001,
            lineCap: "round",
            lineJoin: "round"
          }
        });
        const tags = [];
        if (fl) tags.push(I.t("fact_floesse"));
        if (pm) tags.push(I.t("fact_perlmuschel"));
        const m = p.mills_along ?? p.mills;
        if (m) tags.push(`${m} ${I.t("fact_mills")}`);
        if (p.quote_count) tags.push(`${p.quote_count} Belege`);
        hitLayer.eachLayer((lyr) => {
          bindHover(
            lyr,
            `<div class="hc-title">${esc(name)}</div>` +
            (p.basin ? `<div class="hc-line">${esc(p.basin)}</div>` : "") +
            (tags.length ? `<div class="hc-accent">${esc(tags.join(", "))}</div>` : ""),
            () => showCorridorHalo(f, pm ? pearlColor : haloWater, baseW),
            clearCorridorHalo
          );
          lyr.on("click", (ev) => {
            if (handlers.isProfiling && handlers.isProfiling()) return;
            L.DomEvent.stopPropagation(ev);
            if (handlers.onMapFeatureClick) {
              handlers.onMapFeatureClick(ev.latlng, { type: "river", id: rid, label: name, feature: f });
            }
          });
        });
        hitLayer.addTo(riversGrp);
      });
    }

    const watershedGrp = L.layerGroup();
    if (bm.watershed && Array.isArray(bm.watershed.features)) {
      const wsCol = dark ? "#c99f77" : "#7c4c34";
      bm.watershed.features.forEach((f) => {
        const p = f.properties || {};
        const wid = String(p.id || p.name_de || p.name || "");
        const name = I.pick(p, "name") || p.name || I.t("watershed_line");
        activeCorridorIndex.watershed.push({ id: wid, label: name, feature: f });

        L.geoJSON(f, {
          pane: "pane-corridors",
          interactive: false,
          style: { color: wsCol, weight: 1.85, opacity: 0.90, dashArray: "7 5 2 5" }
        }).addTo(watershedGrp);

        const hitLayer = L.geoJSON(f, {
          pane: "pane-corridor-hits",
          className: "corridor-hit-target",
          style: { color: wsCol, weight: 16, opacity: 0.001, lineCap: "round" }
        });
        const basins = I.pick(p, "basins") || p.basins_de || "";
        hitLayer.eachLayer((lyr) => {
          bindHover(
            lyr,
            `<div class="hc-title">${esc(name)}</div>${basins ? `<div class="hc-accent">${esc(basins)}</div>` : ""}`,
            () => showCorridorHalo(f, wsCol, 2.0),
            clearCorridorHalo
          );
          lyr.on("click", (ev) => {
            if (handlers.isProfiling && handlers.isProfiling()) return;
            L.DomEvent.stopPropagation(ev);
            if (handlers.onMapFeatureClick) {
              handlers.onMapFeatureClick(ev.latlng, { type: "watershed", id: wid, label: name, feature: f });
            }
          });
        });
        hitLayer.addTo(watershedGrp);
      });
    }

    const transportGrp = L.layerGroup();
    if (bm.transport_1870 && Array.isArray(bm.transport_1870.features)) {
      bm.transport_1870.features.forEach((f) => {
        const p = f.properties || {};
        const tid = String(p.id || p.name || "");
        const name = I.pick(p, "name") || p.name || "Verkehrsweg";
        const kind = String(p.kind || p.type || p.mode || "").toLowerCase();
        const isRail = kind.includes("rail") || kind.includes("bahn");
        const col = isRail ? (dark ? "#e8e1d0" : "#211e19") : (dark ? "#c4966e" : "#7a4e32");
        const baseW = isRail ? 2.4 : 1.7;
        activeCorridorIndex.transport.push({ id: tid, label: name, feature: f });

        L.geoJSON(f, {
          pane: "pane-corridors",
          interactive: false,
          style: { color: col, weight: baseW, opacity: 0.9, dashArray: isRail ? "8 4" : null }
        }).addTo(transportGrp);

        const hitLayer = L.geoJSON(f, {
          pane: "pane-corridor-hits",
          className: "corridor-hit-target",
          style: { color: col, weight: 16, opacity: 0.001, lineCap: "round" }
        });
        const yr = p.year || p.opened_year ? ` (${p.year || p.opened_year})` : "";
        hitLayer.eachLayer((lyr) => {
          bindHover(
            lyr,
            `<div class="hc-title">${esc(name + yr)}</div>`,
            () => showCorridorHalo(f, col, baseW),
            clearCorridorHalo
          );
          lyr.on("click", (ev) => {
            if (handlers.isProfiling && handlers.isProfiling()) return;
            L.DomEvent.stopPropagation(ev);
            if (handlers.onMapFeatureClick) {
              handlers.onMapFeatureClick(ev.latlng, { type: "transport", id: tid, label: name, feature: f });
            }
          });
        });
        hitLayer.addTo(transportGrp);
      });
    }

    const isoglossGrp = L.layerGroup();
    if (bm.dialect_isoglosses && Array.isArray(bm.dialect_isoglosses.features)) {
      const isoCol = dark ? "#d88a82" : "#8f3b3e";
      bm.dialect_isoglosses.features.forEach((f) => {
        const p = f.properties || {};
        const iid = String(p.id || p.name || "");
        const name = I.pick(p, "name") || p.name || I.t("entity_isogloss");
        activeCorridorIndex.isoglosses.push({ id: iid, label: name, feature: f });

        L.geoJSON(f, {
          pane: "pane-corridors",
          interactive: false,
          style: { color: isoCol, weight: 2.0, opacity: 0.92, dashArray: "5 4" }
        }).addTo(isoglossGrp);

        const hitLayer = L.geoJSON(f, {
          pane: "pane-corridor-hits",
          className: "corridor-hit-target",
          style: { color: isoCol, weight: 16, opacity: 0.001, lineCap: "round" }
        });
        hitLayer.eachLayer((lyr) => {
          bindHover(
            lyr,
            `<div class="hc-title">${esc(name)}</div>`,
            () => showCorridorHalo(f, isoCol, 2.0),
            clearCorridorHalo
          );
          lyr.on("click", (ev) => {
            if (handlers.isProfiling && handlers.isProfiling()) return;
            L.DomEvent.stopPropagation(ev);
            if (handlers.onMapFeatureClick) {
              handlers.onMapFeatureClick(ev.latlng, { type: "isogloss", id: iid, label: name, feature: f });
            }
          });
        });
        hitLayer.addTo(isoglossGrp);
      });
    }

    /* 1870 Parish-to-Filial spatial network lines */
    const parishGrp = L.layerGroup();
    if (bm.parish_links && Array.isArray(bm.parish_links.features)) {
      for (const f of bm.parish_links.features) {
        const p = f.properties || {};
        const coords = f.geometry && f.geometry.coordinates;
        if (!Array.isArray(coords) || coords.length < 2) continue;
        const a = [coords[0][1], coords[0][0]];
        const b = [coords[coords.length - 1][1], coords[coords.length - 1][0]];
        const curved = curvedArc(a, b, 0.14);
        const cross = Boolean(p.cross_border);
        const line = L.polyline(curved, {
          pane: "pane-parish-links",
          color: cross ? (dark ? "#d7b76e" : "#8c6d2c") : (dark ? "#b6a9c4" : "#5b486b"),
          weight: cross ? 1.85 : 1.35,
          opacity: cross ? 0.92 : 0.80,
          dashArray: cross ? "4 3" : null
        });
        const distTxt = p.dist_km != null ? `${I.fmtDec(p.dist_km, 1)} km` : "";
        const filialName = p.filial_name || (p.filial_id && bundle.places && bundle.places[p.filial_id] && bundle.places[p.filial_id].name) || p.filial_id || "";
        const motherName = p.parochie || p.mother_name || "";
        bindHover(line,
          `<div class="hc-title">${esc(I.t("fact_parochie"))}: ${esc(motherName)}</div>` +
          `<div class="hc-accent">${esc(filialName)} → ${esc(motherName)}${distTxt ? ` (${distTxt})` : ""}</div>` +
          (cross ? `<div class="hc-line">${esc(I.t("legend_parish_foreign"))}</div>` : "")
        );
        line.on("click", (ev) => {
          if (handlers.isProfiling && handlers.isProfiling()) return;
          L.DomEvent.stopPropagation(ev);
          if (handlers.onMapFeatureClick && motherName) {
            handlers.onMapFeatureClick(ev.latlng, { type: "parochie", id: motherName, label: motherName });
          }
        });
        line.addTo(parishGrp);
      }
    }

    corridorGroups = {
      rivers: riversGrp,
      watershed: watershedGrp,
      transport: transportGrp,
      isoglosses: isoglossGrp,
      parish_links: parishGrp
    };
    syncCorridors();
  }

  function curvedArc(a, b, bend = 0.14) {
    const dLat = b[0] - a[0];
    const dLon = b[1] - a[1];
    const midLat = (a[0] + b[0]) / 2 - dLon * bend;
    const midLon = (a[1] + b[1]) / 2 + dLat * bend * 1.4;
    const out = [];
    const steps = 10;
    for (let i = 0; i <= steps; i += 1) {
      const t = i / steps;
      const omt = 1 - t;
      out.push([
        omt * omt * a[0] + 2 * omt * t * midLat + t * t * b[0],
        omt * omt * a[1] + 2 * omt * t * midLon + t * t * b[1]
      ]);
    }
    return out;
  }

  function highlightParishNetwork(parochieName) {
    if (!parishHighlightGroup) return;
    parishHighlightGroup.clearLayers();
    if (!parochieName || !bundle || !bundle.basemap || !bundle.basemap.parish_links) return;
    const needle = String(parochieName).toLowerCase().trim();
    const dark = S.isDark();
    const feats = (bundle.basemap.parish_links.features || []).filter((f) => {
      const p = f.properties || {};
      return String(p.parochie || "").toLowerCase().trim() === needle;
    });
    for (const f of feats) {
      const coords = f.geometry && f.geometry.coordinates;
      if (!Array.isArray(coords) || coords.length < 2) continue;
      const a = [coords[0][1], coords[0][0]];
      const b = [coords[coords.length - 1][1], coords[coords.length - 1][0]];
      const cross = Boolean(f.properties && f.properties.cross_border);
      L.polyline(curvedArc(a, b, 0.14), {
        pane: "pane-highlight",
        interactive: false,
        color: cross ? (dark ? "#e8c87a" : "#8c6d2c") : (dark ? "#d8a372" : "#743d25"),
        weight: 2.2,
        opacity: 0.95,
        dashArray: cross ? "5 3" : null
      }).addTo(parishHighlightGroup);
    }
  }

  function clearParishHighlight() {
    if (parishHighlightGroup) parishHighlightGroup.clearLayers();
  }

  function syncCorridors() {
    const showWatershed = activeCorridors.has("watershed") || (activeCorridors.has("rivers") && (
      activePlateId === "nature_geology" ||
      activePlateId === "hydrology_forests" ||
      activePlateId === "overview" ||
      activePolyMode === "geology_1870" ||
      activePolyMode === "forests_1870" ||
      activePolyMode === "territories_1870"
    ));
    for (const [id, grp] of Object.entries(corridorGroups)) {
      if (!grp) continue;
      const on = id === "watershed" ? showWatershed : activeCorridors.has(id);
      if (on) {
        if (!map.hasLayer(grp)) grp.addTo(map);
      } else if (map.hasLayer(grp)) {
        map.removeLayer(grp);
      }
    }
  }

  function setCorridors(list) {
    activeCorridors = new Set(list || []);
    syncCorridors();
    buildCartographicLabels();
  }

  function toggleCorridor(id, enabled) {
    if (enabled) activeCorridors.add(id);
    else activeCorridors.delete(id);
    syncCorridors();
    buildCartographicLabels();
  }

  function setContext(polyMode, plateId, glyphMode = null) {
    activePolyMode = polyMode || "territories_1870";
    activePlateId = plateId || null;
    activeGlyphMode = glyphMode || null;
    syncCorridors();
    renderMultivariateOverlays();
  }

  /* Proportional Multivariate Glyphs:
     - Tafel VII / pop_growth_1647_1867: proportional 1867 population circles (sized by sqrt(pop))
     - Tafel IV / livestock_density / biv_pop_livestock: mini SVG livestock composition donut glyphs */
  function renderMultivariateOverlays() {
    if (!multivariateGroup || !bundle || !map) return;
    multivariateGroup.clearLayers();

    const dark = S.isDark();
    const showPopRings = hasPopRings();
    const showLivestock = hasLivestockGlyphs();

    const places = Object.values(bundle.places || {}).filter((pl) => pl.lat != null && pl.lon != null);

    if (showPopRings) {
      const sorted = places
        .map((pl) => ({ pl, pop: Number((pl.pop_series && pl.pop_series["1867"]) || pl.inhabitants_1867 || 0) }))
        .filter((d) => d.pop >= 120)
        .sort((a, b) => b.pop - a.pop);

      const zoom = map.getZoom();
      const limit = zoom >= 11 ? sorted.length : 55;
      for (const { pl, pop } of sorted.slice(0, limit)) {
        const radius = Math.max(4, Math.min(28, Math.sqrt(pop) * 0.21));
        const ring = L.circleMarker([pl.lat, pl.lon], {
          pane: "pane-multivariate",
          radius,
          color: dark ? "#f0e7d4" : "#221f1a",
          weight: pop >= 2000 ? 1.85 : 1.3,
          opacity: 0.9,
          fillColor: dark ? "#f0e7d4" : "#221f1a",
          fillOpacity: 0.11
        });
        const growth = pl.pop_growth_pct != null ? ` | ${I.fmtPct(pl.pop_growth_pct)}` : "";
        bindHover(ring,
          `<div class="hc-title">${esc(pl.name)}</div>` +
          `<div class="hc-accent">${I.fmtInt(pop)} ${esc(I.t("units_inhabitants"))} (1867)${esc(growth)}</div>`
        );
        ring.on("click", (ev) => {
          if (handlers.isProfiling && handlers.isProfiling()) return;
          L.DomEvent.stopPropagation(ev);
          if (handlers.onMapFeatureClick) {
            handlers.onMapFeatureClick(ev.latlng, { type: "place", id: pl.id, label: pl.name });
          }
        });
        ring.addTo(multivariateGroup);
      }
    }

    if (showLivestock) {
      const flurFc = bundle.polygons && bundle.polygons.fluren_1870;
      const flurByPid = new Map();
      if (flurFc && Array.isArray(flurFc.features)) {
        for (const f of flurFc.features) {
          const pid = f.properties && (f.properties.place_id || f.properties.id);
          if (pid) flurByPid.set(String(pid), f.properties);
        }
      }

      const candidates = places.map((pl) => {
        const fp = flurByPid.get(String(pl.id)) || {};
        const lb = pl.livestock_breakdown || (pl.landuse && pl.landuse.livestock) || {};
        const counts = {
          cattle: Number(lb.cattle ?? fp.livestock_cattle ?? 0),
          sheep: Number(lb.sheep ?? fp.livestock_sheep ?? 0),
          pigs: Number(lb.pigs ?? fp.livestock_pigs ?? 0),
          horses: Number(lb.horses ?? fp.livestock_horses ?? 0),
          goats: Number(lb.goats ?? fp.livestock_goats ?? 0)
        };
        const total = counts.cattle + counts.sheep + counts.pigs + counts.horses + counts.goats;
        return { pl, counts, total, per100: fp.livestock_per_100 ?? pl.livestock_per_100 ?? null };
      }).filter((d) => d.total >= 80).sort((a, b) => b.total - a.total);

      const placed = [];
      const minGapPx = map.getZoom() >= 11 ? 26 : 36;
      for (const item of candidates) {
        const pt = map.latLngToContainerPoint([item.pl.lat, item.pl.lon]);
        if (placed.some((q) => Math.hypot(q.x - pt.x, q.y - pt.y) < minGapPx)) continue;
        placed.push(pt);
        const sz = Math.round(Math.max(16, Math.min(26, 13 + Math.sqrt(item.total) * 0.28)));
        const svg = S.livestockDonutSvg(item.counts, sz);
        if (!svg) continue;
        const m = L.marker([item.pl.lat, item.pl.lon], {
          pane: "pane-multivariate",
          icon: L.divIcon({
            className: "point-marker-wrap",
            html: svg,
            iconSize: [sz, sz],
            iconAnchor: [Math.round(sz / 2), Math.round(sz / 2)]
          })
        });
        bindHover(m,
          `<div class="hc-title">${esc(item.pl.name)}</div>` +
          `<div class="hc-accent">${I.fmtInt(item.total)} ${esc(I.t("livestock_bar_title"))}${item.per100 != null ? ` (${I.fmtInt(item.per100)} / 100 Einw.)` : ""}</div>` +
          `<div class="hc-line">${esc(I.t("ls_cattle"))}: ${I.fmtInt(item.counts.cattle)}, ${esc(I.t("ls_sheep"))}: ${I.fmtInt(item.counts.sheep)}, ${esc(I.t("ls_pigs"))}: ${I.fmtInt(item.counts.pigs)}</div>`
        );
        m.on("click", (ev) => {
          if (handlers.isProfiling && handlers.isProfiling()) return;
          L.DomEvent.stopPropagation(ev);
          if (handlers.onMapFeatureClick) {
            handlers.onMapFeatureClick(ev.latlng, { type: "place", id: item.pl.id, label: item.pl.name });
          }
        });
        m.addTo(multivariateGroup);
      }
    }
  }

  function hasPopRings() {
    return activeGlyphMode === "pop_circles" || activePolyMode === "pop_growth_1647_1867" || (activePlateId && /demography_growth|plate_7/i.test(activePlateId));
  }

  function hasLivestockGlyphs() {
    return activeGlyphMode === "livestock" || activePolyMode === "livestock_density" || activePolyMode === "biv_pop_livestock" || (activePlateId && /livestock_ponds|plate_4/i.test(activePlateId));
  }

  function settlementTier(pl) {
    if (pl.settlement_tier) return pl.settlement_tier;
    const nm = String(pl.name || "").toLowerCase();
    const k = String(pl.kind || "").toLowerCase();
    if (nm === "gera" || k.includes("residenz")) return "residenz";
    if (k.includes("stadt")) return "stadt";
    if (k.includes("flecken")) return "flecken";
    return "dorf";
  }

  /* Engraved settlement-tier symbols + collision-culled zoom-progressive Handatlas typography */
  function buildCartographicLabels() {
    if (!labelsGroup || !bundle || !map) return;
    labelsGroup.clearLayers();
    const zoom = map.getZoom();
    const bm = bundle.basemap || {};
    const occupied = [];

    const tryPlaceLabel = (lat, lon, text, className, paneName, anchor = [0, 0], padX = 5, padY = 2) => {
      const pt = map.latLngToContainerPoint([lat, lon]);
      const charW = className.includes("territory") ? 8.3 : (className.includes("residenz") ? 7.8 : (className.includes("town") ? 7.0 : 6.1));
      const w = Math.max(26, text.length * charW) + padX * 2;
      const h = 15 + padY * 2;
      const x1 = pt.x - w / 2 - anchor[0];
      const y1 = pt.y - h / 2 - anchor[1];
      const box = [x1, y1, x1 + w, y1 + h];
      for (const o of occupied) {
        if (box[0] < o[2] && box[2] > o[0] && box[1] < o[3] && box[3] > o[1]) return false;
      }
      occupied.push(box);
      L.marker([lat, lon], {
        pane: paneName,
        interactive: false,
        icon: L.divIcon({ className, html: esc(text), iconSize: null, iconAnchor: anchor })
      }).addTo(labelsGroup);
      return true;
    };

    const places = Object.values(bundle.places || {})
      .filter((pl) => pl.lat != null && pl.lon != null)
      .sort((a, b) => {
        const tierScore = { residenz: 400000, stadt: 200000, flecken: 80000, dorf: 0 };
        const sa = (tierScore[settlementTier(a)] || 0) + Number((a.pop_series && a.pop_series["1867"]) || a.inhabitants_1867 || 0);
        const sb = (tierScore[settlementTier(b)] || 0) + Number((b.pop_series && b.pop_series["1867"]) || b.inhabitants_1867 || 0);
        return sb - sa;
      });

    for (const pl of places) {
      const tier = settlementTier(pl);
      const pop = Number((pl.pop_series && pl.pop_series["1867"]) || pl.inhabitants_1867 || 0);
      if (tier === "residenz" || tier === "stadt" || tier === "flecken") {
        const symSz = tier === "residenz" ? 14 : (tier === "stadt" ? 11 : 9);
        L.marker([pl.lat, pl.lon], {
          pane: "pane-labels",
          interactive: false,
          icon: L.divIcon({
            className: "point-marker-wrap",
            html: S.settlementSymbolSvg(tier),
            iconSize: [symSz, symSz],
            iconAnchor: [Math.round(symSz / 2), Math.round(symSz / 2)]
          })
        }).addTo(labelsGroup);
        const cls = tier === "residenz" ? "map-label-residenz" : (tier === "stadt" ? "map-label-town" : "map-label-flecken");
        tryPlaceLabel(pl.lat, pl.lon, pl.name, cls, "pane-labels", [-9, 10], 4, 2);
      } else if ((zoom >= 11 && pop >= 380) || (zoom >= 12 && pop >= 150) || zoom >= 13) {
        tryPlaceLabel(pl.lat, pl.lon, pl.name, "map-label-village", "pane-labels", [-5, 8], 3, 1);
      }
    }

    const terrFc = bundle.polygons && bundle.polygons.territories_1870;
    if (zoom <= 10 && terrFc && Array.isArray(terrFc.features)) {
      const shortNames = {
        "Gera-Hauptland": "Gera",
        "Gera-Exklave-Lichtenberg": "Exkl. Lichtenberg",
        "Pflege-Reichenfels-Hohenleuben": "Pflege Reichenfels",
        "Schleiz-Hauptland": "Schleiz",
        "Lobenstein-Ebersdorf-Oberland": "Lobenstein-Ebersdorf"
      };
      for (const f of terrFc.features) {
        const p = f.properties || {};
        if (p.label_lat == null || p.label_lon == null) continue;
        const lbl = shortNames[p.exclave_group || p.landestheil || p.name_de] || p.landestheil || p.name_de;
        if (lbl) tryPlaceLabel(p.label_lat, p.label_lon, lbl, "map-label-territory", "pane-labels");
      }
    }

    if (activeCorridors.has("rivers") && bm.rivers && Array.isArray(bm.rivers.features)) {
      for (const f of bm.rivers.features) {
        const p = f.properties || {};
        const rank = Number(p.rank || p.order || 2);
        if (rank > 1 && zoom < 11) continue;
        const pt = midpointOfGeometry(f.geometry);
        const name = I.pick(p, "name") || p.name;
        if (pt && name) tryPlaceLabel(pt[0], pt[1], name, "map-label-water", "pane-labels");
      }
    }

    const nbList = Array.isArray(bm.neighbours)
      ? bm.neighbours
      : (bm.neighbours && Array.isArray(bm.neighbours.states) ? bm.neighbours.states : []);
    for (const nb of nbList) {
      const lat = nb.lat ?? nb.label_lat;
      const lon = nb.lon ?? nb.label_lon;
      const name = nb.name_de || nb.name;
      if (lat != null && lon != null && name) {
        tryPlaceLabel(lat, lon, name, "map-label-neighbour", "pane-neighbours");
      }
    }

    if (activeCorridors.has("isoglosses") && bm.dialect_isoglosses && Array.isArray(bm.dialect_isoglosses.features)) {
      for (const f of bm.dialect_isoglosses.features) {
        const p = f.properties || {};
        const pt = midpointOfGeometry(f.geometry);
        const name = I.pick(p, "name") || p.name;
        if (pt && name) tryPlaceLabel(pt[0], pt[1], name, "map-label-isogloss", "pane-labels");
      }
    }
  }

  function midpointOfGeometry(geom) {
    if (!geom || !geom.coordinates) return null;
    if (geom.type === "LineString" && geom.coordinates.length) {
      const mid = geom.coordinates[Math.floor(geom.coordinates.length / 2)];
      return [mid[1], mid[0]];
    }
    if (geom.type === "MultiLineString" && geom.coordinates.length) {
      const longest = geom.coordinates.reduce((a, b) => (b.length > a.length ? b : a), geom.coordinates[0]);
      if (!longest || !longest.length) return null;
      const mid = longest[Math.floor(longest.length / 2)];
      return [mid[1], mid[0]];
    }
    return null;
  }

  function recordYear(rec) {
    const y = rec.year ?? rec.year_start ?? rec.date_year ?? rec.first_mention_year;
    if (y === null || y === undefined || y === "") return null;
    const n = parseInt(String(y), 10);
    return Number.isNaN(n) ? null : n;
  }

  function isRecordHistoric(rec) {
    const st = String(rec.status || "").toLowerCase();
    return st.includes("abandoned") || st.includes("extinct") || st.includes("declining") || st.includes("historic");
  }

  function passesFilters(rec) {
    if (statusFilter === "historic" && !isRecordHistoric(rec)) return false;
    if (statusFilter === "active" && isRecordHistoric(rec)) return false;
    if (yearRange[0] <= 999 && yearRange[1] >= 1870) return true;
    const y = recordYear(rec);
    if (y === null) return false;
    return y >= yearRange[0] && y <= yearRange[1];
  }

  function resolveCoords(rec) {
    if (rec.lat != null && rec.lon != null) return [Number(rec.lat), Number(rec.lon)];
    const pl = rec.place_id && bundle.places && bundle.places[rec.place_id];
    if (pl && pl.lat != null && pl.lon != null) return [Number(pl.lat), Number(pl.lon)];
    return null;
  }

  function renderPoints() {
    if (!pointsGroup || !bundle) return;
    pointsGroup.clearLayers();
    layerStats = {};

    const zoom = map.getZoom();
    const overviewMode = zoom < 11;
    const allLayers = bundle.point_layers || {};
    const byCoordKey = new Map();

    for (const def of S.POINT_LAYERS) {
      const rawList = Array.isArray(allLayers[def.id]) ? allLayers[def.id] : [];
      const filtered = rawList.filter(passesFilters);
      let mapped = 0;

      const geocoded = [];
      for (const rec of filtered) {
        const coords = resolveCoords(rec);
        if (!coords) continue;
        mapped += 1;
        if (activePointLayers.has(def.id)) geocoded.push({ rec, coords });
      }
      layerStats[def.id] = { total: filtered.length, mapped };

      if (!activePointLayers.has(def.id) || !geocoded.length) continue;

      if (overviewMode && geocoded.length > 26) {
        const cellDeg = def.id === "elevation_peaks" ? 0.085 : 0.062;
        const cells = new Map();
        for (const item of geocoded) {
          const ck = `${Math.floor(item.coords[0] / cellDeg)},${Math.floor(item.coords[1] / cellDeg)}`;
          if (!cells.has(ck)) cells.set(ck, []);
          cells.get(ck).push(item);
        }
        for (const items of cells.values()) {
          items.sort((a, b) => pointPriority(b.rec, def.id) - pointPriority(a.rec, def.id));
          const lead = items[0];
          const key = lead.rec.place_id || `${lead.coords[0].toFixed(4)},${lead.coords[1].toFixed(4)}`;
          if (!byCoordKey.has(key)) byCoordKey.set(key, { coords: lead.coords, placeId: lead.rec.place_id || null, groups: new Map() });
          const bucket = byCoordKey.get(key);
          if (!bucket.groups.has(def.id)) bucket.groups.set(def.id, []);
          for (const it of items) bucket.groups.get(def.id).push(it.rec);
        }
      } else {
        for (const { rec, coords } of geocoded) {
          const key = rec.place_id || `${coords[0].toFixed(4)},${coords[1].toFixed(4)}`;
          if (!byCoordKey.has(key)) byCoordKey.set(key, { coords, placeId: rec.place_id || null, groups: new Map() });
          const bucket = byCoordKey.get(key);
          if (!bucket.groups.has(def.id)) bucket.groups.set(def.id, []);
          bucket.groups.get(def.id).push(rec);
        }
      }
    }

    for (const bucket of byCoordKey.values()) {
      const entries = Array.from(bucket.groups.entries());
      const k = entries.length;
      if (k > 1) {
        L.marker(bucket.coords, {
          pane: "pane-hist-points",
          interactive: false,
          icon: L.divIcon({ className: "point-marker-wrap", html: '<div class="point-anchor-dot"></div>', iconSize: [4, 4], iconAnchor: [2, 2] })
        }).addTo(pointsGroup);
      }

      entries.forEach(([layerId, recs], idx) => {
        const count = recs.length;
        const baseSz = layerId === "elevation_peaks" ? 9 : 11;
        const size = Math.round(Math.min(overviewMode ? 17 : 22, Math.max(10, baseSz + Math.sqrt(count) * (overviewMode ? 1.8 : 2.8))));
        const allHistoric = recs.every(isRecordHistoric);

        let dx = 0;
        let dy = 0;
        if (k > 1) {
          const angle = (2 * Math.PI * idx) / k - Math.PI / 2;
          const radius = k <= 3 ? 9 : 12;
          dx = Math.round(Math.cos(angle) * radius);
          dy = Math.round(Math.sin(angle) * radius);
        }

        const svg = S.pointGlyphSvg(layerId, size, { hollow: allHistoric });
        const marker = L.marker(bucket.coords, {
          pane: "pane-hist-points",
          zIndexOffset: 500 - size * 10,
          icon: L.divIcon({
            className: "point-marker-wrap",
            html: svg,
            iconSize: [size, size],
            iconAnchor: [Math.round(size / 2) - dx, Math.round(size / 2) - dy]
          })
        });

        const pl = bucket.placeId && bundle.places && bundle.places[bucket.placeId];
        const title = (pl && pl.name) || I.pick(recs[0], "name") || recs[0].title || recs[0].name || I.t(`pt_${layerId}`);
        const preview = recs.slice(0, 2).map((r) => {
          const yr = recordYear(r);
          const lbl = I.pick(r, "title") || I.pick(r, "label") || r.title || r.name || r.category || "";
          return yr ? `${yr}: ${lbl}` : lbl;
        }).filter(Boolean);

        bindHover(marker,
          `<div class="hc-title">${esc(title)}</div>` +
          `<div class="hc-accent">${esc(I.t(`pt_${layerId}`))} (${I.fmtInt(count)})</div>` +
          preview.map((l) => `<div class="hc-line">${esc(truncate(l, 72))}</div>`).join("")
        );

        marker.on("click", (ev) => {
          if (handlers.isProfiling && handlers.isProfiling()) return;
          L.DomEvent.stopPropagation(ev);
          if (!handlers.onMapFeatureClick) return;
          if (bucket.placeId && bundle.places && bundle.places[bucket.placeId]) {
            handlers.onMapFeatureClick(ev.latlng, { type: "place", id: bucket.placeId, label: title, focusLayer: layerId, records: recs });
          } else {
            handlers.onMapFeatureClick(ev.latlng, { type: "point", id: `${layerId}:${idx}`, label: title, layerId, records: recs, title });
          }
        });

        marker.addTo(pointsGroup);
      });
    }
  }

  function pointPriority(rec, layerId) {
    if (layerId === "elevation_peaks") return Number(rec.metric_value ?? rec.elevation_m ?? rec.value ?? 0);
    const pl = rec.place_id && bundle.places && bundle.places[rec.place_id];
    let score = 0;
    if (pl) {
      const tier = settlementTier(pl);
      if (tier === "residenz") score += 90000;
      else if (tier === "stadt") score += 50000;
      else if (tier === "flecken") score += 20000;
      score += Number((pl.pop_series && pl.pop_series["1867"]) || 0);
    }
    return score;
  }

  function bindHover(layer, html, onEnter, onLeave) {
    layer.on("mouseover", (ev) => {
      if (onEnter) onEnter();
      if (handlers.onHover) handlers.onHover(html, ev.originalEvent);
    });
    layer.on("mousemove", (ev) => {
      if (handlers.onHoverMove) handlers.onHoverMove(ev.originalEvent);
    });
    layer.on("mouseout", () => {
      if (onLeave) onLeave();
      if (handlers.onHoverOut) handlers.onHoverOut();
    });
  }

  /* Exact screen-pixel point-to-segment distance snap for rivers, ponds, watersheds, roads & isoglosses */
  function pointToSegmentPx(px, py, ax, ay, bx, by) {
    const dx = bx - ax;
    const dy = by - ay;
    const lenSq = dx * dx + dy * dy;
    let t = lenSq > 0 ? ((px - ax) * dx + (py - ay) * dy) / lenSq : 0;
    t = Math.max(0, Math.min(1, t));
    return Math.hypot(px - (ax + t * dx), py - (ay + t * dy));
  }

  function minDistToGeometryPx(pt, geom) {
    if (!geom || !geom.coordinates || !map) return Infinity;
    let best = Infinity;
    const scanLine = (coords) => {
      if (!Array.isArray(coords) || coords.length < 2) return;
      let prev = map.latLngToContainerPoint([coords[0][1], coords[0][0]]);
      for (let i = 1; i < coords.length; i += 1) {
        const cur = map.latLngToContainerPoint([coords[i][1], coords[i][0]]);
        const d = pointToSegmentPx(pt.x, pt.y, prev.x, prev.y, cur.x, cur.y);
        if (d < best) best = d;
        prev = cur;
      }
    };
    if (geom.type === "LineString") scanLine(geom.coordinates);
    else if (geom.type === "MultiLineString") {
      for (const line of geom.coordinates) scanLine(line);
    } else if (geom.type === "Polygon") {
      if (geom.coordinates[0]) scanLine(geom.coordinates[0]);
    } else if (geom.type === "MultiPolygon") {
      for (const poly of geom.coordinates) {
        if (poly[0]) scanLine(poly[0]);
      }
    }
    return best;
  }

  function pointInRing(lon, lat, ring) {
    let inside = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const xi = ring[i][0], yi = ring[i][1];
      const xj = ring[j][0], yj = ring[j][1];
      const hit = ((yi > lat) !== (yj > lat)) && (lon < ((xj - xi) * (lat - yi)) / ((yj - yi) || 1e-12) + xi);
      if (hit) inside = !inside;
    }
    return inside;
  }

  function pointInsidePond(latlng, geom) {
    if (!geom) return false;
    if (geom.type === "Polygon" && geom.coordinates[0]) {
      return pointInRing(latlng.lng, latlng.lat, geom.coordinates[0]);
    }
    if (geom.type === "MultiPolygon") {
      return geom.coordinates.some((poly) => poly[0] && pointInRing(latlng.lng, latlng.lat, poly[0]));
    }
    return false;
  }

  function findNearbyCorridorHits(latlng, maxPx = 14) {
    if (!map || !latlng) return [];
    const pt = map.latLngToContainerPoint(latlng);
    const hits = [];
    const seen = new Set();
    const consider = (type, list) => {
      for (const item of list) {
        const key = `${type}:${item.id}`;
        if (seen.has(key)) continue;
        let d = Infinity;
        if (type === "pond" && pointInsidePond(latlng, item.feature.geometry)) d = 0;
        else d = minDistToGeometryPx(pt, item.feature.geometry);
        if (d <= maxPx) {
          seen.add(key);
          const rank = Number((item.feature && item.feature.properties && (item.feature.properties.rank || item.feature.properties.order)) || 2);
          hits.push({ type, id: item.id, label: item.label, feature: item.feature, distPx: d, rank });
        }
      }
    };

    if (activeCorridors.has("rivers")) {
      consider("pond", activeCorridorIndex.ponds);
      consider("river", activeCorridorIndex.rivers);
    }
    const wsVisible = corridorGroups.watershed && map.hasLayer(corridorGroups.watershed);
    if (wsVisible) consider("watershed", activeCorridorIndex.watershed);
    if (activeCorridors.has("transport")) consider("transport", activeCorridorIndex.transport);
    if (activeCorridors.has("isoglosses")) consider("isogloss", activeCorridorIndex.isoglosses);

    /* Tie-break toward rank-1 main rivers when a minor brook sits within 3.5 px at a confluence */
    hits.sort((a, b) => {
      const sa = a.distPx - ((a.type === "river" && a.rank === 1) ? 3.5 : 0);
      const sb = b.distPx - ((b.type === "river" && b.rank === 1) ? 3.5 : 0);
      if (Math.abs(sa - sb) > 0.25) return sa - sb;
      return a.distPx - b.distPx;
    });
    return hits;
  }

  function updateDualScale() {
    if (!map) return;
    const kmBar = document.getElementById("scale-km-bar");
    const kmVal = document.getElementById("scale-km-val");
    const mBar = document.getElementById("scale-meilen-bar");
    const mVal = document.getElementById("scale-meilen-val");
    if (!kmBar || !kmVal || !mBar || !mVal) return;

    const size = map.getSize();
    const y = size.y / 2;
    const p1 = map.containerPointToLatLng([size.x / 2, y]);
    const p2 = map.containerPointToLatLng([size.x / 2 + 100, y]);
    const metersPer100px = map.distance(p1, p2);
    if (!metersPer100px || metersPer100px <= 0) return;

    const niceKm = [0.5, 1, 2, 5, 10, 20, 50];
    const targetKm = (metersPer100px / 1000) * 0.95;
    let bestKm = niceKm[0];
    for (const k of niceKm) {
      if (k <= targetKm * 1.25) bestKm = k;
    }
    const kmPx = Math.max(28, Math.min(110, Math.round((bestKm * 1000 / metersPer100px) * 100)));
    kmBar.style.width = `${kmPx}px`;
    kmVal.textContent = `${bestKm < 1 ? I.fmtDec(bestKm, 1) : I.fmtInt(bestKm)} km`;

    const niceMeilen = [0.1, 0.25, 0.5, 1, 2, 3, 5];
    const targetM = targetKm / 7.4204;
    let bestM = niceMeilen[0];
    for (const m of niceMeilen) {
      if (m <= targetM * 1.25) bestM = m;
    }
    const mPx = Math.max(28, Math.min(110, Math.round((bestM * 7420.4 / metersPer100px) * 100)));
    mBar.style.width = `${mPx}px`;
    const unit = bestM === 1 ? I.t("units_meile_sg") : I.t("units_meilen");
    mVal.textContent = `${bestM < 1 ? I.fmtDec(bestM, bestM === 0.25 ? 2 : 1) : I.fmtInt(bestM)} ${unit}`;
  }

  function setPointLayers(list) {
    activePointLayers = new Set(list || []);
    renderPoints();
  }

  function togglePointLayer(id, enabled) {
    if (enabled) activePointLayers.add(id);
    else activePointLayers.delete(id);
    renderPoints();
  }

  function setYearRange(minY, maxY) {
    yearRange = [Number(minY), Number(maxY)];
    renderPoints();
  }

  function setStatusFilter(val) {
    statusFilter = val || "all";
    renderPoints();
  }

  function showTransectPoint(pt) {
    if (!map || !pt || pt.lat == null || pt.lon == null) return;
    const html = `<svg viewBox="0 0 22 22" width="22" height="22"><circle cx="11" cy="11" r="8" fill="none" stroke="${S.isDark() ? "#d8a372" : "#743d25"}" stroke-width="2"/><circle cx="11" cy="11" r="3" fill="${S.isDark() ? "#e7e0cf" : "#221f1a"}"/></svg>`;
    if (!transectMarker) {
      transectMarker = L.marker([pt.lat, pt.lon], {
        pane: "pane-profile",
        interactive: false,
        zIndexOffset: 900,
        icon: L.divIcon({ className: "point-marker-wrap", html, iconSize: [22, 22], iconAnchor: [11, 11] })
      }).addTo(map);
    } else {
      transectMarker.setLatLng([pt.lat, pt.lon]);
      if (!map.hasLayer(transectMarker)) transectMarker.addTo(map);
    }
  }

  function hideTransectPoint() {
    if (transectMarker && map && map.hasLayer(transectMarker)) {
      map.removeLayer(transectMarker);
    }
  }

  function refreshTheme() {
    const prevSel = selectedCorridor;
    buildCorridors();
    buildCartographicLabels();
    renderMultivariateOverlays();
    renderPoints();
    if (activeSpotlightEntity) setSpotlight(activeSpotlightEntity);
    if (prevSel && prevSel.feature) highlightCorridor(prevSel.feature, prevSel.type);
  }

  function esc(s) {
    return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  function truncate(s, max) {
    return s.length > max ? `${s.slice(0, max - 1)}…` : s;
  }

  return {
    init,
    setCorridors,
    toggleCorridor,
    setContext,
    setPointLayers,
    togglePointLayer,
    setYearRange,
    setStatusFilter,
    renderPoints,
    renderMultivariateOverlays,
    highlightParishNetwork,
    clearParishHighlight,
    highlightCorridor,
    clearCorridorHighlight,
    findCorridorFeature,
    findNearbyCorridorHits,
    setSpotlight,
    clearSpotlight: () => setSpotlight(null),
    updateDualScale,
    updateGraticule,
    refreshTheme,
    showTransectPoint,
    hideTransectPoint,
    hasPopRings,
    hasLivestockGlyphs,
    getActiveCorridors: () => Array.from(activeCorridors),
    getActivePointLayers: () => Array.from(activePointLayers),
    getLayerStats: () => layerStats
  };
})();
