window.REUSS_POLYGONS = (() => {
  const S = window.REUSS_SYMBOLOGY;
  const I = window.REUSS_I18N;

  let map = null;
  let bundle = null;
  let handlers = {};

  let reliefLayer = null;
  let hillshadeLayer = null;
  let figureGroundLayer = null;
  let contoursLayer = null;
  let contourLabelsGroup = null;
  let activePolyLayer = null;
  let territoryBandLayer = null;
  let territoryStrokeLayer = null;
  let spotlightGroup = null;
  let highlightLayer = null;

  let currentMode = "territories_1870";
  let currentOpacity = 0.65;
  let hillshadeEnabled = true;
  let contoursEnabled = false;
  let activeBivCell = null;
  let activeSpotlight = null;
  let spotlightPlaceSet = null;

  const flurFeatureByPlaceId = new Map();
  const bboxCache = new WeakMap();

  function init(leafletMap, atlasBundle, cb) {
    map = leafletMap;
    bundle = atlasBundle;
    handlers = cb || {};

    ensurePanes();
    indexData();
    buildBasemaps();

    map.on("zoomend moveend", () => {
      syncContoursVisibility();
    });
  }

  function ensurePanes() {
    const panes = [
      ["pane-relief", 210],
      ["pane-hillshade", 218],
      ["pane-contours", 225],
      ["pane-figure-ground", 260],
      ["pane-neighbours", 290],
      ["pane-polygons", 320],
      ["pane-grenzkolorit", 355],
      ["pane-outlines", 362],
      ["pane-corridors", 420],
      ["pane-corridor-hits", 425],
      ["pane-parish-links", 432],
      ["pane-multivariate", 460],
      ["pane-hist-points", 480],
      ["pane-spotlight", 492],
      ["pane-highlight", 500],
      ["pane-profile", 510],
      ["pane-labels", 520]
    ];
    for (const [name, z] of panes) {
      if (!map.getPane(name)) {
        const p = map.createPane(name);
        p.style.zIndex = String(z);
        if (["pane-labels", "pane-outlines", "pane-grenzkolorit", "pane-neighbours", "pane-hillshade", "pane-contours", "pane-figure-ground", "pane-spotlight", "pane-highlight"].includes(name)) {
          p.style.pointerEvents = "none";
        }
      }
    }
  }

  function indexData() {
    flurFeatureByPlaceId.clear();
    const fc = bundle.polygons && bundle.polygons.fluren_1870;
    if (fc && Array.isArray(fc.features)) {
      for (const f of fc.features) {
        const pid = f.properties && (f.properties.place_id || f.properties.id);
        if (pid) flurFeatureByPlaceId.set(String(pid), f);
      }
    }
  }

  function buildBasemaps() {
    if (reliefLayer) map.removeLayer(reliefLayer);
    if (hillshadeLayer) map.removeLayer(hillshadeLayer);
    if (contoursLayer) map.removeLayer(contoursLayer);
    if (contourLabelsGroup) map.removeLayer(contourLabelsGroup);

    const dark = S.isDark();
    const bm = bundle.basemap || {};

    if (bm.relief && Array.isArray(bm.relief.features) && bm.relief.features.length) {
      reliefLayer = L.geoJSON(bm.relief, {
        pane: "pane-relief",
        interactive: false,
        style: (feature) => {
          const p = feature.properties || {};
          const elev = Number(p.min_m ?? p.elev_min ?? p.elevation_m ?? 200);
          if (elev < 250) return { fill: false, stroke: false, fillOpacity: 0, opacity: 0 };
          return {
            fillColor: S.reliefColor(p),
            fillOpacity: bm.hillshade ? (dark ? 0.44 : 0.34) : 0.88,
            stroke: false,
            weight: 0,
            opacity: 0
          };
        }
      });
    }

    if (bm.hillshade && Array.isArray(bm.hillshade.bounds)) {
      const url = dark ? (bm.hillshade.dark_url || bm.hillshade.light_url) : (bm.hillshade.light_url || bm.hillshade.dark_url);
      if (url) {
        hillshadeLayer = L.imageOverlay(url, bm.hillshade.bounds, {
          pane: "pane-hillshade",
          className: "hillshade-overlay",
          interactive: false,
          opacity: dark ? 0.56 : 0.74,
          attribution: bm.hillshade.attribution || "Terrarium DEM / Brückner 1870"
        });
      }
    }

    if (bm.contours_50m && Array.isArray(bm.contours_50m.features) && bm.contours_50m.features.length) {
      contoursLayer = L.geoJSON(bm.contours_50m, {
        pane: "pane-contours",
        interactive: false,
        style: (feature) => {
          const p = feature.properties || {};
          const elev = Number(p.elev_m || p.elevation || 0);
          const isIdx = Boolean(p.index || (elev > 0 && elev % 100 === 0));
          return {
            color: dark ? "#887d6b" : "#7b6d58",
            weight: isIdx ? 1.05 : 0.52,
            opacity: isIdx ? (dark ? 0.48 : 0.54) : (dark ? 0.24 : 0.28)
          };
        }
      });
      contourLabelsGroup = L.layerGroup();
    }

    rebuildFigureGroundVeil();
    rebuildGrenzkolorit();
    syncBasemapLayers();
  }

  /* Archival figure-ground veil: soft rag-paper wash outside the 5 Reuß j. L. 1870 territories */
  function rebuildFigureGroundVeil() {
    if (figureGroundLayer) {
      map.removeLayer(figureGroundLayer);
      figureGroundLayer = null;
    }
    const fc = bundle.polygons && bundle.polygons.territories_1870;
    if (!fc || !Array.isArray(fc.features) || !fc.features.length) return;

    const outerRing = [[49.3, 9.6], [49.3, 14.0], [52.1, 14.0], [52.1, 9.6], [49.3, 9.6]];
    const holes = [];
    const pushPolyRings = (polyCoords) => {
      if (!Array.isArray(polyCoords) || !polyCoords.length) return;
      const ext = polyCoords[0];
      if (!Array.isArray(ext) || ext.length < 3) return;
      holes.push(ext.map((c) => [c[1], c[0]]));
    };
    for (const f of fc.features) {
      const g = f && f.geometry;
      if (!g) continue;
      if (g.type === "Polygon") pushPolyRings(g.coordinates);
      else if (g.type === "MultiPolygon") {
        for (const poly of g.coordinates || []) pushPolyRings(poly);
      }
    }
    if (!holes.length) return;

    const dark = S.isDark();
    figureGroundLayer = L.polygon([outerRing, ...holes], {
      pane: "pane-figure-ground",
      interactive: false,
      stroke: false,
      fillColor: dark ? "#171614" : "#f6f1e6",
      fillOpacity: dark ? 0.48 : 0.42,
      fillRule: "evenodd"
    }).addTo(map);
  }

  /* Hand-tinted Grenzkolorit double-band territory borders:
     Translucent watercolour inner wash + crisp dark outer frontier stroke */
  function rebuildGrenzkolorit() {
    if (territoryBandLayer) {
      map.removeLayer(territoryBandLayer);
      territoryBandLayer = null;
    }
    if (territoryStrokeLayer) {
      map.removeLayer(territoryStrokeLayer);
      territoryStrokeLayer = null;
    }
    const fc = bundle.polygons && bundle.polygons.territories_1870;
    if (!fc || !Array.isArray(fc.features) || !fc.features.length) return;
    const dark = S.isDark();

    territoryBandLayer = L.geoJSON(fc, {
      pane: "pane-grenzkolorit",
      interactive: false,
      style: (feature) => {
        const tc = S.TERRITORY_COLORS[S.territoryKey(feature.properties || {})] || S.TERRITORY_COLORS.gera;
        return {
          fill: false,
          color: dark ? tc.darkBand : tc.band,
          weight: 6.5,
          opacity: dark ? 0.30 : 0.34,
          lineJoin: "round",
          lineCap: "round"
        };
      }
    }).addTo(map);

    territoryStrokeLayer = L.geoJSON(fc, {
      pane: "pane-outlines",
      interactive: false,
      style: (feature) => {
        const tc = S.TERRITORY_COLORS[S.territoryKey(feature.properties || {})] || S.TERRITORY_COLORS.gera;
        return {
          fill: false,
          color: dark ? tc.darkStroke : tc.stroke,
          weight: 1.85,
          opacity: 0.94,
          lineJoin: "round"
        };
      }
    }).addTo(map);
  }

  function syncBasemapLayers() {
    if (!map) return;
    const toggle = (lyr, show) => {
      if (!lyr) return;
      if (show && !map.hasLayer(lyr)) lyr.addTo(map);
      if (!show && map.hasLayer(lyr)) map.removeLayer(lyr);
    };
    toggle(reliefLayer, true);
    toggle(hillshadeLayer, hillshadeEnabled);
    syncContoursVisibility();
    updatePolygonOpacity();
  }

  function syncContoursVisibility() {
    if (!contoursLayer || !map) return;
    const show = contoursEnabled || (map.getZoom() >= 11 && hillshadeEnabled);
    if (show && !map.hasLayer(contoursLayer)) contoursLayer.addTo(map);
    if (!show && map.hasLayer(contoursLayer)) map.removeLayer(contoursLayer);
    rebuildContourIndexLabels(show);
  }

  function rebuildContourIndexLabels(show) {
    if (!contourLabelsGroup || !map) return;
    contourLabelsGroup.clearLayers();
    if (!show || map.getZoom() < 10) {
      if (map.hasLayer(contourLabelsGroup)) map.removeLayer(contourLabelsGroup);
      return;
    }
    const fc = bundle.basemap && bundle.basemap.contours_50m;
    if (!fc || !Array.isArray(fc.features)) return;

    const bounds = map.getBounds();
    const placed = [];
    for (const f of fc.features) {
      const p = f.properties || {};
      const elev = Number(p.elev_m || p.elevation || 0);
      if (!elev || elev % 100 !== 0) continue;
      if (![300, 400, 500, 600, 700].includes(elev)) continue;
      const mid = midpointOfLine(f.geometry);
      if (!mid || !bounds.contains(mid)) continue;
      const pt = map.latLngToContainerPoint(mid);
      if (placed.some((q) => Math.hypot(q.x - pt.x, q.y - pt.y) < 115)) continue;
      placed.push(pt);
      L.marker(mid, {
        pane: "pane-labels",
        interactive: false,
        icon: L.divIcon({
          className: "map-label-contour",
          html: `${elev} m`,
          iconSize: null,
          iconAnchor: [0, 0]
        })
      }).addTo(contourLabelsGroup);
    }
    if (!map.hasLayer(contourLabelsGroup)) contourLabelsGroup.addTo(map);
  }

  function midpointOfLine(geom) {
    if (!geom || !geom.coordinates) return null;
    if (geom.type === "LineString" && geom.coordinates.length >= 6) {
      const m = geom.coordinates[Math.floor(geom.coordinates.length / 2)];
      return [m[1], m[0]];
    }
    if (geom.type === "MultiLineString" && geom.coordinates.length) {
      const longest = geom.coordinates.reduce((a, b) => (b.length > a.length ? b : a), geom.coordinates[0]);
      if (longest && longest.length >= 6) {
        const m = longest[Math.floor(longest.length / 2)];
        return [m[1], m[0]];
      }
    }
    return null;
  }

  function setHillshade(enabled) {
    hillshadeEnabled = Boolean(enabled);
    syncBasemapLayers();
  }

  function setContours(enabled) {
    contoursEnabled = Boolean(enabled);
    syncContoursVisibility();
  }

  function setOverlayOpacity(pct) {
    currentOpacity = Math.max(0.1, Math.min(1, Number(pct) / 100));
    updatePolygonOpacity();
  }

  function updatePolygonOpacity() {
    if (!activePolyLayer) return;
    activePolyLayer.eachLayer((layer) => {
      if (spotlightPlaceSet && spotlightPlaceSet.size) {
        applySpotlightLayerStyle(layer);
        return;
      }
      if (activeBivCell && S.isBivariateMode(currentMode)) {
        applyBivCellLayerStyle(layer);
        return;
      }
      const baseOp = layer._atlasBaseFillOpacity ?? 0.62;
      layer.setStyle({
        fillColor: layer._atlasBaseFillColor,
        fillOpacity: Math.min(0.92, baseOp * (currentOpacity / 0.65)),
        weight: layer._atlasBaseWeight,
        color: layer._atlasBaseColor
      });
    });
  }

  function applySpotlightLayerStyle(layer) {
    const p = (layer.feature && layer.feature.properties) || {};
    const dark = S.isDark();
    const pid = String(p.place_id || p.id || "");
    const isPlaceMode = entityTypeForMode(currentMode) === "place";
    const match = isPlaceMode
      ? Boolean(pid && spotlightPlaceSet && spotlightPlaceSet.has(pid))
      : Boolean(Array.isArray(p.member_place_ids) && p.member_place_ids.some((id) => spotlightPlaceSet.has(String(id))));

    if (match) {
      layer.setStyle({
        fillColor: dark ? "#e5a66c" : "#9e3f28",
        fillOpacity: isPlaceMode ? 0.46 : 0.28,
        weight: isPlaceMode ? 2.1 : 1.5,
        color: dark ? "#f5d7b0" : "#742614"
      });
    } else {
      layer.setStyle({
        fillColor: layer._atlasBaseFillColor,
        fillOpacity: 0.12,
        weight: 0.45,
        color: dark ? "#3f3a32" : "#b3aa99"
      });
    }
  }

  function setSpotlight(entityRec) {
    activeSpotlight = entityRec || null;
    if (!spotlightGroup && map) spotlightGroup = L.layerGroup().addTo(map);
    if (spotlightGroup) spotlightGroup.clearLayers();

    if (!entityRec) {
      spotlightPlaceSet = null;
      updatePolygonOpacity();
      return;
    }
    const pIds = Array.isArray(entityRec.place_ids) ? entityRec.place_ids.map(String) : [];
    spotlightPlaceSet = new Set(pIds);
    updatePolygonOpacity();

    const dark = S.isDark();
    const placesMap = bundle.places || {};
    for (const pid of pIds) {
      const pl = placesMap[pid];
      if (!pl || pl.lat == null || pl.lon == null) continue;
      const ring = L.circleMarker([pl.lat, pl.lon], {
        pane: "pane-spotlight",
        interactive: false,
        radius: 6.5,
        color: dark ? "#f5d7b0" : "#742614",
        weight: 1.8,
        opacity: 0.96,
        fillColor: dark ? "#e5a66c" : "#9e3f28",
        fillOpacity: 0.55
      });
      ring.addTo(spotlightGroup);
    }
  }

  function clearSpotlight() {
    setSpotlight(null);
  }

  function getPlaceRecord(props) {
    const pid = props.place_id || props.id;
    return (pid && bundle.places && bundle.places[pid]) || null;
  }

  function resolveFlurValue(props, field) {
    if (props[field] !== undefined && props[field] !== null) return props[field];
    const pl = getPlaceRecord(props);
    if (!pl) return null;
    if (field === "inhabitants_1867") return pl.pop_series && pl.pop_series["1867"];
    if (field === "pop_1647") return pl.pop_series && pl.pop_series["1647"];
    if (field === "landuse_class") return pl.landuse && pl.landuse.dominant_use;
    if (field === "soil_quality") return pl.landuse && pl.landuse.soil_quality;
    return pl[field] ?? null;
  }

  function styleForFeature(modeId, feature) {
    const p = feature.properties || {};
    const dark = S.isDark();
    const borderMuted = dark ? "#4b453a" : "#6c6252";
    const scaleFactor = currentOpacity / 0.65;

    let fillColor = dark ? "#2a2620" : "#e3dac7";
    let color = borderMuted;
    let weight = 0.72;
    let baseFill = dark ? 0.50 : 0.56;

    if (S.isBivariateMode(modeId)) {
      const bin = resolveFlurValue(p, modeId);
      fillColor = S.bivariateColor(modeId, bin);
      weight = 0.68;
      baseFill = bin ? (dark ? 0.72 : 0.76) : (dark ? 0.18 : 0.20);
    } else if (modeId === "territories_1870") {
      const tc = S.TERRITORY_COLORS[S.territoryKey(p)] || S.TERRITORY_COLORS.gera;
      fillColor = dark ? tc.darkFill : tc.fill;
      color = dark ? tc.darkStroke : tc.stroke;
      weight = 1.4;
      baseFill = dark ? 0.24 : 0.22;
    } else if (modeId === "justizaemter_1870") {
      const js = S.justizamtStyle(p.justizamt_1870 || p.name_de || p.name || p.id);
      fillColor = js.fill;
      color = dark ? "#d8cebc" : js.stroke;
      weight = 1.35;
      baseFill = dark ? 0.40 : 0.42;
    } else if (modeId === "parochien_1870") {
      fillColor = S.parochieColor(p.parochie_1870 || p.name_de || p.name || p.id);
      color = dark ? "#5b5347" : "#655c4e";
      weight = 0.9;
      baseFill = dark ? 0.40 : 0.44;
    } else if (modeId === "geology_1870") {
      const cat = S.geologyCategory(p);
      fillColor = cat.color;
      color = dark ? "#4e483d" : "#5d5446";
      weight = 1.05;
      baseFill = dark ? 0.48 : 0.52;
    } else if (modeId === "forests_1870") {
      const cat = S.forestCategory(p);
      fillColor = cat.color;
      color = dark ? "#2a4a34" : (cat.stroke || "#254530");
      weight = 0.9;
      baseFill = dark ? 0.62 : 0.66;
    } else if (modeId === "landuse_soil") {
      const cat = S.landuseCategory({
        landuse_class: resolveFlurValue(p, "landuse_class"),
        dominant_use: p.dominant_use
      });
      fillColor = cat.color;
      weight = 0.65;
      baseFill = dark ? 0.56 : 0.60;
    } else if (modeId === "livestock_density") {
      const val = resolveFlurValue(p, "livestock_per_100");
      fillColor = S.stepColor(val, S.SEQ_LIVESTOCK);
      weight = 0.65;
      baseFill = val != null ? (dark ? 0.64 : 0.68) : (dark ? 0.22 : 0.20);
    } else if (modeId === "pop_density_1867") {
      const val = resolveFlurValue(p, "pop_density_1867") ?? resolveFlurValue(p, "pop_density_km2");
      fillColor = S.stepColor(val, S.SEQ_DENSITY);
      weight = 0.65;
      baseFill = dark ? 0.62 : 0.66;
    } else if (modeId === "pop_growth_1647_1867") {
      const val = resolveFlurValue(p, "pop_growth_pct");
      fillColor = S.stepColor(val, S.DIV_GROWTH);
      weight = 0.65;
      baseFill = dark ? 0.62 : 0.66;
    } else if (modeId === "colonization_year") {
      const val = resolveFlurValue(p, "first_mention_year");
      fillColor = S.stepColor(val, S.SEQ_COLONIZATION);
      weight = 0.65;
      baseFill = dark ? 0.62 : 0.66;
    } else if (modeId === "toponym_layer") {
      const cat = S.toponymCategory({ toponym_layer: resolveFlurValue(p, "toponym_layer") });
      fillColor = cat.color;
      weight = 0.65;
      baseFill = dark ? 0.56 : 0.60;
    } else if (modeId === "dialect_zones_1870") {
      const cat = S.dialectCategory(p);
      fillColor = cat.color;
      color = dark ? "#4d463c" : "#5b5244";
      weight = 1.25;
      baseFill = dark ? 0.40 : 0.44;
    }

    return {
      fillColor,
      color,
      weight,
      opacity: 0.88,
      fillOpacity: Math.min(0.92, baseFill * scaleFactor),
      _baseFill: baseFill
    };
  }

  function applyBivCellLayerStyle(layer) {
    const p = (layer.feature && layer.feature.properties) || {};
    const parsed = S.parseBivBin(resolveFlurValue(p, currentMode));
    const key = parsed ? `${parsed[0]}-${parsed[1]}` : null;
    const match = Boolean(activeBivCell && key === activeBivCell);
    const dark = S.isDark();
    if (!activeBivCell) {
      const baseOp = layer._atlasBaseFillOpacity ?? 0.72;
      layer.setStyle({
        fillOpacity: Math.min(0.92, baseOp * (currentOpacity / 0.65)),
        weight: layer._atlasBaseWeight,
        color: layer._atlasBaseColor
      });
      return;
    }
    if (match) {
      layer.setStyle({
        fillOpacity: 0.90,
        weight: 1.9,
        color: dark ? "#e7e0cf" : "#221f1a"
      });
    } else {
      layer.setStyle({
        fillOpacity: 0.08,
        weight: 0.4,
        color: dark ? "#3b362e" : "#a89f8f"
      });
    }
  }

  function setBivariateFilter(cellKey) {
    activeBivCell = cellKey || null;
    if (!activePolyLayer || !S.isBivariateMode(currentMode)) return;
    activePolyLayer.eachLayer((layer) => applyBivCellLayerStyle(layer));
  }

  function getBivariateCounts(modeId) {
    const counts = {};
    const fc = bundle && bundle.polygons && bundle.polygons.fluren_1870;
    if (!fc || !Array.isArray(fc.features)) return counts;
    for (const f of fc.features) {
      const parsed = S.parseBivBin(resolveFlurValue(f.properties || {}, modeId));
      if (!parsed) continue;
      const k = `${parsed[0]}-${parsed[1]}`;
      counts[k] = (counts[k] || 0) + 1;
    }
    return counts;
  }

  function hoverHtmlForFeature(modeId, feature) {
    const p = feature.properties || {};
    const title = I.pick(p, "name") || p.name || p.justizamt_1870 || p.parochie_1870 || p.unit_id || p.id || "";
    const lines = [];

    if (modeId === "territories_1870" || modeId === "justizaemter_1870" || modeId === "parochien_1870") {
      const vc = p.village_count ?? p.villages_count ?? p.place_count ?? null;
      const pop = p.pop_1867 ?? p.inhabitants_1867 ?? p.total_pop_1867;
      if (vc != null) lines.push(`${I.fmtInt(vc)} ${I.t("fact_villages")}`);
      if (pop != null) lines.push(`${I.fmtInt(pop)} ${I.t("units_inhabitants")} (1867)`);
      if (p.area_km2) lines.push(`${I.fmtDec(p.area_km2, 1)} km²`);
    } else if (modeId === "geology_1870") {
      const rocks = I.pick(p, "rock_types") || p.rock_types;
      const soil = I.pick(p, "soil_fertility") || p.soil_fertility_de;
      if (rocks) lines.push(String(rocks));
      if (soil) lines.push(String(soil));
    } else if (modeId === "forests_1870") {
      const trees = I.pick(p, "dominant_species") || p.dominant_species || p.tree_class || p.dominant_trees;
      const morgen = p.morgen_1870 || p.kammergut_forest_morgen;
      if (trees) lines.push(String(trees));
      if (morgen) lines.push(`${I.fmtDec(morgen, 0)} ${I.t("units_morgen")}`);
      else if (p.area_km2) lines.push(`${I.fmtDec(p.area_km2, 1)} km²`);
    } else if (modeId === "dialect_zones_1870") {
      const hf = I.pick(p, "house_form") || p.house_form;
      if (hf) lines.push(String(hf).slice(0, 92));
    } else {
      const pop = resolveFlurValue(p, "inhabitants_1867");
      const elev = resolveFlurValue(p, "elevation_m");
      const dens = resolveFlurValue(p, "pop_density_km2");
      const growth = resolveFlurValue(p, "pop_growth_pct");
      const fm = resolveFlurValue(p, "first_mention_year");
      const ls100 = resolveFlurValue(p, "livestock_per_100");
      const mills = resolveFlurValue(p, "mills_count");

      if (modeId === "biv_elev_growth") {
        lines.push(`${elev ? `${I.fmtInt(elev)} m` : "–"} | ${I.fmtPct(growth)}`);
      } else if (modeId === "biv_elev_toponym") {
        lines.push(`${elev ? `${I.fmtInt(elev)} m` : "–"} | ${I.t(S.toponymCategory({ toponym_layer: resolveFlurValue(p, "toponym_layer") }).i18n)}`);
      } else if (modeId === "biv_pop_livestock") {
        lines.push(`${dens != null ? `${I.fmtDec(dens, 0)} ${I.t("units_km2")}` : "–"} | ${ls100 != null ? `${I.fmtInt(ls100)} / 100 Einw.` : "–"}`);
      } else if (modeId === "biv_flur_industry") {
        const mg = resolveFlurValue(p, "flur_morgen");
        lines.push(`${mg ? `${I.fmtInt(mg)} ${I.t("units_morgen")}` : "–"} | ${mills ? `${I.fmtInt(mills)} ${I.t("fact_mills")}` : I.t("tab_economy")}`);
      } else if (modeId === "livestock_density") {
        lines.push(ls100 != null ? `${I.fmtDec(ls100, 0)} / 100 ${I.t("units_inhabitants")}` : I.t("legend_no_data"));
        if (p.livestock_total) lines.push(`${I.fmtInt(p.livestock_total)} ${I.t("livestock_bar_title")}`);
      } else if (modeId === "pop_density_1867") {
        lines.push(`${dens != null ? I.fmtDec(dens, 1) : "–"} ${I.t("units_km2")}`);
        if (pop) lines.push(`${I.fmtInt(pop)} ${I.t("units_inhabitants")} (1867)`);
      } else if (modeId === "pop_growth_1647_1867") {
        lines.push(`${I.t("fact_growth")}: ${I.fmtPct(growth)}`);
        if (pop) lines.push(`${I.fmtInt(pop)} ${I.t("units_inhabitants")} (1867)`);
      } else if (modeId === "colonization_year") {
        lines.push(`${I.t("fact_first_mention")}: ${fm || "–"}`);
      } else if (modeId === "toponym_layer") {
        lines.push(I.t(S.toponymCategory({ toponym_layer: resolveFlurValue(p, "toponym_layer") }).i18n));
      } else if (modeId === "landuse_soil") {
        lines.push(I.t(S.landuseCategory({ landuse_class: resolveFlurValue(p, "landuse_class") }).i18n));
      }

      if (elev && !modeId.startsWith("biv_elev")) lines.push(`${I.fmtInt(elev)} m`);
    }

    return `<div class="hc-title">${esc(title)}</div>` +
      lines.map((l, idx) => `<div class="${idx === 0 ? "hc-accent" : "hc-line"}">${esc(l)}</div>`).join("");
  }

  function entityTypeForMode(modeId) {
    if (modeId === "territories_1870") return "territory";
    if (modeId === "justizaemter_1870") return "justizamt";
    if (modeId === "parochien_1870") return "parochie";
    if (modeId === "geology_1870") return "geology";
    if (modeId === "forests_1870") return "forest";
    if (modeId === "dialect_zones_1870") return "dialect";
    return "place";
  }

  function getForestCollection() {
    if (!bundle || !bundle.polygons) return null;
    const org = bundle.polygons.forests_organic_1870;
    if (org && Array.isArray(org.features) && org.features.length) return org;
    return bundle.polygons.forests_1870 || null;
  }

  function setMode(modeId) {
    currentMode = modeId || "territories_1870";
    activeBivCell = null;
    if (activePolyLayer) {
      map.removeLayer(activePolyLayer);
      activePolyLayer = null;
    }

    const modeDef = S.ALL_POLYGON_MODES.find((m) => m.id === currentMode);
    if (!modeDef || !modeDef.source) return;
    let fc = bundle.polygons && bundle.polygons[modeDef.source];
    if ((!fc || !Array.isArray(fc.features) || !fc.features.length) && modeDef.fallback) {
      fc = bundle.polygons && bundle.polygons[modeDef.fallback];
    }
    if (!fc || !Array.isArray(fc.features) || !fc.features.length) return;

    const entityType = entityTypeForMode(currentMode);

    activePolyLayer = L.geoJSON(fc, {
      pane: "pane-polygons",
      style: (feature) => styleForFeature(currentMode, feature),
      onEachFeature: (feature, layer) => {
        const st = styleForFeature(currentMode, feature);
        layer._atlasBaseFillColor = st.fillColor;
        layer._atlasBaseFillOpacity = st._baseFill;
        layer._atlasBaseWeight = st.weight;
        layer._atlasBaseColor = st.color;

        layer.on("mouseover", (ev) => {
          layer.setStyle({
            weight: Math.max(2.1, (layer._atlasBaseWeight || 1) + 1.1),
            color: S.isDark() ? "#e7e0cf" : "#221f1a"
          });
          if (handlers.onHover) handlers.onHover(hoverHtmlForFeature(currentMode, feature), ev.originalEvent);
          const pid = feature.properties && (feature.properties.place_id || feature.properties.id);
          if (entityType === "place" && pid && handlers.onFlurHover) {
            handlers.onFlurHover(String(pid));
          }
        });

        layer.on("mousemove", (ev) => {
          if (handlers.onHoverMove) handlers.onHoverMove(ev.originalEvent);
        });

        layer.on("mouseout", () => {
          if (spotlightPlaceSet && spotlightPlaceSet.size) {
            applySpotlightLayerStyle(layer);
          } else if (activeBivCell && S.isBivariateMode(currentMode)) {
            applyBivCellLayerStyle(layer);
          } else {
            layer.setStyle({
              weight: layer._atlasBaseWeight,
              color: layer._atlasBaseColor
            });
          }
          if (handlers.onHoverOut) handlers.onHoverOut();
          if (handlers.onFlurHoverOut) handlers.onFlurHoverOut();
        });

        layer.on("click", (ev) => {
          if (handlers.isProfiling && handlers.isProfiling()) return;
          L.DomEvent.stopPropagation(ev);
          const p = feature.properties || {};
          const id = p.place_id || p.unit_id || p.revier_id || p.zone_id || p.id || p.name_de || p.name;
          if (handlers.onMapFeatureClick) {
            handlers.onMapFeatureClick(ev.latlng, { type: entityType, id: String(id), feature });
          }
        });
      }
    }).addTo(map);
    if (spotlightPlaceSet && spotlightPlaceSet.size) {
      updatePolygonOpacity();
    }
  }

  function highlightFeature(geojsonFeature, zoomTo = false) {
    clearHighlight();
    if (!geojsonFeature || !map) return;
    highlightLayer = L.geoJSON(geojsonFeature, {
      pane: "pane-highlight",
      interactive: false,
      style: {
        fillColor: S.isDark() ? "#d8a372" : "#743d25",
        fillOpacity: 0.22,
        color: S.isDark() ? "#e7e0cf" : "#221f1a",
        weight: 2.5,
        opacity: 1
      }
    }).addTo(map);
    if (zoomTo) {
      const b = highlightLayer.getBounds();
      if (b && b.isValid()) {
        map.fitBounds(b.pad(0.28), { maxZoom: 13 });
      }
    }
  }

  function highlightPlace(placeId, zoomTo = false) {
    const f = flurFeatureByPlaceId.get(String(placeId));
    if (f) {
      highlightFeature(f, zoomTo);
      return true;
    }
    return false;
  }

  function findPolygonFeature(type, id) {
    if (type === "place") {
      const direct = flurFeatureByPlaceId.get(String(id));
      if (direct) return direct;
      const fc = bundle.polygons && bundle.polygons.fluren_1870;
      if (!fc || !Array.isArray(fc.features)) return null;
      const needle = String(id || "").toLowerCase().trim();
      return fc.features.find((f) => {
        const p = f.properties || {};
        return [p.place_id, p.id, p.name, p.name_de].some((v) => v && String(v).toLowerCase().trim() === needle);
      }) || null;
    }
    if (type === "forest") return matchFeatureInFc(getForestCollection(), id);
    const mapSource = {
      territory: "territories_1870",
      justizamt: "justizaemter_1870",
      parochie: "parochien_1870",
      geology: "geology_1870",
      dialect: "dialect_zones_1870"
    };
    const key = mapSource[type];
    const fc = key && bundle.polygons && bundle.polygons[key];
    return matchFeatureInFc(fc, id);
  }

  function matchFeatureInFc(fc, id) {
    if (!fc || !Array.isArray(fc.features)) return null;
    const needle = String(id || "").toLowerCase().trim();
    return fc.features.find((f) => {
      const p = f.properties || {};
      const cands = [p.place_id, p.unit_id, p.revier_id, p.zone_id, p.id, p.name_de, p.name_en, p.name, p.short_de, p.justizamt_1870, p.parochie_1870, p.landestheil, p.exclave_group];
      return cands.some((v) => v && String(v).toLowerCase().trim() === needle);
    }) || fc.features.find((f) => {
      const p = f.properties || {};
      const cands = [p.name_de, p.name, p.short_de, p.justizamt_1870, p.parochie_1870, p.landestheil, p.unit_id, p.revier_id, p.zone_id];
      return cands.some((v) => v && String(v).toLowerCase().includes(needle));
    }) || null;
  }

  function highlightEntity(type, id, zoomTo = false) {
    const f = findPolygonFeature(type, id);
    if (f) {
      highlightFeature(f, zoomTo);
      return f;
    }
    return null;
  }

  function clearHighlight() {
    if (highlightLayer && map) {
      map.removeLayer(highlightLayer);
      highlightLayer = null;
    }
  }

  function featureBbox(feature) {
    let bb = bboxCache.get(feature);
    if (bb) return bb;
    let minX = Infinity;
    let minY = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    const scan = (coords) => {
      if (typeof coords[0] === "number") {
        if (coords[0] < minX) minX = coords[0];
        if (coords[0] > maxX) maxX = coords[0];
        if (coords[1] < minY) minY = coords[1];
        if (coords[1] > maxY) maxY = coords[1];
      } else {
        for (const c of coords) scan(c);
      }
    };
    if (feature && feature.geometry && feature.geometry.coordinates) {
      scan(feature.geometry.coordinates);
    }
    bb = [minX, minY, maxX, maxY];
    bboxCache.set(feature, bb);
    return bb;
  }

  function pointInRing(lon, lat, ring) {
    let inside = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const xi = ring[i][0];
      const yi = ring[i][1];
      const xj = ring[j][0];
      const yj = ring[j][1];
      const intersect = ((yi > lat) !== (yj > lat)) &&
        (lon < ((xj - xi) * (lat - yi)) / ((yj - yi) || 1e-12) + xi);
      if (intersect) inside = !inside;
    }
    return inside;
  }

  function pointInPolygonCoords(lon, lat, rings) {
    if (!rings || !rings.length) return false;
    if (!pointInRing(lon, lat, rings[0])) return false;
    for (let i = 1; i < rings.length; i += 1) {
      if (pointInRing(lon, lat, rings[i])) return false;
    }
    return true;
  }

  function pointInFeature(lat, lon, feature) {
    if (!feature || !feature.geometry) return false;
    const bb = featureBbox(feature);
    if (lon < bb[0] || lon > bb[2] || lat < bb[1] || lat > bb[3]) return false;
    const g = feature.geometry;
    if (g.type === "Polygon") return pointInPolygonCoords(lon, lat, g.coordinates);
    if (g.type === "MultiPolygon") {
      for (const poly of g.coordinates) {
        if (pointInPolygonCoords(lon, lat, poly)) return true;
      }
    }
    return false;
  }

  function findContainingInCollection(fc, lat, lon) {
    if (!fc || !Array.isArray(fc.features)) return null;
    for (const f of fc.features) {
      if (pointInFeature(lat, lon, f)) return f;
    }
    return null;
  }

  function collectHitsAtLatLng(latlng) {
    const lat = latlng.lat;
    const lon = latlng.lng;
    const hits = [];

    const flur = findContainingInCollection(bundle.polygons && bundle.polygons.fluren_1870, lat, lon);
    if (flur) {
      const p = flur.properties || {};
      const pid = String(p.place_id || p.id || "");
      hits.push({ type: "place", id: pid, label: p.name || pid, feature: flur });
    }

    const forest = findContainingInCollection(getForestCollection(), lat, lon);
    if (forest) {
      const p = forest.properties || {};
      const fid = String(p.revier_id || p.id || p.name_de || p.name || "");
      hits.push({ type: "forest", id: fid, label: I.pick(p, "name") || p.name || fid, feature: forest });
    }

    const geo = findContainingInCollection(bundle.polygons && bundle.polygons.geology_1870, lat, lon);
    if (geo) {
      const p = geo.properties || {};
      const gid = String(p.unit_id || p.id || p.name_de || p.name || "");
      hits.push({ type: "geology", id: gid, label: I.pick(p, "name") || p.name || gid, feature: geo });
    }

    const dial = findContainingInCollection(bundle.polygons && bundle.polygons.dialect_zones_1870, lat, lon);
    if (dial) {
      const p = dial.properties || {};
      const did = String(p.zone_id || p.unit_id || p.id || p.name_de || p.name || "");
      hits.push({ type: "dialect", id: did, label: I.pick(p, "name") || p.name || did, feature: dial });
    }

    return hits;
  }

  function queryLandscapeAt(lat, lon) {
    const flur = findContainingInCollection(bundle.polygons && bundle.polygons.fluren_1870, lat, lon);
    const geo = findContainingInCollection(bundle.polygons && bundle.polygons.geology_1870, lat, lon);
    const dial = findContainingInCollection(bundle.polygons && bundle.polygons.dialect_zones_1870, lat, lon);
    const terr = findContainingInCollection(bundle.polygons && bundle.polygons.territories_1870, lat, lon);
    const fp = (flur && flur.properties) || {};
    return {
      placeId: fp.place_id || fp.id || null,
      placeName: fp.name || null,
      geology_id: geo && geo.properties ? (geo.properties.unit_id || geo.properties.name_de || "") : "",
      geology: geo && geo.properties ? (I.pick(geo.properties, "name") || geo.properties.name_de || geo.properties.unit_id) : "",
      landuse_class: fp.landuse_class || "",
      toponym_layer: fp.toponym_layer || "",
      dialect_id: dial && dial.properties ? (dial.properties.unit_id || dial.properties.dialect_zone || "") : "",
      dialect: dial && dial.properties ? (I.pick(dial.properties, "name") || dial.properties.name_de || dial.properties.dialect_zone) : "",
      territory: terr && terr.properties ? (terr.properties.landestheil || terr.properties.name_de) : ""
    };
  }

  function refreshTheme() {
    buildBasemaps();
    setMode(currentMode);
    if (activeSpotlight) setSpotlight(activeSpotlight);
  }

  function esc(s) {
    return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  return {
    init,
    setHillshade,
    setContours,
    setOverlayOpacity,
    setMode,
    setBivariateFilter,
    getBivariateCounts,
    setSpotlight,
    clearSpotlight,
    highlightFeature,
    highlightPlace,
    highlightEntity,
    findPolygonFeature,
    clearHighlight,
    collectHitsAtLatLng,
    queryLandscapeAt,
    refreshTheme,
    getMode: () => currentMode
  };
})();
