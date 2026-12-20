# Reuss 1870 Historical Handatlas v4 — Design Specification

## Editorial & Cartographic Direction
A pure-1870 digital *Handatlas* sheet derived from Georg Brückner’s *Landes- und Volkskunde des Fürstenthums Reuß jüngerer Linie* (Gera 1870) and the **Thuringia Digital Edition**. The page is a scholarly copperplate edition first and an interactive spatial tool second.

- **Zero modern comparison data**: No modern roads, reservoirs, satellite imagery, or 20th/21st-century overlays.
- **Edition-UI discipline**: Zero middots (`·`), zero uppercase eyebrow/kicker labels, zero KPI stat-card grids, zero rounded card boxes, zero gradient washes, zero filler prose under controls. Sentence case everywhere; lining tabular numerals (`IBM Plex Mono`) for aligned data; en dashes (`–`) for ranges.
- **Offline `file://` and HTTPS parity**: Vendored fonts (`Source Serif 4`, `Source Sans 3`, `IBM Plex Mono`), vendored Leaflet 1.9.4, dual-file JS data contract (`site/data/atlas_v4_core.js` + `site/data/atlas_v4_dossiers.js`), zero external CDNs.

## Palette & Surface Tokens
Grounded in 19th-century *Stieler* rag-paper engravings and Prussian-blue hydrography:

| Token | Light Mode (Rag Paper) | Dark Mode (Night Reading) | Role |
|---|---|---|---|
| `--paper` | `#f6f1e6` | `#171614` | Primary sheet background & figure-ground veil |
| `--paper-2` | `#ece5d5` | `#201e1b` | Secondary sunken wells & hover bands |
| `--panel` | `rgba(249, 245, 236, 0.94)` | `rgba(24, 22, 20, 0.94)` | Translucent chrome drawers & legend plate |
| `--panel-solid` | `#faf6ed` | `#1d1b18` | Pinned dossier header, dropdowns, modals |
| `--ink` | `#211e19` | `#e8e1d0` | Primary engraved text & neatline rules |
| `--ink-2` | `#494339` | `#c1b8a5` | Secondary prose & metadata |
| `--muted` | `#6b6255` | `#948a78` | Hairline captions, page anchors, inactive counts |
| `--water` | `#1e4b73` | `#7eb0db` | Prussian-blue hydrography, hover halos & water dossiers |
| `--water-glow` | `rgba(30, 75, 115, 0.34)` | `rgba(126, 176, 219, 0.38)` | Luminous hover & active watercourse halo |
| `--accent` | `#743d25` | `#d8a372` | Primary selection, active tabs, edition links |
| `--spotlight` | `#9e3f28` | `#e5a66c` | Subject Spatial Spotlight rings & matching highlights |
| `--gold` | `#8c6d2c` | `#d7b76e` | Cross-border parishes & imperial/historical accents |

## Figure-Ground Archival Veil
Between the continuous Swiss hillshade/relief basemap (`pane-hillshade`, `z: 218`) and the thematic polygon overlays (`pane-polygons`, `z: 320`), a dedicated `pane-figure-ground` (`z: 260`, `pointer-events: none`) renders a single inverted polygon (`outer_world_bbox` with every ring of `territories_1870` punched out as interior holes via GeoJSON winding). Filled with `--paper` at `fillOpacity: 0.34` (light) / `0.40` (dark), neighbouring terrain stays legible as quiet historical context while the five fragmented territories of Reuß j. L. lift off the rag-paper sheet like a hand-tinted copperplate plate.

## 100% Clickable Hydrography & Linear Corridors
Every river, brook, pond, watershed divide, road/railway, and dialect isogloss is engineered for effortless direct manipulation:

1. **Wide invisible hit-targets**: Every linear feature in `layers.js` (`bm.rivers`, `bm.watershed`, `bm.transport_1870`, `bm.dialect_isoglosses`) pairs its engraved visible stroke with a dedicated interactive hit-buffer polyline (`weight: 16, opacity: 0.001, className: "corridor-hit-target"` with `cursor: pointer`).
2. **Luminous hover & active halo**: Hovering any river, brook, watershed, road, or isogloss draws a Prussian-blue (or matching hue) halo underneath (`weight: visible + 4, opacity: 0.35`) and updates the floating cursor card with key attested facts (proper `floesse !== "none"` guard!). Selected water features persist in `pane-highlight`.
3. **Interactive pond polygons**: All 220+ pond polygons (`bm.ponds`) carry explicit `click`, `mouseover` halo, and `mouseout` handlers, displaying pond name, cluster (*Plothener Teiche*, etc.), area in hectares, and parent village in hover cards and opening a full Pond / Teichwirtschaft Dossier.
4. **14 px pixel-space Click-Snap resolver (`app.js`)**: Any click on the map computes exact screen-pixel point-to-segment distance against all active linear features (rivers, watersheds, transport, isoglosses) plus polygon containment against ponds within `14 px`. Water and corridor matches appear at the top of the *Am Klickpunkt* switcher strip and open directly when the click lands squarely on or adjacent to the watercourse.

