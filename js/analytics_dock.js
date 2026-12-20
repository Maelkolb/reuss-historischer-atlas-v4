window.REUSS_DOCK = (() => {
  const I = window.REUSS_I18N;
  const S = window.REUSS_SYMBOLOGY;

  let bundle = null;
  let handlers = {};
  let isOpen = false;
  let activeTab = "theses";
  let activeCorrId = null;
  let matrixMode = "geology";
  let transectSource = "preset";
  let customTransect = null;

  function init(atlasBundle, cb) {
    bundle = atlasBundle;
    handlers = cb || {};
    const corrs = (bundle.analytics && bundle.analytics.correlations) || [];
    if (corrs.length) activeCorrId = corrs[0].id;
  }

  function editionUrl(page) {
    const base = (bundle.meta && bundle.meta.edition_base_url) || "https://maelkolb.github.io/Thuringia-digital-edition";
    const num = String(page || "").replace(/[^\d]/g, "");
    return num ? `${base}/seite/${num}.html` : base;
  }

  function open(tab) {
    if (tab) activeTab = tab;
    isOpen = true;
    const dock = document.getElementById("analytics-dock");
    if (dock) dock.hidden = false;
    const stage = document.getElementById("atlas-stage");
    if (stage) stage.classList.add("is-dock-open");
    const btn = document.getElementById("btn-dock-toggle");
    if (btn) {
      btn.setAttribute("aria-expanded", "true");
      btn.classList.add("is-active");
    }
    syncTabButtons();
    render();
    if (handlers.onResize) handlers.onResize();
  }

  function close() {
    isOpen = false;
    const dock = document.getElementById("analytics-dock");
    if (dock) dock.hidden = true;
    const stage = document.getElementById("atlas-stage");
    if (stage) stage.classList.remove("is-dock-open");
    const btn = document.getElementById("btn-dock-toggle");
    if (btn) {
      btn.setAttribute("aria-expanded", "false");
      btn.classList.remove("is-active");
    }
    window.REUSS_LAYERS.hideTransectPoint();
    if (handlers.onResize) handlers.onResize();
  }

  function setTab(tab) {
    activeTab = tab;
    if (!isOpen) open(tab);
    else {
      syncTabButtons();
      render();
    }
  }

  function setCorrId(id) {
    activeCorrId = id;
    if (isOpen && activeTab === "corr") render();
  }

  function setCustomTransect(tr) {
    customTransect = tr;
    if (tr) {
      transectSource = "custom";
      open("transect");
    } else {
      transectSource = "preset";
      if (isOpen && activeTab === "transect") render();
    }
  }

  function syncTabButtons() {
    document.querySelectorAll(".dock-tab").forEach((el) => {
      const on = el.dataset.dock === activeTab;
      el.classList.toggle("is-active", on);
      el.setAttribute("aria-selected", on ? "true" : "false");
    });
  }

  function render() {
    if (!isOpen || !bundle) return;
    const ctxEl = document.getElementById("dock-contextual");
    const bodyEl = document.getElementById("dock-body");
    ctxEl.innerHTML = "";

    if (activeTab === "theses") renderTheses(ctxEl, bodyEl);
    else if (activeTab === "transect") renderTransect(ctxEl, bodyEl);
    else if (activeTab === "corr") renderCorrelation(ctxEl, bodyEl);
    else if (activeTab === "matrix") renderMatrix(ctxEl, bodyEl);
    else if (activeTab === "chrono") renderChronoExport(ctxEl, bodyEl);
  }

  /* Tab 1: Befunde — 6 Statistically Verified Cross-Book Spatial Theses */
  function renderTheses(ctxEl, bodyEl) {
    const theses = (bundle.analytics && bundle.analytics.theses) || [];
    if (!theses.length) {
      bodyEl.innerHTML = `<p style="color:var(--muted)">${esc(I.t("legend_no_data"))}</p>`;
      return;
    }

    bodyEl.innerHTML = `
      <div class="theses-grid">
        ${theses.map((th, idx) => {
          const title = I.pick(th, "title") || th.title || "";
          const summary = I.pick(th, "summary") || th.summary || "";
          const mLabel = I.pick(th, "metric_label") || "";
          const statNote = I.pick(th, "stat_note") || "";
          const pages = Array.isArray(th.pages) ? th.pages : (th.page ? [th.page] : []);
          const pageLinks = pages.slice(0, 3).map((pg) =>
            `<a class="edition-link" href="${esc(editionUrl(pg))}" target="_blank" rel="noopener">${esc(I.t("edition_page"))} ${esc(pg)}</a>`
          ).join(" ");
          return `
            <article class="thesis-row">
              <span class="thesis-num">${esc(th.num || String(idx + 1))}</span>
              <div class="thesis-main">
                <h3 class="thesis-title">${esc(title)}</h3>
                <p class="thesis-summary">${esc(summary)}</p>
                <div class="thesis-foot">
                  ${th.metric_value ? `<span class="thesis-metric">${mLabel ? `${esc(mLabel)}: ` : ""}${esc(th.metric_value)}</span>` : ""}
                  ${statNote ? `<span>${esc(statNote)}</span>` : ""}
                  ${pageLinks}
                </div>
              </div>
              <button type="button" class="thesis-action" data-thesis-idx="${idx}">${esc(I.t("show_on_map"))}</button>
            </article>
          `;
        }).join("")}
      </div>
    `;

    bodyEl.querySelectorAll("[data-thesis-idx]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const th = theses[Number(btn.dataset.thesisIdx)];
        if (th && th.map_action && handlers.onApplyThesisAction) {
          handlers.onApplyThesisAction(th.map_action);
        }
      });
    });
  }

  /* Tab 2: Profilschnitt — 4-Ribbon 86.7 km North–South Geotransect + Custom Live DEM Profiler */
  function renderTransect(ctxEl, bodyEl) {
    if (customTransect) {
      ctxEl.innerHTML = `
        <div class="seg-group">
          <button type="button" class="seg-btn${transectSource === "preset" ? " is-active" : ""}" data-tr-src="preset">${esc(I.t("transect_preset"))}</button>
          <button type="button" class="seg-btn${transectSource === "custom" ? " is-active" : ""}" data-tr-src="custom">${esc(I.t("transect_custom"))}</button>
        </div>
      `;
      ctxEl.querySelectorAll("[data-tr-src]").forEach((btn) => {
        btn.addEventListener("click", () => {
          transectSource = btn.dataset.trSrc;
          render();
        });
      });
    }

    const tr = (transectSource === "custom" && customTransect)
      ? customTransect
      : (bundle.analytics && bundle.analytics.transect);
    const pts = (tr && Array.isArray(tr.points) && tr.points) || [];
    if (!pts.length) {
      bodyEl.innerHTML = `<p style="color:var(--muted)">${esc(I.t("legend_no_data"))}</p>`;
      return;
    }

    const title = I.pick(tr, "title") || I.t("transect_preset");
    const maxKm = Math.max(...pts.map((p) => Number(p.km || 0)), 0.5);
    const maxElev = Math.max(...pts.map((p) => Number(p.elev_m || 0)), 750);
    const minElev = Math.min(150, ...pts.map((p) => Number(p.elev_m || 200))) - 20;

    const W = 940;
    const H = 204;
    const padL = 62;
    const padR = 16;
    const padT = 12;
    const padB = 74;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;

    const xOf = (km) => padL + (Number(km) / maxKm) * plotW;
    const yOf = (e) => padT + plotH - ((Number(e) - minElev) / Math.max(1, maxElev - minElev)) * plotH;

    const lineD = pts.map((p, i) => `${i === 0 ? "M" : "L"}${xOf(p.km).toFixed(1)},${yOf(p.elev_m).toFixed(1)}`).join(" ");
    const areaD = `${lineD} L${xOf(pts[pts.length - 1].km).toFixed(1)},${(padT + plotH).toFixed(1)} L${xOf(pts[0].km).toFixed(1)},${(padT + plotH).toFixed(1)} Z`;

    const rGeoY = padT + plotH + 5;
    const rLuY = rGeoY + 11;
    const rDialY = rLuY + 11;
    const rTopoY = rDialY + 11;

    const segsGeo = [];
    const segsLu = [];
    const segsDial = [];
    const segsTopo = [];

    for (let i = 0; i < pts.length - 1; i += 1) {
      const p = pts[i];
      const x1 = xOf(p.km);
      const x2 = xOf(pts[i + 1].km);
      const w = Math.max(1, x2 - x1 + 0.5);

      const gRaw = p.geology_id || p.geology || "";
      if (gRaw) {
        const gc = S.geologyCategory({ geology_id: gRaw }).color;
        segsGeo.push(`<rect x="${x1.toFixed(1)}" y="${rGeoY}" width="${w.toFixed(1)}" height="8.5" fill="${gc}" opacity="0.88"/>`);
      }
      const luRaw = p.landuse_class || "";
      if (luRaw) {
        const lc = S.landuseCategory({ landuse_class: luRaw }).color;
        segsLu.push(`<rect x="${x1.toFixed(1)}" y="${rLuY}" width="${w.toFixed(1)}" height="8.5" fill="${lc}" opacity="0.88"/>`);
      }
      const dRaw = p.dialect_id || p.dialect || "";
      if (dRaw) {
        const dc = S.dialectCategory({ dialect_id: dRaw }).color;
        segsDial.push(`<rect x="${x1.toFixed(1)}" y="${rDialY}" width="${w.toFixed(1)}" height="8.5" fill="${dc}" opacity="0.88"/>`);
      }
      const tRaw = p.toponym_layer || "";
      if (tRaw) {
        const tc = S.toponymCategory({ toponym_layer: tRaw }).color;
        segsTopo.push(`<rect x="${x1.toFixed(1)}" y="${rTopoY}" width="${w.toFixed(1)}" height="8.5" fill="${tc}" opacity="0.88"/>`);
      }
    }

    const labelled = [];
    let lastX = -80;
    for (const p of pts) {
      if (!p.label) continue;
      const x = xOf(p.km);
      if (x - lastX < 74) continue;
      labelled.push({ ...p, x, y: yOf(p.elev_m) });
      lastX = x;
    }

    const dark = S.isDark();
    const ink = dark ? "#e7e0cf" : "#221f1a";
    const muted = dark ? "#928876" : "#6c6457";
    const rule = dark ? "#38342c" : "#d8cebc";
    const accent = dark ? "#d8a372" : "#743d25";
    const gridTicks = [200, 400, 600, 750].filter((v) => v >= minElev && v <= maxElev + 40);

    bodyEl.innerHTML = `
      <div class="transect-wrap">
        <div class="transect-bar">
          <span><strong>${esc(title)}</strong></span>
          <span id="transect-readout" class="transect-readout">${esc(I.t("transect_hint"))}</span>
        </div>
        <svg id="transect-svg" class="chart-svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid meet">
          ${gridTicks.map((v) => {
            const y = yOf(v).toFixed(1);
            return `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="${rule}" stroke-width="1"/>
                    <text x="${padL - 6}" y="${Number(y) + 3}" text-anchor="end" font-size="9.5" font-family="IBM Plex Mono, monospace" fill="${muted}">${v} m</text>`;
          }).join("")}
          <path d="${areaD}" fill="${accent}" fill-opacity="0.16"/>
          <path d="${lineD}" fill="none" stroke="${accent}" stroke-width="2"/>
          ${segsGeo.join("")}
          ${segsLu.join("")}
          ${segsDial.join("")}
          ${segsTopo.join("")}
          <text x="${padL - 6}" y="${rGeoY + 7}" text-anchor="end" font-size="8.6" fill="${muted}">${esc(I.t("ribbon_geology"))}</text>
          <text x="${padL - 6}" y="${rLuY + 7}" text-anchor="end" font-size="8.6" fill="${muted}">${esc(I.t("ribbon_landuse"))}</text>
          <text x="${padL - 6}" y="${rDialY + 7}" text-anchor="end" font-size="8.6" fill="${muted}">${esc(I.t("ribbon_dialect"))}</text>
          <text x="${padL - 6}" y="${rTopoY + 7}" text-anchor="end" font-size="8.6" fill="${muted}">${esc(I.t("ribbon_toponym"))}</text>
          ${labelled.map((p) => {
            const anchor = p.x < padL + 42 ? "start" : (p.x > W - 82 ? "end" : "middle");
            const shortLbl = String(p.label).replace(/\s*\/\s*Frankenwald/i, "");
            return `
            <line x1="${p.x.toFixed(1)}" y1="${p.y.toFixed(1)}" x2="${p.x.toFixed(1)}" y2="${padT + plotH}" stroke="${muted}" stroke-width="0.75" stroke-dasharray="2 2"/>
            <circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="2.6" fill="${ink}"/>
            <text x="${p.x.toFixed(1)}" y="${H - 12}" text-anchor="${anchor}" font-size="9.8" font-family="Source Serif 4, serif" fill="${ink}">${esc(shortLbl)}</text>
            <text x="${p.x.toFixed(1)}" y="${H - 2}" text-anchor="${anchor}" font-size="8.4" font-family="IBM Plex Mono, monospace" fill="${muted}">${I.fmtDec(p.km, p.km < 10 ? 1 : 0)} km</text>
          `;
          }).join("")}
          <line id="transect-cursor" x1="${padL}" y1="${padT}" x2="${padL}" y2="${rTopoY + 9}" stroke="${ink}" stroke-width="1.2" visibility="hidden"/>
          <circle id="transect-dot" cx="${padL}" cy="${padT}" r="4.1" fill="${accent}" stroke="${ink}" stroke-width="1.2" visibility="hidden"/>
          <rect id="transect-hit" x="${padL}" y="${padT}" width="${plotW}" height="${rTopoY - padT + 10}" fill="transparent" style="cursor:crosshair"/>
        </svg>
      </div>
    `;

    const svg = document.getElementById("transect-svg");
    const hit = document.getElementById("transect-hit");
    const cursor = document.getElementById("transect-cursor");
    const dot = document.getElementById("transect-dot");
    const readout = document.getElementById("transect-readout");
    let hoveredPt = null;

    function nearestByClientX(clientX) {
      const rect = svg.getBoundingClientRect();
      const svgX = ((clientX - rect.left) / Math.max(1, rect.width)) * W;
      const km = Math.max(0, Math.min(maxKm, ((svgX - padL) / plotW) * maxKm));
      let best = pts[0];
      let bestDist = Infinity;
      for (const p of pts) {
        const d = Math.abs(Number(p.km) - km);
        if (d < bestDist) {
          bestDist = d;
          best = p;
        }
      }
      return best;
    }

    hit.addEventListener("mousemove", (ev) => {
      const p = nearestByClientX(ev.clientX);
      hoveredPt = p;
      const cx = xOf(p.km).toFixed(1);
      const cy = yOf(p.elev_m).toFixed(1);
      cursor.setAttribute("x1", cx);
      cursor.setAttribute("x2", cx);
      cursor.setAttribute("visibility", "visible");
      dot.setAttribute("cx", cx);
      dot.setAttribute("cy", cy);
      dot.setAttribute("visibility", "visible");
      const topoLbl = p.toponym_layer ? I.t(S.toponymCategory({ toponym_layer: p.toponym_layer }).i18n).split(" (")[0] : "";
      const geoLbl = p.geology || (p.geology_id ? (I.getLang() === "en" ? S.geologyCategory({ geology_id: p.geology_id }).en : S.geologyCategory({ geology_id: p.geology_id }).de) : "");
      const dialLbl = p.dialect || (p.dialect_id ? (I.getLang() === "en" ? S.dialectCategory({ dialect_id: p.dialect_id }).en : S.dialectCategory({ dialect_id: p.dialect_id }).de) : "");
      const parts = [
        `${I.fmtDec(p.km, 1)} km`,
        `${I.fmtInt(p.elev_m)} m`,
        p.label || "",
        geoLbl,
        dialLbl,
        topoLbl
      ].filter(Boolean);
      readout.textContent = parts.join(" | ");
      window.REUSS_LAYERS.showTransectPoint(p);
      if (p.nearest_place_id) window.REUSS_POLYGONS.highlightPlace(p.nearest_place_id, false);
    });

    hit.addEventListener("mouseleave", () => {
      cursor.setAttribute("visibility", "hidden");
      dot.setAttribute("visibility", "hidden");
      readout.textContent = I.t("transect_hint");
      window.REUSS_LAYERS.hideTransectPoint();
      window.REUSS_POLYGONS.clearHighlight();
    });

    hit.addEventListener("click", () => {
      if (hoveredPt && hoveredPt.nearest_place_id && handlers.onSelectPlace) {
        handlers.onSelectPlace(hoveredPt.nearest_place_id, true);
      }
    });
  }

  /* Tab 3: Korrelation — 7 Bi-Directionally Linked Spatial Scatter Plots */
  function renderCorrelation(ctxEl, bodyEl) {
    const corrs = (bundle.analytics && bundle.analytics.correlations) || [];
    if (!corrs.length) {
      bodyEl.innerHTML = `<p style="color:var(--muted)">${esc(I.t("legend_no_data"))}</p>`;
      return;
    }

    const active = corrs.find((c) => c.id === activeCorrId) || corrs[0];
    activeCorrId = active.id;

    ctxEl.innerHTML = `
      <select id="corr-select" name="corr-select" class="dock-select" aria-label="${esc(I.t("dock_corr"))}">
        ${corrs.map((c) => {
          const lbl = I.pick(c, "title") || `${I.pick(c, "x_label")} × ${I.pick(c, "y_label")}`;
          return `<option value="${esc(c.id)}"${c.id === active.id ? " selected" : ""}>${esc(lbl)}</option>`;
        }).join("")}
      </select>
    `;
    document.getElementById("corr-select").addEventListener("change", (ev) => {
      activeCorrId = ev.target.value;
      if (handlers.onCorrChange) handlers.onCorrChange(activeCorrId);
      render();
    });

    const pts = Array.isArray(active.points) ? active.points.filter((p) => p.x != null && p.y != null) : [];
    const isToponym = active.id === "elev_vs_toponym" || /toponym/i.test(active.id);
    const xs = pts.map((p) => Number(p.x));
    const ys = pts.map((p) => Number(p.y));
    const minX = xs.length ? Math.min(...xs) : 0;
    const maxX = xs.length ? Math.max(...xs) : 1;
    const minY = isToponym ? 0.5 : (ys.length ? Math.min(...ys) : 0);
    const maxY = isToponym ? 3.5 : (ys.length ? Math.max(...ys) : 1);
    const spanX = Math.max(1e-6, maxX - minX);
    const spanY = Math.max(1e-6, maxY - minY);

    const W = 620;
    const H = 196;
    const padL = isToponym ? 74 : 54;
    const padR = 16;
    const padT = 14;
    const padB = 34;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const xOf = (v) => padL + ((Number(v) - minX) / spanX) * plotW;
    const yOf = (v) => padT + plotH - ((Number(v) - minY) / spanY) * plotH;

    const reg = active.slope != null && active.intercept != null
      ? { slope: Number(active.slope), intercept: Number(active.intercept) }
      : computeRegression(pts);
    const dark = S.isDark();
    const rule = dark ? "#38342c" : "#d8cebc";
    const muted = dark ? "#928876" : "#6c6457";
    const ink = dark ? "#e7e0cf" : "#221f1a";

    const regLine = reg
      ? `<line x1="${xOf(minX).toFixed(1)}" y1="${yOf(Math.max(minY, Math.min(maxY, reg.slope * minX + reg.intercept))).toFixed(1)}" x2="${xOf(maxX).toFixed(1)}" y2="${yOf(Math.max(minY, Math.min(maxY, reg.slope * maxX + reg.intercept))).toFixed(1)}" stroke="${ink}" stroke-width="1.3" stroke-dasharray="4 3" opacity="0.72"/>`
      : "";

    const yTicksHtml = isToponym
      ? [
          [1, I.getLang() === "de" ? "Slawisch" : "Slavic"],
          [2, I.getLang() === "de" ? "Altdeutsch" : "Old German"],
          [3, I.getLang() === "de" ? "Rodung" : "Clearing"]
        ].map(([yv, lbl]) => `
          <line x1="${padL}" y1="${yOf(yv).toFixed(1)}" x2="${W - padR}" y2="${yOf(yv).toFixed(1)}" stroke="${rule}" stroke-width="1" stroke-dasharray="2 3"/>
          <text x="${padL - 6}" y="${(yOf(yv) + 3.5).toFixed(1)}" text-anchor="end" font-size="9.5" fill="${muted}">${esc(lbl)}</text>
        `).join("")
      : `
          <text x="${padL - 6}" y="${padT + 8}" text-anchor="end" font-size="9.5" font-family="IBM Plex Mono, monospace" fill="${muted}">${I.fmtDec(maxY, maxY < 10 ? 1 : 0)}</text>
          <text x="${padL - 6}" y="${padT + plotH}" text-anchor="end" font-size="9.5" font-family="IBM Plex Mono, monospace" fill="${muted}">${I.fmtDec(minY, minY < 10 ? 1 : 0)}</text>
        `;

    const insightText = I.pick(active, "insight") || I.pick(active, "note") || I.t("corr_hover_hint");

    bodyEl.innerHTML = `
      <div class="scatter-layout">
        <svg id="scatter-svg" class="chart-svg" viewBox="0 0 ${W} ${H}">
          <line x1="${padL}" y1="${padT + plotH}" x2="${W - padR}" y2="${padT + plotH}" stroke="${rule}" stroke-width="1"/>
          <line x1="${padL}" y1="${padT}" x2="${padL}" y2="${padT + plotH}" stroke="${rule}" stroke-width="1"/>
          <text x="${padL + plotW / 2}" y="${H - 5}" text-anchor="middle" font-size="10.5" fill="${muted}">${esc(I.pick(active, "x_label"))}</text>
          ${isToponym ? "" : `<text x="14" y="${padT + plotH / 2}" text-anchor="middle" font-size="10.5" fill="${muted}" transform="rotate(-90 14 ${padT + plotH / 2})">${esc(I.pick(active, "y_label"))}</text>`}
          <text x="${padL}" y="${padT + plotH + 14}" font-size="9.5" font-family="IBM Plex Mono, monospace" fill="${muted}">${I.fmtDec(minX, minX < 10 ? 1 : 0)}</text>
          <text x="${W - padR}" y="${padT + plotH + 14}" text-anchor="end" font-size="9.5" font-family="IBM Plex Mono, monospace" fill="${muted}">${I.fmtDec(maxX, maxX < 10 ? 1 : 0)}</text>
          ${yTicksHtml}
          ${regLine}
          ${pts.map((p, idx) => {
            const tc = S.TERRITORY_COLORS[S.territoryKey({ landestheil: p.landestheil })] || S.TERRITORY_COLORS.gera;
            const col = dark ? tc.darkStroke : tc.stroke;
            const jitter = isToponym ? (((idx % 9) - 4) * 0.055) : 0;
            const yLabelVal = isToponym ? (I.pick(p, "group") || p.y) : p.y;
            return `<circle class="scatter-dot" tabindex="0" role="button" aria-label="${esc(p.name)}" data-place-id="${esc(p.place_id)}" data-name="${esc(p.name)}" data-x="${p.x}" data-y="${esc(String(yLabelVal))}" cx="${xOf(p.x).toFixed(1)}" cy="${yOf(Number(p.y) + jitter).toFixed(1)}" r="4.1" fill="${col}" fill-opacity="0.78" stroke="${ink}" stroke-width="0.6" style="cursor:pointer"/>`;
          }).join("")}
        </svg>
        <div class="scatter-meta">
          <div class="stat-pair"><span>${esc(I.t("corr_r"))}</span><strong class="mono-num">${I.fmtDec(active.r, 3)}</strong></div>
          ${active.rho != null ? `<div class="stat-pair"><span>${esc(I.t("corr_rho"))}</span><strong class="mono-num">${I.fmtDec(active.rho, 3)}</strong></div>` : ""}
          ${active.p_value != null ? `<div class="stat-pair"><span>${esc(I.t("corr_p"))}</span><strong class="mono-num">${esc(I.fmtPValue(active.p_value))}</strong></div>` : ""}
          <div class="stat-pair"><span>${esc(I.t("corr_n"))}</span><strong class="mono-num">${I.fmtInt(active.n || pts.length)}</strong></div>
          <div id="scatter-hover-info" data-default-insight="${esc(insightText)}" style="color:var(--ink-2);font-size:11.8px;line-height:1.42">${esc(insightText)}</div>
          <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:auto;font-size:11.2px">
            <span class="legend-row"><span class="legend-swatch" style="background:${S.TERRITORY_COLORS.gera.stroke}"></span>Gera</span>
            <span class="legend-row"><span class="legend-swatch" style="background:${S.TERRITORY_COLORS.schleiz.stroke}"></span>Schleiz</span>
            <span class="legend-row"><span class="legend-swatch" style="background:${S.TERRITORY_COLORS.lobenstein.stroke}"></span>Lobenstein</span>
          </div>
        </div>
      </div>
    `;

    const infoEl = document.getElementById("scatter-hover-info");
    bodyEl.querySelectorAll(".scatter-dot").forEach((dot) => {
      const activateHover = () => {
        dot.setAttribute("r", "6.4");
        const pid = dot.dataset.placeId;
        const yDisp = Number.isNaN(Number(dot.dataset.y)) ? dot.dataset.y : I.fmtDec(dot.dataset.y, 1);
        infoEl.innerHTML = `<strong>${esc(dot.dataset.name)}</strong><br><span class="mono-num">${I.fmtDec(dot.dataset.x, 1)} | ${esc(yDisp)}</span>`;
        if (pid) window.REUSS_POLYGONS.highlightPlace(pid, false);
      };
      const clearDot = () => {
        dot.setAttribute("r", "4.1");
        infoEl.textContent = infoEl.dataset.defaultInsight || I.t("corr_hover_hint");
        window.REUSS_POLYGONS.clearHighlight();
      };
      const openDot = () => {
        const pid = dot.dataset.placeId;
        if (pid && handlers.onSelectPlace) handlers.onSelectPlace(pid, true);
      };
      dot.addEventListener("mouseenter", activateHover);
      dot.addEventListener("focus", activateHover);
      dot.addEventListener("mouseleave", clearDot);
      dot.addEventListener("blur", clearDot);
      dot.addEventListener("click", openDot);
      dot.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" || ev.key === " ") {
          ev.preventDefault();
          openDot();
        }
      });
    });
  }

  /* Bi-directional brushing from map Flur hover -> scatter plot dot */
  function brushPlace(placeId) {
    if (!isOpen || activeTab !== "corr") return;
    const svg = document.getElementById("scatter-svg");
    const infoEl = document.getElementById("scatter-hover-info");
    if (!svg) return;
    svg.querySelectorAll(".scatter-dot").forEach((dot) => {
      const match = dot.dataset.placeId === String(placeId);
      dot.classList.toggle("is-brushed", match);
      dot.setAttribute("r", match ? "6.6" : "4.1");
      if (match && infoEl) {
        const yDisp = Number.isNaN(Number(dot.dataset.y)) ? dot.dataset.y : I.fmtDec(dot.dataset.y, 1);
        infoEl.innerHTML = `<strong>${esc(dot.dataset.name)}</strong><br><span class="mono-num">${I.fmtDec(dot.dataset.x, 1)} | ${esc(yDisp)}</span>`;
      }
    });
  }

  function clearBrush() {
    if (!isOpen || activeTab !== "corr") return;
    const svg = document.getElementById("scatter-svg");
    const infoEl = document.getElementById("scatter-hover-info");
    if (!svg) return;
    svg.querySelectorAll(".scatter-dot.is-brushed").forEach((dot) => {
      dot.classList.remove("is-brushed");
      dot.setAttribute("r", "4.1");
    });
    if (infoEl) infoEl.textContent = infoEl.dataset.defaultInsight || I.t("corr_hover_hint");
  }

  function computeRegression(pts) {
    if (pts.length < 2) return null;
    const n = pts.length;
    const mx = pts.reduce((a, p) => a + Number(p.x), 0) / n;
    const my = pts.reduce((a, p) => a + Number(p.y), 0) / n;
    let num = 0;
    let den = 0;
    for (const p of pts) {
      const dx = Number(p.x) - mx;
      num += dx * (Number(p.y) - my);
      den += dx * dx;
    }
    if (den === 0) return null;
    const slope = num / den;
    return { slope, intercept: my - slope * mx };
  }

  /* Tab 4: Kreuztabelle — Geognosie (8) | Landestheile (3) | Justizämter (8) */
  function renderMatrix(ctxEl, bodyEl) {
    ctxEl.innerHTML = `
      <div class="seg-group">
        <button type="button" class="seg-btn${matrixMode === "geology" ? " is-active" : ""}" data-mat="geology">${esc(I.t("matrix_geology"))}</button>
        <button type="button" class="seg-btn${matrixMode === "landestheil" ? " is-active" : ""}" data-mat="landestheil">${esc(I.t("matrix_landestheil"))}</button>
        <button type="button" class="seg-btn${matrixMode === "justizamt" ? " is-active" : ""}" data-mat="justizamt">${esc(I.t("matrix_justizamt"))}</button>
      </div>
    `;
    ctxEl.querySelectorAll("[data-mat]").forEach((btn) => {
      btn.addEventListener("click", () => {
        matrixMode = btn.dataset.mat;
        render();
      });
    });

    if (matrixMode === "geology") {
      const rows = (bundle.analytics && bundle.analytics.by_geology) || [];
      if (!rows.length) {
        bodyEl.innerHTML = `<p style="color:var(--muted)">${esc(I.t("legend_no_data"))}</p>`;
        return;
      }
      const maxDens = Math.max(...rows.map((r) => Number(r.pop_density_km2 || 0)), 1);
      bodyEl.innerHTML = `
        <table class="data-table">
          <thead>
            <tr>
              <th>${esc(I.t("col_unit"))}</th>
              <th class="num">${esc(I.t("col_fluren"))}</th>
              <th class="num">${esc(I.t("col_elev"))}</th>
              <th class="num">${esc(I.t("col_forest"))}</th>
              <th class="num">${esc(I.t("col_pop"))}</th>
              <th class="num">${esc(I.t("col_density"))}</th>
              <th class="num">${esc(I.t("col_growth"))}</th>
              <th class="num">${esc(I.t("col_slavic"))}</th>
              <th class="num">${esc(I.t("col_livestock"))}</th>
              <th class="num">${esc(I.t("col_economy"))}</th>
            </tr>
          </thead>
          <tbody>
            ${rows.map((r) => {
              const name = I.pick(r, "name") || r.name_de || r.unit_id;
              const dens = Number(r.pop_density_km2 || 0);
              const bw = Math.max(4, Math.round((dens / maxDens) * 52));
              const col = r.color || S.geologyCategory({ unit_id: r.unit_id, name_de: r.name_de }).color;
              return `
                <tr tabindex="0" role="button" data-mat-type="geology" data-mat-id="${esc(r.unit_id || name)}">
                  <td><span class="unit-dot" style="background:${col}"></span><strong>${esc(name)}</strong></td>
                  <td class="num">${I.fmtInt(r.fluren_count)}</td>
                  <td class="num">${I.fmtInt(r.mean_elev_m)}</td>
                  <td class="num">${r.forest_pct != null ? `${I.fmtDec(r.forest_pct, 0)} %` : "–"}</td>
                  <td class="num">${I.fmtInt(r.pop_1867)}</td>
                  <td class="num"><span class="bar-cell"><span class="inline-bar" style="width:${bw}px;background:${col}"></span><span>${I.fmtDec(dens, 0)}</span></span></td>
                  <td class="num">${r.mean_growth_pct != null ? I.fmtPct(r.mean_growth_pct) : "–"}</td>
                  <td class="num">${r.slavic_pct != null ? `${I.fmtDec(r.slavic_pct, 0)} %` : "–"}</td>
                  <td class="num">${r.livestock_per_100 != null ? I.fmtInt(r.livestock_per_100) : "–"}</td>
                  <td class="num">${I.fmtInt(r.mining_sites || 0)} / ${I.fmtInt(r.mills_count || 0)}</td>
                </tr>
              `;
            }).join("")}
          </tbody>
        </table>
      `;
    } else {
      const tm = (bundle.analytics && bundle.analytics.territorial_matrix) || {};
      const rows = matrixMode === "landestheil" ? (tm.by_landestheil || []) : (tm.by_justizamt || []);
      if (!rows.length) {
        bodyEl.innerHTML = `<p style="color:var(--muted)">${esc(I.t("legend_no_data"))}</p>`;
        return;
      }
      const maxPop = Math.max(...rows.map((r) => Number(r.pop_1867 || 0)), 1);
      const entityType = matrixMode === "landestheil" ? "territory" : "justizamt";
      bodyEl.innerHTML = `
        <table class="data-table">
          <thead>
            <tr>
              <th>${esc(I.t("col_unit"))}</th>
              <th class="num">${esc(I.t("col_fluren"))}</th>
              <th class="num">${esc(I.t("col_elev"))}</th>
              <th class="num">${esc(I.t("col_forest"))}</th>
              <th class="num">${esc(I.t("col_pop"))}</th>
              <th class="num">${esc(I.t("col_density"))}</th>
              <th class="num">${esc(I.t("col_growth"))}</th>
              <th class="num">${esc(I.t("col_slavic"))}</th>
              <th class="num">${esc(I.t("col_livestock"))}</th>
              <th class="num">${esc(I.t("col_economy"))}</th>
            </tr>
          </thead>
          <tbody>
            ${rows.map((r) => {
              const name = r.name || r.landestheil || r.justizamt || r.unit;
              const pop = Number(r.pop_1867 || 0);
              const bw = Math.max(4, Math.round((pop / maxPop) * 56));
              const col = entityType === "territory"
                ? (S.TERRITORY_COLORS[S.territoryKey({ landestheil: name })] || S.TERRITORY_COLORS.gera).fill
                : S.justizamtStyle(name).fill;
              return `
                <tr tabindex="0" role="button" data-mat-type="${entityType}" data-mat-id="${esc(name)}">
                  <td><span class="unit-dot" style="background:${col}"></span><strong>${esc(name)}</strong></td>
                  <td class="num">${I.fmtInt(r.fluren_count ?? r.villages_count ?? r.places)}</td>
                  <td class="num">${I.fmtInt(r.mean_elev_m ?? r.mean_elevation_m)}</td>
                  <td class="num">${r.forest_pct != null ? `${I.fmtDec(r.forest_pct, 1)} %` : "–"}</td>
                  <td class="num"><span class="bar-cell"><span class="inline-bar" style="width:${bw}px;background:${col}"></span><span>${I.fmtInt(pop)}</span></span></td>
                  <td class="num">${r.pop_density_km2 != null ? I.fmtDec(r.pop_density_km2, 0) : "–"}</td>
                  <td class="num">${r.pop_growth_pct != null ? I.fmtPct(r.pop_growth_pct) : "–"}</td>
                  <td class="num">${r.slavic_pct != null ? `${I.fmtDec(r.slavic_pct, 0)} %` : "–"}</td>
                  <td class="num">${r.livestock_per_100 != null ? I.fmtDec(r.livestock_per_100, 0) : "–"}</td>
                  <td class="num">${I.fmtInt(r.mining_sites ?? 0)} / ${I.fmtInt(r.mills_count ?? 0)}</td>
                </tr>
              `;
            }).join("")}
          </tbody>
        </table>
      `;
    }

    bodyEl.querySelectorAll("tbody tr").forEach((tr) => {
      const openRow = () => {
        if (handlers.onSelectEntity) {
          handlers.onSelectEntity({ type: tr.dataset.matType, id: tr.dataset.matId, zoomTo: true });
        }
      };
      tr.addEventListener("click", openRow);
      tr.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" || ev.key === " ") {
          ev.preventDefault();
          openRow();
        }
      });
    });
  }

  /* Tab 5: Chronologie & Export — Interactive 999–1870 Stacked Event Histogram + Regional + 12 Pure-1870 Exports */
  function renderChronoExport(ctxEl, bodyEl) {
    const rawHist = (bundle.analytics && bundle.analytics.event_histogram) || {};
    const hist = Array.isArray(rawHist) ? rawHist : (Array.isArray(rawHist.bins) ? rawHist.bins : []);
    const catDefs = Array.isArray(rawHist.categories) && rawHist.categories.length
      ? rawHist.categories
      : ["war", "disaster", "territorial", "church", "settlement", "economy"].map((id) => ({
          id,
          label_de: I.t(`ev_${id}`),
          label_en: I.t(`ev_${id}`),
          color: S.EVENT_CAT_COLORS[id]
        }));
    const regional = (bundle.analytics && bundle.analytics.regional_records) || [];

    const dark = S.isDark();
    const ink = dark ? "#e7e0cf" : "#221f1a";
    const muted = dark ? "#928876" : "#6c6457";
    const rule = dark ? "#38342c" : "#d8cebc";

    const W = 460;
    const H = 174;
    const padL = 32;
    const padR = 8;
    const padT = 22;
    const padB = 34;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;

    const maxTotal = Math.max(...hist.map((b) => Number(b.total || catDefs.reduce((a, c) => a + Number((b.counts && b.counts[c.id]) || b[c.id] || 0), 0))), 1);
    const stepW = hist.length ? plotW / hist.length : plotW;
    const barW = Math.max(9, stepW * 0.72);

    const barsSvg = hist.map((b, idx) => {
      const x = padL + idx * stepW + (stepW - barW) / 2;
      const startY = b.year_start ?? b.start ?? 999;
      const endY = b.year_end ?? b.end ?? 1870;
      const label = I.pick(b, "label") || b.label || `${startY}–${endY}`;
      let acc = 0;
      const segs = catDefs.map((cat) => {
        const v = Number((b.counts && b.counts[cat.id]) ?? b[cat.id] ?? 0);
        if (v <= 0) return "";
        const h = (v / maxTotal) * plotH;
        const y = padT + plotH - ((acc + v) / maxTotal) * plotH;
        acc += v;
        return `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${Math.max(1, h).toFixed(1)}" fill="${cat.color || S.EVENT_CAT_COLORS[cat.id]}"/>`;
      }).join("");
      const total = Number(b.total || acc);
      const topY = padT + plotH - (total / maxTotal) * plotH;
      const showTick = hist.length <= 10 || idx % 2 === 0 || idx === hist.length - 1;
      return `
        <g class="hist-bar-group" tabindex="0" role="button" aria-label="${esc(label)}: ${total}" data-era-start="${startY}" data-era-end="${endY}">
          <rect class="hist-bar-bg" x="${(padL + idx * stepW).toFixed(1)}" y="${padT}" width="${stepW.toFixed(1)}" height="${plotH + 4}" fill="transparent"/>
          ${segs}
          ${total > 0 ? `<text x="${(x + barW / 2).toFixed(1)}" y="${(topY - 4).toFixed(1)}" text-anchor="middle" font-size="8" font-family="IBM Plex Mono, monospace" fill="${muted}">${total}</text>` : ""}
          ${showTick ? `<text x="${(x + barW / 2).toFixed(1)}" y="${padT + plotH + 13}" text-anchor="middle" font-size="8" font-family="IBM Plex Mono, monospace" fill="${ink}">${esc(String(startY))}</text>
          <text x="${(x + barW / 2).toFixed(1)}" y="${padT + plotH + 23}" text-anchor="middle" font-size="7.4" font-family="IBM Plex Mono, monospace" fill="${muted}">–${esc(String(endY).slice(-2))}</text>` : ""}
        </g>
      `;
    }).join("");

    const exportItems = [
      ["fluren_1870", "fluren_1870_organic.geojson", "177 Ortsfluren (1870)"],
      ["territories_1870", "territories_1870.geojson", "Landestheile & Exklaven (1870)"],
      ["justizaemter_1870", "justizaemter_1870.geojson", "8 Justizämter (1870)"],
      ["parochien_1870", "parochien_1870.geojson", "70 Parochien / Kirchspiele (1870)"],
      ["geology_1870", "geology_1870.geojson", "8 Geognostische Formationen"],
      ["forests_organic_1870", "forests_organic_1870.geojson", "26 Forstreviere (1870)"],
      ["dialect_zones_1870", "dialect_zones_1870.geojson", "3 Mundart- & Hausformenzonen"],
      ["contours_50m", "contours_50m.geojson", "50-m-Höhenlinien"],
      ["rivers_watershed", "rivers_watershed.geojson", "Gewässer, Teiche & Wasserscheide"],
      ["transport_1870", "transport_1870.geojson", "Chausseen & Eisenbahnen (1870)"],
      ["parish_links", "parish_links_1870.geojson", "Parochie-Filial-Netz (1870)"],
      ["thematic_points", "thematic_points_1870.geojson", "Alle 10 thematischen Punktschichten"]
    ];

    bodyEl.innerHTML = `
      <div class="chrono-grid">
        <div class="chrono-col">
          <h3>${esc(I.t("chrono_hist_title"))}</h3>
          <svg class="hist-svg" viewBox="0 0 ${W} ${H}" aria-label="${esc(I.t("chrono_hist_title"))}">
            <line x1="${padL}" y1="${padT + plotH}" x2="${W - padR}" y2="${padT + plotH}" stroke="${rule}" stroke-width="1"/>
            <line x1="${padL}" y1="${padT}" x2="${padL}" y2="${padT + plotH}" stroke="${rule}" stroke-width="1"/>
            <text x="${padL - 4}" y="${padT + 3}" text-anchor="end" font-size="8.5" font-family="IBM Plex Mono, monospace" fill="${muted}">${maxTotal}</text>
            <text x="${padL - 4}" y="${padT + plotH}" text-anchor="end" font-size="8.5" font-family="IBM Plex Mono, monospace" fill="${muted}">0</text>
            ${barsSvg}
          </svg>
          <div class="hist-legend">
            ${catDefs.map((c) => `<span class="legend-row"><span class="legend-swatch" style="background:${c.color || S.EVENT_CAT_COLORS[c.id]};width:9px;height:9px"></span><span>${esc(I.pick(c, "label") || I.t(`ev_${c.id}`))}</span></span>`).join("")}
          </div>
        </div>

        <div class="chrono-col">
          <h3>${esc(I.t("chrono_regional_title"))} (${I.fmtInt(regional.length)})</h3>
          <div class="regional-list">
            ${regional.slice(0, 32).map((r) => {
              const pg = r.page || (Array.isArray(r.pages) ? r.pages[0] : "");
              return `
                <div class="regional-item">
                  <strong>${esc(I.pick(r, "title") || r.topic || r.domain || "")}</strong>
                  ${pg ? ` <a class="edition-link" href="${esc(r.edition_url || editionUrl(pg))}" target="_blank" rel="noopener">${esc(I.t("edition_page"))} ${esc(pg)}</a>` : ""}
                  <div>${esc(r.quote || r.text || r.summary || "")}</div>
                </div>
              `;
            }).join("") || `<p style="color:var(--muted)">${esc(I.t("legend_no_data"))}</p>`}
          </div>
        </div>

        <div class="chrono-col">
          <h3>${esc(I.t("chrono_export_title"))}</h3>
          <div class="export-links">
            ${exportItems.map(([key, fname, lbl]) => `
              <button type="button" class="export-btn" data-export-key="${esc(key)}" data-export-file="${esc(fname)}">
                <span>${esc(lbl)}</span>
                <span class="mono-num">GeoJSON</span>
              </button>
            `).join("")}
            <button type="button" class="export-btn" data-export-key="bundle" data-export-file="reuss_1870_atlas_v4.json">
              <span>${esc(I.t("download_bundle"))}</span>
              <span class="mono-num">JSON</span>
            </button>
          </div>
        </div>
      </div>
    `;

    bodyEl.querySelectorAll(".hist-bar-group").forEach((g) => {
      const trigger = () => {
        const a = Number(g.dataset.eraStart);
        const b = Number(g.dataset.eraEnd);
        if (!Number.isNaN(a) && !Number.isNaN(b) && handlers.onFilterEra) {
          handlers.onFilterEra(a, b);
        }
      };
      g.addEventListener("click", trigger);
      g.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" || ev.key === " ") {
          ev.preventDefault();
          trigger();
        }
      });
    });

    bodyEl.querySelectorAll("[data-export-key]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const payload = buildExportPayload(btn.dataset.exportKey);
        if (!payload) return;
        downloadJson(btn.dataset.exportFile, payload);
      });
    });
  }

  function buildExportPayload(key) {
    if (key === "bundle") return bundle;
    if (bundle.polygons && bundle.polygons[key]) return bundle.polygons[key];
    if (key === "forests_organic_1870" && bundle.polygons && bundle.polygons.forests_1870) return bundle.polygons.forests_1870;
    if (key === "contours_50m") return (bundle.basemap && bundle.basemap.contours_50m) || null;
    if (key === "transport_1870") return (bundle.basemap && bundle.basemap.transport_1870) || null;
    if (key === "parish_links") return (bundle.basemap && bundle.basemap.parish_links) || null;
    if (key === "rivers_watershed") {
      const bm = bundle.basemap || {};
      return {
        type: "FeatureCollection",
        features: [
          ...((bm.rivers && bm.rivers.features) || []),
          ...((bm.ponds && bm.ponds.features) || []),
          ...((bm.watershed && bm.watershed.features) || [])
        ]
      };
    }
    if (key === "thematic_points") {
      const features = [];
      for (const [layerId, recs] of Object.entries(bundle.point_layers || {})) {
        for (const r of (recs || [])) {
          const pl = r.place_id && bundle.places && bundle.places[r.place_id];
          const lat = r.lat ?? (pl && pl.lat);
          const lon = r.lon ?? (pl && pl.lon);
          if (lat == null || lon == null) continue;
          features.push({
            type: "Feature",
            geometry: { type: "Point", coordinates: [Number(lon), Number(lat)] },
            properties: { ...r, layer_id: layerId }
          });
        }
      }
      return { type: "FeatureCollection", features };
    }
    return null;
  }

  function downloadJson(filename, obj) {
    const blob = new Blob([JSON.stringify(obj, null, 2)], { type: "application/geo+json;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1200);
  }

  function esc(s) {
    return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  return {
    init,
    open,
    close,
    setTab,
    setCorrId,
    setCustomTransect,
    brushPlace,
    clearBrush,
    render,
    isOpen: () => isOpen,
    getTab: () => activeTab
  };
})();
