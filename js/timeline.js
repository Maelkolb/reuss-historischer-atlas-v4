window.REUSS_TIMELINE = (() => {
  const I = window.REUSS_I18N;

  let onChange = null;
  let minY = 999;
  let maxY = 1870;
  let playing = false;
  let timer = null;
  let pinnedVisible = false;

  const MIN_BOUND = 999;
  const MAX_BOUND = 1870;

  function init(cb) {
    onChange = cb;

    const inpMin = document.getElementById("year-min");
    const inpMax = document.getElementById("year-max");
    const playBtn = document.getElementById("btn-timeline-play");

    if (inpMin && inpMax) {
      const syncFromInputs = () => {
        stopPlay();
        let a = Number(inpMin.value);
        let b = Number(inpMax.value);
        if (a > b) [a, b] = [b, a];
        setRange(a, b, true);
      };
      inpMin.addEventListener("input", syncFromInputs);
      inpMax.addEventListener("input", syncFromInputs);
    }

    if (playBtn) {
      playBtn.addEventListener("click", () => {
        if (playing) stopPlay();
        else startPlay();
      });
    }

    document.querySelectorAll(".era-btn[data-era]").forEach((btn) => {
      btn.addEventListener("click", () => {
        stopPlay();
        const [a, b] = btn.dataset.era.split("-").map(Number);
        if (!Number.isNaN(a) && !Number.isNaN(b)) {
          setRange(a, b, true);
        }
      });
    });

    syncDom();
  }

  function setRange(a, b, emit = false) {
    minY = Math.max(MIN_BOUND, Math.min(MAX_BOUND, Number(a)));
    maxY = Math.max(MIN_BOUND, Math.min(MAX_BOUND, Number(b)));
    if (minY > maxY) [minY, maxY] = [maxY, minY];
    syncDom();
    if (emit && onChange) onChange(minY, maxY);
  }

  function syncDom() {
    const inpMin = document.getElementById("year-min");
    const inpMax = document.getElementById("year-max");
    const readout = document.getElementById("timeline-readout");
    const fill = document.getElementById("timeline-fill");

    if (inpMin) inpMin.value = String(minY);
    if (inpMax) inpMax.value = String(maxY);
    if (readout) readout.textContent = `${minY}–${maxY}`;
    if (fill) {
      const span = MAX_BOUND - MIN_BOUND;
      const leftPct = ((minY - MIN_BOUND) / span) * 100;
      const rightPct = ((MAX_BOUND - maxY) / span) * 100;
      fill.style.left = `${leftPct.toFixed(2)}%`;
      fill.style.right = `${rightPct.toFixed(2)}%`;
    }

    const activeEra = `${minY}-${maxY}`;
    document.querySelectorAll(".era-btn[data-era]").forEach((btn) => {
      btn.classList.toggle("is-active", btn.dataset.era === activeEra);
    });

    updatePlayButton();
  }

  function updatePlayButton() {
    const playBtn = document.getElementById("btn-timeline-play");
    const playLbl = document.getElementById("timeline-play-label");
    const playIcon = document.getElementById("timeline-play-icon");
    if (playBtn) playBtn.setAttribute("aria-pressed", String(playing));
    if (playLbl) playLbl.textContent = I.t(playing ? "timeline_pause_short" : "timeline_play_short");
    if (playIcon) {
      playIcon.innerHTML = playing
        ? '<rect x="3" y="2.5" width="3" height="9" fill="currentColor"/><rect x="8" y="2.5" width="3" height="9" fill="currentColor"/>'
        : '<polygon points="3,2 12,7 3,12" fill="currentColor"/>';
    }
  }

  function startPlay() {
    playing = true;
    pinnedVisible = true;
    setVisible(true);
    if (maxY >= MAX_BOUND || maxY <= minY + 10) {
      minY = MIN_BOUND;
      maxY = 1100;
      syncDom();
      if (onChange) onChange(minY, maxY);
    } else {
      updatePlayButton();
    }
    const reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const stepMs = reduced ? 900 : 420;
    const stepYears = 35;

    timer = window.setInterval(() => {
      if (maxY >= MAX_BOUND) {
        stopPlay();
        return;
      }
      maxY = Math.min(MAX_BOUND, maxY + stepYears);
      syncDom();
      if (onChange) onChange(minY, maxY);
    }, stepMs);
  }

  function stopPlay() {
    playing = false;
    if (timer) {
      window.clearInterval(timer);
      timer = null;
    }
    updatePlayButton();
  }

  function setVisible(show) {
    const bar = document.getElementById("timeline-bar");
    if (!bar) return;
    const shouldShow = Boolean(show || pinnedVisible || minY > MIN_BOUND || maxY < MAX_BOUND);
    bar.hidden = !shouldShow;
    if (window.REUSS_LAYERS && window.REUSS_LAYERS.updateGraticule) {
      requestAnimationFrame(() => window.REUSS_LAYERS.updateGraticule());
    }
  }

  function pinVisible(flag) {
    pinnedVisible = Boolean(flag);
    setVisible(pinnedVisible);
  }

  function refreshLang() {
    updatePlayButton();
  }

  return {
    init,
    setRange,
    setVisible,
    pinVisible,
    stopPlay,
    refreshLang,
    getRange: () => [minY, maxY]
  };
})();