## Data Split Contract (`atlas_v4_core.js` + `atlas_v4_dossiers.js`)
Loaded sequentially via `<script>` tags (zero `fetch()` required on `file://`, instant parallel browser caching on HTTPS):

- `window.REUSS_ATLAS_V4` (`data/atlas_v4_core.js`): lightweight geometry, basemap, enriched hydrography attributes, point layers, `places_summary`, `entity_index`, plates I–X, and analytics.
- `window.REUSS_DOSSIERS_V4` (`data/atlas_v4_dossiers.js`): full multi-domain dossiers for `places`, `rivers`, `ponds`, `watersheds`, and `polygons`, including structured domain rows, entity lists, verbatim Brückner passages, and edition links.
- Backward-compatible accessors in `js/app.js` transparently merge `places_summary` with `REUSS_DOSSIERS_V4.places` and tolerate v3-style field aliases while preferring enriched v4 fields.

## Pinned 6-Tab Dossier & Rich Entity Display
- **Domain Counts on Tab Strip**: `Übersicht`, `Natur 14`, `Landnutzung 8`, `Wirtschaft 11`, `Gesellschaft 9`, `Geschichte 12` rendered in tabular monospace directly beside each label, computed dynamically from dossier content + domain quotes.
- **Structured Domain Rows & Clickable Entity Chips**: Inside every domain tab (and inside River, Pond, Watershed, and Polygon dossiers), attested flora, fauna, minerals, crops, crafts, institutions, and historical persons render as quiet hairline chips (`border: 1px solid var(--rule-strong)`). Clicking any chip activates the **Subject Spatial Spotlight** across the entire map.
- **Paginated Verbatim Passages**: Displays the first 6 verbatim Brückner quotes cleanly with exact page/block attribution (`Brückner 1870, S. <p>`) linking directly to `Thuringia-digital-edition`, plus a quiet `"Alle X Belege anzeigen"` disclosure button when more than 6 passages exist.
- **Dedicated Hydrography Dossiers**:
  - *River / Brook*: Basin, fall (`preuß. Fuß` & `m`), length, tributaries, *Flößerei* & *Flußperlmuschel* facts, floods, mills along its banks, attested fish/aquatic species (clickable Spotlight chips), riparian villages (clickable jump links), paginated verbatim quotes.
  - *Pond / Teichwirtschaft*: Cluster, area (ha & preuß. Morgen), parent village jump link, attested fish/fishery facts, clickable entity chips, verbatim quotes.
  - *Watershed Divide*: Divided basins, elevation ridge summary, hydrographic role, verbatim Brückner pp. 9–24 / 41–53 passages.

## Subject Spatial Spotlight (Map-Wide Entity Lens)
Triggered by clicking any entity chip inside a dossier OR selecting an entity from the top search bar (`Ort, Gewässer, Art, Mineral, Gewerbe, Person, Zitat…`):

1. **Map visual filter**: Softly dims non-matching *Fluren* (`fillOpacity: 0.14`), illuminates every matching village *Flur* with a crisp spotlight outline & fill glow, highlights matching rivers/brooks in glowing Prussian blue, and rings matching ponds.
2. **Quiet Archival Spotlight Banner**: Centered just beneath the topbar (`Fichte (Picea abies)  42 Orte, 3 Flüsse, 18 Seiten  [Schließen]`), with zero middots or uppercase kickers, allowing instant dismissal via button or `Escape`.
3. **URL Hash Persistence**: Stores `#...&spotlight=<entity_id>` so Spotlight views are shareable and survive reloads.

## Typography, Neatline & Responsive Layout
- **Copperplate Double Neatline & Dynamic Graticule**: Tighter engraved outer/inner hairlines with DMS ticks automatically avoiding the left studio rail, right dossier drawer, bottom-right legend plate, and active timeline bar.
- **Label Halos**: Reinforced `paint-order: stroke` / multi-direction text-shadow halos on all town, village, river, territory, and contour labels so zero glyphs clash on saturated 3×3 bivariate plates or dark mode.
- **Mobile (`390 px`)**: Single-row compact topbar, slide-over studio drawer, bottom-sheet dossier with horizontally scrollable pinned 6-tab bar, collapsed-by-default legend chip, zero horizontal scroll.
