window.REUSS_SYMBOLOGY = (() => {
  function isDark() {
    const explicit = document.documentElement.getAttribute("data-theme");
    if (explicit === "dark") return true;
    if (explicit === "light") return false;
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
  }

  const RELIEF_BANDS = {
    light: ["#f0e9db", "#e7decb", "#ddd2bb", "#d1c4a9", "#c4b495", "#b5a281"],
    dark: ["#1e1c18", "#24211c", "#2a2620", "#312c24", "#393228", "#433a2d"]
  };

  function reliefColor(props) {
    const pal = isDark() ? RELIEF_BANDS.dark : RELIEF_BANDS.light;
    const elev = Number(props.elev_min ?? props.min_m ?? props.elevation_m ?? props.band_min ?? 200);
    if (elev < 300) return pal[0];
    if (elev < 400) return pal[1];
    if (elev < 500) return pal[2];
    if (elev < 600) return pal[3];
    if (elev < 700) return pal[4];
    return pal[5];
  }

  const TERRITORY_COLORS = {
    gera: { fill: "#c48479", band: "#c48479", stroke: "#843f36", darkFill: "#9a5d52", darkBand: "#c27f74", darkStroke: "#dca095" },
    lichtenberg: { fill: "#cf9a80", band: "#cf9a80", stroke: "#93553a", darkFill: "#a6745c", darkBand: "#cc967c", darkStroke: "#e4b39c" },
    reichenfels: { fill: "#a386a4", band: "#a386a4", stroke: "#654867", darkFill: "#7e6580", darkBand: "#a88ca8", darkStroke: "#c9b0c9" },
    schleiz: { fill: "#c6ab5e", band: "#c6ab5e", stroke: "#826924", darkFill: "#97803d", darkBand: "#c9b065", darkStroke: "#e1cc88" },
    lobenstein: { fill: "#7d996e", band: "#7d996e", stroke: "#435e36", darkFill: "#5c774e", darkBand: "#82a072", darkStroke: "#a7c397" }
  };

  function territoryKey(props) {
    const raw = String(props.exclave_group || props.unit_id || props.id || props.landestheil || props.name_de || props.name || "").toLowerCase();
    if (raw.includes("lichtenberg") || (raw.includes("triebes") && raw.includes("exkl"))) return "lichtenberg";
    if (raw.includes("reichenfels") || raw.includes("hohenleuben")) return "reichenfels";
    if (raw.includes("lobenstein") || raw.includes("ebersdorf") || raw.includes("oberland")) return "lobenstein";
    if (raw.includes("schleiz") || raw.includes("wisenta")) return "schleiz";
    return "gera";
  }

  const JUSTIZAMT_PALETTE = [
    { key: "gera ii", label: "Gera II (Landamt)", fill: "#d29d86", stroke: "#945a42" },
    { key: "gera i", label: "Gera I (Stadtamt)", fill: "#b8746a", stroke: "#7a3b32" },
    { key: "hohenleuben", label: "Hohenleuben", fill: "#a88ca8", stroke: "#6a4c6b" },
    { key: "schleiz ii", label: "Schleiz II", fill: "#d4c07a", stroke: "#8f7a32" },
    { key: "schleiz i", label: "Schleiz I", fill: "#bfa04c", stroke: "#7a5e1b" },
    { key: "hirschberg", label: "Hirschberg", fill: "#93a87b", stroke: "#53693d" },
    { key: "lobenstein ii", label: "Lobenstein II", fill: "#7d99a8", stroke: "#415d6b" },
    { key: "lobenstein i", label: "Lobenstein I", fill: "#6f8e67", stroke: "#3b5735" },
    { key: "saalburg", label: "Saalburg", fill: "#b09674", stroke: "#71593a" }
  ];

  function hashIndex(str, mod) {
    let h = 2166136261;
    for (let i = 0; i < str.length; i += 1) {
      h ^= str.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    return Math.abs(h) % mod;
  }

  function justizamtStyle(name) {
    const low = String(name || "").toLowerCase();
    for (const item of JUSTIZAMT_PALETTE) {
      if (low.includes(item.key)) return item;
    }
    return JUSTIZAMT_PALETTE[hashIndex(low, JUSTIZAMT_PALETTE.length)];
  }

  const PARISH_PALETTE = [
    "#c9a087", "#9fb39c", "#b8a6c4", "#cbb57a", "#8ba8b8",
    "#c48d8d", "#a6b37d", "#b59a7a", "#8ca49d", "#bca1b0",
    "#c2aa84", "#919eb8"
  ];

  function parochieColor(name) {
    return PARISH_PALETTE[hashIndex(String(name || "unbekannt").toLowerCase(), PARISH_PALETTE.length)];
  }

  const GEOLOGY_CATS = [
    { key: "kambrium", match: ["kambr", "phycod", "silur", "ordoviz"], color: "#867b96", de: "Kambrium / Silur & Thonschiefer", en: "Cambrian / Silurian & Clay Slate" },
    { key: "kulm", match: ["kulm", "grauwacke", "schiefer"], color: "#7f8d96", de: "Kulm & Grauwacke", en: "Culm & Greywacke" },
    { key: "devon", match: ["devon", "diabas", "grünstein", "gruenstein", "kalk"], color: "#6c8c7b", de: "Devon, Grünstein & Kalk", en: "Devonian, Diabase & Limestone" },
    { key: "rotliegendes", match: ["rotliegend", "rothliegend", "konglomerat"], color: "#b97563", de: "Rotliegendes", en: "Rotliegend" },
    { key: "zechstein", match: ["zechstein", "dolomit", "gips", "kupfer"], color: "#cbb06d", de: "Zechstein & Dolomit", en: "Zechstein & Dolomite" },
    { key: "buntsandstein", match: ["buntsand", "sandstein"], color: "#ca9068", de: "Buntsandstein", en: "Bunter Sandstone" },
    { key: "tertiaer", match: ["terti", "braunkohle", "kies"], color: "#a68566", de: "Tertiär & Braunkohle", en: "Tertiary & Lignite" },
    { key: "alluvium", match: ["alluv", "diluv", "elsterthal", "auen"], color: "#d6c8a5", de: "Elsterthal-Alluvium", en: "Elster Valley Alluvium" }
  ];

  function geologyCategory(props) {
    const raw = String(props.unit_id || props.geology_id || props.geology_unit || props.name_de || props.name || "").toLowerCase();
    for (const c of GEOLOGY_CATS) {
      if (c.match.some((m) => raw.includes(m))) return c;
    }
    return { key: "other", color: "#a59b8a", de: props.name_de || "Sonstige Formation", en: props.name_en || "Other formation" };
  }

  function forestCategory(props) {
    const raw = String(props.tree_class || props.dominant_species || props.tree_type || props.dominant_trees || props.forest_type || props.name_de || "").toLowerCase();
    if (raw.includes("kiefer") || raw.includes("pine")) {
      return { key: "pine", color: "#6b884c", stroke: "#455c2e", i18n: "forest_pine" };
    }
    if (raw.includes("buche") || raw.includes("eiche") || raw.includes("laub") || raw.includes("misch") || raw.includes("broad")) {
      return { key: "broadleaf", color: "#8ba364", stroke: "#596e3b", i18n: "forest_broadleaf" };
    }
    return { key: "conifer", color: "#325e43", stroke: "#1f3e2b", i18n: "forest_conifer" };
  }

  const LANDUSE_CATS = [
    { key: "fertile_arable_valley", color: "#c9ad59", i18n: "lu_fertile_arable_valley" },
    { key: "mixed_arable_meadow", color: "#a6ad68", i18n: "lu_mixed_arable_meadow" },
    { key: "pond_plateau_mixed", color: "#6d949e", i18n: "lu_pond_plateau_mixed" },
    { key: "upland_pasture_flax", color: "#c08d63", i18n: "lu_upland_pasture_flax" },
    { key: "forest_slate_upland", color: "#4f7256", i18n: "lu_forest_slate_upland" }
  ];

  function landuseCategory(props) {
    const raw = String(props.landuse_class || props.dominant_use || "").toLowerCase();
    for (const c of LANDUSE_CATS) {
      if (raw === c.key || raw.includes(c.key)) return c;
    }
    if (raw.includes("elster") || raw.includes("frucht") || raw.includes("obst") || raw.includes("acker")) return LANDUSE_CATS[0];
    if (raw.includes("teich") || raw.includes("pond")) return LANDUSE_CATS[2];
    if (raw.includes("wald") || raw.includes("forst") || raw.includes("schiefer")) return LANDUSE_CATS[4];
    if (raw.includes("flachs") || raw.includes("weide") || raw.includes("hoch")) return LANDUSE_CATS[3];
    return LANDUSE_CATS[1];
  }

  const TOPONYM_CATS = [
    { key: "slavic", color: "#5e799c", i18n: "toponym_slavic" },
    { key: "german_old", color: "#bc914a", i18n: "toponym_german_old" },
    { key: "german_clearing", color: "#5c865e", i18n: "toponym_german_clearing" },
    { key: "other", color: "#9d9280", i18n: "toponym_other" }
  ];

  function toponymCategory(props) {
    const raw = String(props.toponym_layer || "").toLowerCase();
    for (const c of TOPONYM_CATS) {
      if (raw === c.key) return c;
    }
    if (raw.includes("slaw") || raw.includes("slav")) return TOPONYM_CATS[0];
    if (raw.includes("clear") || raw.includes("rod") || raw.includes("reuth") || raw.includes("grün")) return TOPONYM_CATS[2];
    if (raw.includes("germ") || raw.includes("deutsch")) return TOPONYM_CATS[1];
    return TOPONYM_CATS[3];
  }

  const DIALECT_CATS = [
    { key: "osterlaendisch", match: ["oster", "thüring", "gera", "obersächs"], color: "#c4906c", de: "Osterländisch", en: "Osterlandic" },
    { key: "vogtlaendisch", match: ["vogtl", "wisenta", "schleiz"], color: "#809a72", de: "Vogtländisch", en: "Vogtlandic" },
    { key: "fraenkisch", match: ["fränk", "frank", "oberland", "lobenstein"], color: "#738ba5", de: "Fränkisch-Oberländisch", en: "Franconian Upland" }
  ];

  function dialectCategory(props) {
    const raw = String(props.dialect_zone || props.dialect_id || props.unit_id || props.name_de || props.name || "").toLowerCase();
    for (const c of DIALECT_CATS) {
      if (c.match.some((m) => raw.includes(m))) return c;
    }
    return DIALECT_CATS[0];
  }

  const SEQ_DENSITY = {
    breaks: [40, 75, 130, 250, 500],
    colors: ["#efe7d4", "#dfc696", "#cc9c64", "#b26f43", "#8d4630", "#612a21"]
  };

  const SEQ_LIVESTOCK = {
    breaks: [50, 90, 140, 200, 280],
    colors: ["#ede8d8", "#d2d9b8", "#a8be8e", "#799d6e", "#4f7c58", "#2d5940"]
  };

  const DIV_GROWTH = {
    breaks: [0, 50, 120, 220, 350],
    colors: ["#557d8a", "#e4dbc7", "#d8be85", "#c99259", "#ae633d", "#843828"]
  };

  const SEQ_COLONIZATION = {
    breaks: [1150, 1250, 1350, 1450, 1550],
    colors: ["#633627", "#8e5134", "#b57644", "#cf9e5d", "#dfbe82", "#eae0c4"]
  };

  function stepColor(val, scale) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) {
      return isDark() ? "#2a2722" : "#e5decb";
    }
    const num = Number(val);
    for (let i = 0; i < scale.breaks.length; i += 1) {
      if (num < scale.breaks[i]) return scale.colors[i];
    }
    return scale.colors[scale.colors.length - 1];
  }

  /* Two colorblind-conscious 19th-century archival mineral 3x3 bivariate matrices:
     Indexed by [yBin][xBin] where yBin=0..2 (bottom to top) and xBin=0..2 (left to right) */
  const BIV_MATRICES = {
    terracotta_teal: [
      ["#eae4d5", "#bdd0c4", "#68998c"],
      ["#d8b29b", "#9ca89d", "#4f7d7d"],
      ["#b4644c", "#7c5c5d", "#3a4859"]
    ],
    prussian_ochre: [
      ["#ece6d8", "#d9be82", "#b88435"],
      ["#a6beca", "#9a9e8c", "#806d42"],
      ["#4c7491", "#4d606c", "#383f4d"]
    ]
  };

  const BIVARIATE_DEFS = {
    biv_elev_growth: {
      id: "biv_elev_growth",
      field: "biv_elev_growth",
      palette: "terracotta_teal",
      x_de: "Höhenlage",
      x_en: "Elevation",
      y_de: "Wachstum 1647–1867",
      y_en: "Growth 1647–1867"
    },
    biv_elev_toponym: {
      id: "biv_elev_toponym",
      field: "biv_elev_toponym",
      palette: "prussian_ochre",
      x_de: "Höhenlage",
      x_en: "Elevation",
      y_de: "Ortsnamenschicht",
      y_en: "Toponym stratum"
    },
    biv_pop_livestock: {
      id: "biv_pop_livestock",
      field: "biv_pop_livestock",
      palette: "terracotta_teal",
      x_de: "Bevölkerungsdichte",
      x_en: "Pop. density",
      y_de: "Viehdichte / 100 Einw.",
      y_en: "Livestock / 100 inh."
    },
    biv_flur_industry: {
      id: "biv_flur_industry",
      field: "biv_flur_industry",
      palette: "prussian_ochre",
      x_de: "Flurfläche (Morgen)",
      x_en: "Flur area (Morgen)",
      y_de: "Gewerbe & Bergbau",
      y_en: "Industry & mining"
    }
  };

  function isBivariateMode(modeId) {
    return Boolean(BIVARIATE_DEFS[modeId]);
  }

  function parseBivBin(raw) {
    if (raw === null || raw === undefined) return null;
    const m = String(raw).trim().match(/^([0-2])[-_:,]([0-2])$/);
    if (!m) return null;
    return [Number(m[1]), Number(m[2])];
  }

  function bivariateColor(modeId, rawBin) {
    const def = BIVARIATE_DEFS[modeId];
    const parsed = parseBivBin(rawBin);
    if (!def || !parsed) return isDark() ? "#2a2722" : "#e5decb";
    const [xBin, yBin] = parsed;
    const mat = BIV_MATRICES[def.palette] || BIV_MATRICES.terracotta_teal;
    return mat[yBin][xBin];
  }

  function bivariateSwatchStyle(paletteKey) {
    const mat = BIV_MATRICES[paletteKey] || BIV_MATRICES.terracotta_teal;
    return `conic-gradient(from 45deg, ${mat[2][2]} 0 25%, ${mat[0][2]} 25% 50%, ${mat[0][0]} 50% 75%, ${mat[2][0]} 75%)`;
  }

  const POLYGON_MODES = [
    { id: "territories_1870", source: "territories_1870", swatch: "linear-gradient(90deg,#c48479 33%,#c6ab5e 33% 66%,#7d996e 66%)", i18n: "poly_territories_1870" },
    { id: "justizaemter_1870", source: "justizaemter_1870", swatch: "linear-gradient(90deg,#c4887c 25%,#a88ca8 25% 50%,#c6ab5e 50% 75%,#6f8e67 75%)", i18n: "poly_justizaemter_1870" },
    { id: "parochien_1870", source: "parochien_1870", swatch: "linear-gradient(90deg,#c9a087 25%,#9fb39c 25% 50%,#b8a6c4 50% 75%,#8ba8b8 75%)", i18n: "poly_parochien_1870" },
    { id: "geology_1870", source: "geology_1870", swatch: "linear-gradient(90deg,#889198 25%,#6c8c7b 25% 50%,#cbb06d 50% 75%,#ca9068 75%)", i18n: "poly_geology_1870" },
    { id: "forests_1870", source: "forests_organic_1870", fallback: "forests_1870", swatch: "linear-gradient(90deg,#325e43 34%,#6b884c 34% 67%,#8ba364 67%)", i18n: "poly_forests_1870" },
    { id: "landuse_soil", source: "fluren_1870", swatch: "linear-gradient(90deg,#c9ad59 25%,#a6ad68 25% 50%,#6d949e 50% 75%,#4f7256 75%)", i18n: "poly_landuse_soil" },
    { id: "livestock_density", source: "fluren_1870", swatch: "linear-gradient(90deg,#ede8d8,#a8be8e,#4f7c58,#2d5940)", i18n: "poly_livestock_density" },
    { id: "pop_density_1867", source: "fluren_1870", swatch: "linear-gradient(90deg,#efe7d4,#dfc696,#cc9c64,#b26f43,#612a21)", i18n: "poly_pop_density_1867" },
    { id: "pop_growth_1647_1867", source: "fluren_1870", swatch: "linear-gradient(90deg,#557d8a,#e4dbc7,#d8be85,#ae633d,#843828)", i18n: "poly_pop_growth_1647_1867" },
    { id: "colonization_year", source: "fluren_1870", swatch: "linear-gradient(90deg,#633627,#8e5134,#cf9e5d,#eae0c4)", i18n: "poly_colonization_year" },
    { id: "toponym_layer", source: "fluren_1870", swatch: "linear-gradient(90deg,#5e799c 33%,#bc914a 33% 66%,#5c865e 66%)", i18n: "poly_toponym_layer" },
    { id: "dialect_zones_1870", source: "dialect_zones_1870", swatch: "linear-gradient(90deg,#c4906c 33%,#809a72 33% 66%,#738ba5 66%)", i18n: "poly_dialect_zones_1870" },
    { id: "none", source: null, swatch: "linear-gradient(135deg,#e7dfd0,#9e917a)", i18n: "poly_none" }
  ];

  const BIVARIATE_MODES = [
    { id: "biv_elev_growth", source: "fluren_1870", swatch: bivariateSwatchStyle("terracotta_teal"), i18n: "biv_elev_growth", isBiv: true },
    { id: "biv_elev_toponym", source: "fluren_1870", swatch: bivariateSwatchStyle("prussian_ochre"), i18n: "biv_elev_toponym", isBiv: true },
    { id: "biv_pop_livestock", source: "fluren_1870", swatch: bivariateSwatchStyle("terracotta_teal"), i18n: "biv_pop_livestock", isBiv: true },
    { id: "biv_flur_industry", source: "fluren_1870", swatch: bivariateSwatchStyle("prussian_ochre"), i18n: "biv_flur_industry", isBiv: true }
  ];

  const ALL_POLYGON_MODES = [...POLYGON_MODES, ...BIVARIATE_MODES];

  const CORRIDOR_LAYERS = [
    { id: "rivers", i18n: "corr_rivers", color: "#244a6e" },
    { id: "transport", i18n: "corr_transport", color: "#6c4832" },
    { id: "isoglosses", i18n: "corr_isoglosses", color: "#8f3b3e" },
    { id: "parish_links", i18n: "corr_parish_links", color: "#8c6d2c" }
  ];

  const POINT_LAYERS = [
    { id: "elevation_peaks", i18n: "pt_elevation_peaks", color: "#785c40", shape: "triangle" },
    { id: "climate_stations", i18n: "pt_climate_stations", color: "#3f7391", shape: "ringdot" },
    { id: "flora_fauna", i18n: "pt_flora_fauna", color: "#267d62", shape: "leaf" },
    { id: "crops_estates", i18n: "pt_crops_estates", color: "#a97614", shape: "diamond" },
    { id: "livestock_ponds", i18n: "pt_livestock_ponds", color: "#8c6629", shape: "hexagon" },
    { id: "mining_hammers", i18n: "pt_mining_hammers", color: "#474b6e", shape: "pick" },
    { id: "industry_mills", i18n: "pt_industry_mills", color: "#ba5429", shape: "cog" },
    { id: "institutions_monuments", i18n: "pt_institutions_monuments", color: "#2f6499", shape: "shield" },
    { id: "wuestungen_sagen", i18n: "pt_wuestungen_sagen", color: "#7c4654", shape: "dagger" },
    { id: "historical_events", i18n: "pt_historical_events", color: "#b3383e", shape: "star" }
  ];

  const POINT_LAYER_MAP = Object.fromEntries(POINT_LAYERS.map((l) => [l.id, l]));

  const LIVESTOCK_COLORS = {
    cattle: "#8c5933",
    sheep: "#c4a862",
    pigs: "#b86b5e",
    horses: "#4e5d75",
    goats: "#6c8c69",
    bees: "#9e7d3c"
  };

  const EVENT_CAT_COLORS = {
    war: "#a63d3a",
    disaster: "#c9843b",
    territorial: "#5a6d8a",
    church: "#7c638c",
    settlement: "#5d825d",
    economy: "#8c7248"
  };

  function pointGlyphSvg(layerId, size = 14, options = {}) {
    const def = POINT_LAYER_MAP[layerId] || { color: "#555", shape: "circle" };
    const color = options.color || def.color;
    const hollow = Boolean(options.hollow);
    const fillOpacity = hollow ? "0.14" : "0.9";
    const dash = hollow ? ' stroke-dasharray="2.1 1.4"' : "";
    const stroke = hollow ? color : (isDark() ? "#171613" : "#f7f3e9");
    const sw = hollow ? "1.6" : "1.1";

    let body = "";
    switch (def.shape) {
      case "triangle":
        body = `<polygon points="10,2.5 17.5,16.5 2.5,16.5" fill="${color}" fill-opacity="${fillOpacity}" stroke="${stroke}" stroke-width="${sw}"${dash}/>`;
        break;
      case "ringdot":
        body = `<circle cx="10" cy="10" r="6.8" fill="${color}" fill-opacity="${hollow ? 0.1 : 0.2}" stroke="${color}" stroke-width="1.8"${dash}/><circle cx="10" cy="10" r="2.6" fill="${color}"/>`;
        break;
      case "leaf":
        body = `<path d="M10,2.2 C15.2,5.4 16.4,11.6 10,17.8 C3.6,11.6 4.8,5.4 10,2.2 Z" fill="${color}" fill-opacity="${fillOpacity}" stroke="${stroke}" stroke-width="${sw}"${dash}/>`;
        break;
      case "diamond":
        body = `<polygon points="10,2 17.5,10 10,18 2.5,10" fill="${color}" fill-opacity="${fillOpacity}" stroke="${stroke}" stroke-width="${sw}"${dash}/>`;
        break;
      case "hexagon":
        body = `<polygon points="10,2.2 16.8,6.1 16.8,13.9 10,17.8 3.2,13.9 3.2,6.1" fill="${color}" fill-opacity="${fillOpacity}" stroke="${stroke}" stroke-width="${sw}"${dash}/>`;
        break;
      case "pick":
        body = `<rect x="4.6" y="4.6" width="10.8" height="10.8" transform="rotate(45 10 10)" fill="${color}" fill-opacity="${fillOpacity}" stroke="${stroke}" stroke-width="${sw}"${dash}/><path d="M7.2,7.2 L12.8,12.8 M12.8,7.2 L7.2,12.8" stroke="${hollow ? color : stroke}" stroke-width="1.3"/>`;
        break;
      case "cog":
        body = `<circle cx="10" cy="10" r="6.4" fill="${color}" fill-opacity="${fillOpacity}" stroke="${stroke}" stroke-width="${sw}"${dash}/><circle cx="10" cy="10" r="2.3" fill="${hollow ? "none" : stroke}" stroke="${color}" stroke-width="1.2"/>`;
        break;
      case "shield":
        body = `<path d="M4,3.2 H16 V10.2 C16,14 13,16.5 10,17.8 C7,16.5 4,14 4,10.2 Z" fill="${color}" fill-opacity="${fillOpacity}" stroke="${stroke}" stroke-width="${sw}"${dash}/>`;
        break;
      case "dagger":
        body = `<circle cx="10" cy="10" r="7.2" fill="${isDark() ? "#1c1a16" : "#f7f3e9"}" fill-opacity="0.88" stroke="${color}" stroke-width="1.3"${dash}/><path d="M10,4.5 V15.5 M6.4,8.2 H13.6" stroke="${color}" stroke-width="1.8" stroke-linecap="square"/>`;
        break;
      case "star":
        body = `<polygon points="10,1.8 12.2,7 17.8,7.5 13.5,11.2 14.8,16.8 10,13.8 5.2,16.8 6.5,11.2 2.2,7.5 7.8,7" fill="${color}" fill-opacity="${fillOpacity}" stroke="${stroke}" stroke-width="${sw}"${dash}/>`;
        break;
      default:
        body = `<circle cx="10" cy="10" r="6.5" fill="${color}" fill-opacity="${fillOpacity}" stroke="${stroke}" stroke-width="${sw}"${dash}/>`;
    }
    return `<svg viewBox="0 0 20 20" width="${size}" height="${size}" aria-hidden="true">${body}</svg>`;
  }

  function settlementSymbolSvg(tier) {
    const ink = isDark() ? "#e7e0cf" : "#221f1a";
    const fill = isDark() ? "#1c1a16" : "#f7f3e9";
    if (tier === "residenz") {
      return `<svg viewBox="0 0 18 18" width="14" height="14" aria-hidden="true"><circle cx="9" cy="9" r="7.2" fill="${fill}" stroke="${ink}" stroke-width="1.4"/><circle cx="9" cy="9" r="4.6" fill="none" stroke="${ink}" stroke-width="1"/><circle cx="9" cy="9" r="2" fill="${ink}"/></svg>`;
    }
    if (tier === "stadt") {
      return `<svg viewBox="0 0 14 14" width="11" height="11" aria-hidden="true"><circle cx="7" cy="7" r="5" fill="${fill}" stroke="${ink}" stroke-width="1.3"/><circle cx="7" cy="7" r="2" fill="${ink}"/></svg>`;
    }
    if (tier === "flecken") {
      return `<svg viewBox="0 0 12 12" width="9" height="9" aria-hidden="true"><circle cx="6" cy="6" r="3.6" fill="${fill}" stroke="${ink}" stroke-width="1.2"/></svg>`;
    }
    return `<svg viewBox="0 0 8 8" width="6" height="6" aria-hidden="true"><circle cx="4" cy="4" r="2.1" fill="${fill}" stroke="${ink}" stroke-width="1"/></svg>`;
  }

  function livestockDonutSvg(counts, size = 20) {
    const parts = [
      ["cattle", Number(counts.cattle || 0), LIVESTOCK_COLORS.cattle],
      ["sheep", Number(counts.sheep || 0), LIVESTOCK_COLORS.sheep],
      ["pigs", Number(counts.pigs || 0), LIVESTOCK_COLORS.pigs],
      ["horses", Number(counts.horses || 0), LIVESTOCK_COLORS.horses],
      ["goats", Number(counts.goats || 0), LIVESTOCK_COLORS.goats]
    ].filter((d) => d[1] > 0);
    const total = parts.reduce((a, d) => a + d[1], 0);
    if (total <= 0) return "";

    const r = 7;
    const circ = 2 * Math.PI * r;
    let offset = 0;
    const bg = isDark() ? "#1c1a16" : "#f7f3e9";
    const ring = isDark() ? "#e7e0cf" : "#221f1a";
    const segs = parts.map(([, val, col]) => {
      const len = (val / total) * circ;
      const out = `<circle cx="11" cy="11" r="${r}" fill="none" stroke="${col}" stroke-width="4.4" stroke-dasharray="${len.toFixed(2)} ${(circ - len).toFixed(2)}" stroke-dashoffset="${(-offset).toFixed(2)}" transform="rotate(-90 11 11)"/>`;
      offset += len;
      return out;
    }).join("");
    return `<svg viewBox="0 0 22 22" width="${size}" height="${size}" aria-hidden="true"><circle cx="11" cy="11" r="9.6" fill="${bg}" fill-opacity="0.92" stroke="${ring}" stroke-width="0.9"/>${segs}<circle cx="11" cy="11" r="3.6" fill="${bg}"/></svg>`;
  }

  function plateSignature(plate) {
    if (!plate) return "linear-gradient(90deg,#c48479,#c6ab5e,#7d996e)";
    const modeId = plate.polygon_mode || plate.polygon_layer;
    if (isBivariateMode(modeId)) {
      return bivariateSwatchStyle(BIVARIATE_DEFS[modeId].palette);
    }
    if (Array.isArray(plate.swatch_colors) && plate.swatch_colors.length >= 2) {
      const cols = plate.swatch_colors;
      const step = Math.round(100 / cols.length);
      return `linear-gradient(90deg,${cols.map((c, i) => `${c} ${i * step}% ${(i + 1) * step}%`).join(",")})`;
    }
    const mode = ALL_POLYGON_MODES.find((m) => m.id === modeId);
    return (mode && mode.swatch) ? mode.swatch : "linear-gradient(90deg,#c48479,#c6ab5e,#7d996e)";
  }

  return {
    isDark,
    reliefColor,
    RELIEF_BANDS,
    TERRITORY_COLORS,
    territoryKey,
    JUSTIZAMT_PALETTE,
    justizamtStyle,
    parochieColor,
    GEOLOGY_CATS,
    geologyCategory,
    forestCategory,
    LANDUSE_CATS,
    landuseCategory,
    TOPONYM_CATS,
    toponymCategory,
    DIALECT_CATS,
    dialectCategory,
    SEQ_DENSITY,
    SEQ_LIVESTOCK,
    DIV_GROWTH,
    SEQ_COLONIZATION,
    stepColor,
    BIV_MATRICES,
    BIVARIATE_DEFS,
    isBivariateMode,
    parseBivBin,
    bivariateColor,
    bivariateSwatchStyle,
    POLYGON_MODES,
    BIVARIATE_MODES,
    ALL_POLYGON_MODES,
    CORRIDOR_LAYERS,
    POINT_LAYERS,
    POINT_LAYER_MAP,
    LIVESTOCK_COLORS,
    EVENT_CAT_COLORS,
    pointGlyphSvg,
    settlementSymbolSvg,
    livestockDonutSvg,
    plateSignature
  };
})();
