# Reuss 1870 Historical Handatlas v4 (Helium Swarm) — Architecture & Reference Resolution Contract

## User Priorities for v4
1. **100% Clickable Rivers, Brooks, Ponds & Watersheds**:
   - Every river/stream (47+ HQ watercourses + newly resolved tributaries), every pond (220+ ponds incl. Plothener Teiche & named village ponds), and both watershed divides MUST be effortlessly clickable (16 px invisible hit-target buffer on linear water/corridor features + explicit click handlers on all pond polygons + 14 px spatial click-snap resolver in `app.js`).
   - Clicking ANY river, stream, pond, or watershed opens a rich, scholarly **Hydrography Dossier** (basin, fall in preuß. Decimalfuß & m, tributaries, villages & mills along its banks, *Flößerei* timber-floating, *Flußperlmuschel* pearl-mussel reaches, attested fish & aquatic flora/fauna, floods, AND verbatim Brückner passages linked directly to `Thuringia-digital-edition`).
2. **Deep Edition Mining & Reference Resolution (5×–10× Richer Verified Content)**:
   - Mine ALL untapped data from `C:\Users\totom\Projects\reuss-edition\data\`:
     * `entities/registry.json` (6,688 entities: 808 nature, 1,203 places, 1,565 concepts, 2,140 persons) & `entities/mentions.jsonl` (27,865 page/block mentions!)
     * `gazetteer/G1.json .. G6.json` (all 224 full place articles: notes, summaries, facilities, events, persons)
     * `pages/*.json` (all 856 pages of verbatim text & tables — extracting exact verbatim context sentences for resolved references!)
     * `analyses/*.json` (32 active analyses) + `analyses/_archive/*.json` (125 granular analyses!)
   - Resolve hundreds of previously unmapped named **mountains/hills (`Berg`), brooks (`Bach`), ponds (`Teich`), springs (`Quelle`), forests (`Wald`), valleys (`Tal`), castles (`Burg`), monasteries (`Kloster`), mills (`Mühle`), hammer works (`Hammer`), mines (`Bergwerk`), estates (`Rittergut`/`Kammergut`), and Wüstungen** to verified coordinates (`exact_feature` via OSM/GeoNames/Wikidata/edition coords OR explicit `river_reach` / `parent_flur` anchor — ZERO fabricated coordinates, transparent `coord_precision` + `coord_source`!).
   - Eliminate quote gaps: target **100% of 177 living village Fluren** with rich multi-domain facts & verbatim quotes (up from 682 total quotes / 83 zeros in v3 → **6,000–12,000+ resolved references & verbatim passages**!).
   - Build a **Subject & Entity Inverted Spatial Index (`entity_index`)** so clicking ANY plant, animal, rock/mineral, crop, craft, institution, custom, or historical person spotlights EVERY georeferenced place, river, forest, and mountain in Brückner 1870 where it is attested!
3. **Elevated Museum Handatlas Design (Pure 1870, Zero Modern Comparisons, Zero AI Look)**:
   - Soft **figure-ground archival framing** (gentle translucent rag-paper veil outside the 5 Reuß j. L. territories so the fragmented 1870 principality and its Swiss hillshade relief POP like a hand-finished *Stieler* copperplate!).
   - Crisp domain-count badges on the pinned 6-tab Place Dossier (`Übersicht`, `Natur`, `Landnutzung`, `Wirtschaft`, `Gesellschaft`, `Geschichte`), interactive Subject Spotlight Banner, scannable paginated/grouped verbatim Brückner passages, and clickable entity cross-links everywhere.
   - Works identically on GitHub Pages HTTPS and offline `file://` (split cleanly if needed into `site/data/atlas_v4_core.js` [map geometry, layers, analytics, index] + `site/data/atlas_v4_dossiers.js` [rich multi-domain dossiers & verbatim passages] so initial paint is blazingly fast!).

## Ownership (All Workers on `gemini-helium-high`)
- `helium-ref-resolver`: `scripts/resolve_edition_references.py`, `data/edition_resolved.json`, `data/water_dossiers.json`, `data/resolved_landmarks.json`
- `helium-data-compiler`: `scripts/build_v4_atlas_data.py`, `data/atlas_v4_bundle.json`, `data/validation_report.json`, `site/data/` (`atlas_v4_core.js`, `atlas_v4_dossiers.js`, `geojson/*.geojson`)
- `helium-design-architect`: `DESIGN.md`, `site/` (`index.html`, `css/`, `js/`, `.nojekyll`), `scripts/build_site.py`
- `helium-critic`: adversarial visual & click-interactivity critique across all views (rivers, ponds, watershed, dossiers, subject spotlight, bivariate, analytics, mobile, dark/light)
- `helium-qa-publisher`: `README.md`, `LICENSE`, `tools/qa_verify.mjs`, git repo & GitHub Pages (`Maelkolb/reuss-historischer-atlas-v4`)

## Data Split Contract (`window.REUSS_ATLAS_V4` + `window.REUSS_DOSSIERS_V4`)
1. `site/data/atlas_v4_core.js` sets `window.REUSS_ATLAS_V4`:
   - `meta`, `plates` (10 pure-1870 plates), `polygons` (`fluren_1870`, `territories_1870`, `justizaemter_1870`, `parochien_1870`, `geology_1870`, `forests_organic_1870`, `dialect_zones_1870`), `basemap` (`hillshade`, `relief`, `contours_50m`, `dem_grid`, `rivers` [enriched w/ `id`, `name`, `quote_count`, `mills_along`, `species_count`, `floesse`, `perlmuschel`, `riparian_places`], `ponds` [enriched w/ `id`, `name`, `cluster`, `area_ha`, `parent_place_id`, `quote_count`], `watershed` [enriched w/ `id`, `name`, `quote_count`], `transport_1870`, `dialect_isoglosses`, `parish_links`, `neighbours`), `point_layers` (all 10 richly expanded layers — aiming 4,500–8,000+ georeferenced features!), `places_summary` (lightweight map/search index for all 269+ places), `entity_index` (300–500 notable Brückner subjects/species/minerals/crafts/persons -> `{id, label, kind, domain, count, place_ids, river_ids, pond_ids, pages}`), `analytics` (6 Cross-Book Theses, 4-ribbon 86.7 km Geotransect, 7 Correlations, 8-formation Geognosie Matrix, Territorial & Justizamt Matrix, 14-bin 999–1870 Event Histogram, Bivariate Meta, Regional Records).
2. `site/data/atlas_v4_dossiers.js` sets `window.REUSS_DOSSIERS_V4`:
   - `places`: full rich cross-domain dossiers for every place (complete structured facts, `domain_counts`, `entities_by_domain`, `livestock_breakdown`, `pop_series`, `percentiles`, `facilities`, `persons`, `events`, AND rich verbatim Brückner `quotes` with exact page, block, domain, and live `Thuringia-digital-edition` URLs!).
   - `rivers`: full rich dossiers for all 47+ rivers & brooks (fall, length, basin, tributaries, riparian villages as `place_ids`, water mills, *Flößerei*, pearl mussels, attested fish/fauna/flora, floods, AND verbatim Brückner quotes & edition URLs!).
   - `ponds`: full rich dossiers for pond clusters & individual named ponds (Plothener Teiche + named village ponds, area ha, parent village `place_id`, attested fish/carp/tench fishery facts, verbatim Brückner quotes & edition URLs!).
   - `watersheds`: full rich dossiers for the Elster–Saale & Elbe–Rhein watershed divides with Brückner pp. 9–24, 41–53 quotes!
   - `polygons`: full rich dossiers for territories, Justizämter, Parochien, geognostic formations, Forstreviere, and dialect zones (with resolved quotes & entity highlights!).
