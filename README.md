# Reuss 1870 Historical Handatlas

This interactive digital atlas maps the Principality of Reuß jüngerer Linie using Georg Brückner's *Volks- und Landeskunde des Fürstenthums Reuß j. L.* (Gera: Friedrich Eugen Köhler, 1870) and the [Thuringia Digital Edition](https://maelkolb.github.io/Thuringia-digital-edition/).

Live atlas: https://maelkolb.github.io/reuss-historischer-atlas-v4/

All layers, statistics and cartographic features represent the principality around 1870. No modern comparison datasets appear anywhere in the map or data files: there are no contemporary population totals, twentieth-century reservoirs, modern motorways or recent climate records.

## Corpus and reference resolution

Spatial geometry links directly to Brückner's printed text by resolving entity mentions and full-page passages from the digital edition.

The resolution script scans 848 pages (3,198 text blocks) together with 224 gazetteer articles, 32 active analyses and 125 archived granular analyses. From 31,938 recorded entity mentions, it resolves 31,539 to places or features. The compiled atlas dossiers hold 7,387 verbatim Brückner passages linked to their exact edition page URLs: 6,001 attached to places, 482 to rivers or brooks, 873 to ponds and 31 to watershed divides. All 177 village Fluren and all 269 documented places carry at least one verbatim passage (zero zero-quote places). Cited coverage reaches 645 of the 856 pages in the edition (75.4%).

Named topographical and historical landmarks that previously lived only in text are georeferenced with explicit precision tags. Of 1,053 resolved landmarks (152 exact feature coordinates, 60 river-reach anchors and 841 parent-Flur anchors), 1,050 deduplicated entries enter the ten thematic point layers. In total the mapped corpus holds 3,493 point features after deduplicating co-located peaks: 589 elevation peaks, 504 flora and fauna records, 544 institutions and monuments, 204 mills and industrial sites, 183 deserted settlements (*Wüstungen*) with associated legends, 147 livestock or pond entries, 130 crop or estate records, 72 mining or hammer works, 9 climate stations and 1,111 historical events dated between 999 and 1870.

An inverted spatial index tracks 510 notable subjects covering flora, fauna, aquatic species, rocks, minerals, crops, crafts, institutions, customs and historical persons. Clicking any subject chip inside a dossier or choosing one in search activates the Subject Spatial Spotlight: non-matching Fluren dim while every attested village, river and pond lights up. The active subject persists in the URL hash as `&spotlight=<entity_id>`.

Printed 1867 census totals are preserved verbatim: 38,147 inhabitants in Gera, 27,368 in Schleiz and 22,359 in Lobenstein-Ebersdorf (87,874 in total).

## Clickable hydrography

Every mapped watercourse, pond polygon and watershed divide opens a dedicated hydrography dossier when clicked:

- 47 mapped rivers and brooks (including the Weiße Elster, Saale, Wisenta and Sormitz with their tributaries), showing basin, fall in Prussian feet and metres, riparian villages, mills along their banks, *Flößerei* timber-floating reaches, *Flußperlmuschel* pearl-mussel habitats, attested fauna, floods and verbatim passages.
- 220 mapped pond polygons from the 2,262 ponds documented by Brückner in 1870 (chiefly the Plothener Teiche cluster alongside named village ponds), with area in hectares, parent village links, fishery records and verbatim passages.
- 2 major watershed divides (Elster–Saale and Elbe–Rhein), tied to Brückner's hydrographic chapters (pp. 9–24 and 41–53).

Thin linear features use a 16 px invisible hit-target buffer paired with Prussian-blue hover halos and a 14 px screen-pixel click-snap resolver. When features overlap at the clicked pixel, an inline *Am Klickpunkt* switcher lets the reader step through each matching water feature or polygon.

## Cartographic design

The map sheet follows the conventions of a nineteenth-century *Stieler* Handatlas copperplate print. A translucent rag-paper figure-ground veil sits between the continuous Swiss hillshade relief and the thematic polygons; neighbouring terrain recedes softly so the five fragmented areas of the principality lift off the sheet.

A double copperplate neatline frames the map with dynamic DMS graticule ticks that shift clear of open drawers and the timeline bar. Locally vendored Source Serif 4 and Source Sans 3 carry the editorial typography alongside IBM Plex Mono for lining tabular numerals. Both light rag-paper and dark night-reading palettes apply consistent surface tokens, reinforced label halos and visible focus outlines. Interface labels switch live between German and British English.

The pinned six-tab dossier (`Übersicht`, `Natur`, `Landnutzung`, `Wirtschaft`, `Gesellschaft`, `Geschichte`) prints live domain counts beside each tab label. Inside each tab, clickable Spotlight entity chips sit above paginated verbatim Brückner passages showing six quotes initially with a button to expand the full list.

## Atlas plates and bivariate modes

Ten curated plates (Tafeln I–X) organise the pure-1870 layers and default overlays:

| Plate | Title (German) | Primary layer or mode |
|---|---|---|
| I | Naturraum, Relief & Geognosie | Eight geognostic formations, relief, rivers, watersheds |
| II | Gewässer, Forstreviere, Flora & historische Fauna | Twenty-six organic *Forstreviere*, *Flößerei*, pearl-mussel reaches |
| III | Landnutzung, Bodengüte & Ackerbau | Land-use classification, crops, estates |
| IV | Viehzucht & Teichwirtschaft (1867) | Population density × livestock per 100 inhabitants, proportional donuts |
| V | Bergbau, Schieferbrüche, Eisenhämmer & Gewerbe | Flur area × non-agrarian intensity, 1870 *Chausseen* and railways |
| VI | Territorien, Exklaven, Justizämter & Parochien (1870) | Five territories, eight *Justizämter*, 131 parish links (43 cross-border) |
| VII | Bevölkerung 1867 & Wachstum 1647–1867 | Growth choropleth and proportional 1867 population rings |
| VIII | Besiedlung, Ortsnamen-Schichten & Wüstungen | Elevation × toponymic stratum, 77 *Wüstungen* and legends |
| IX | Mundarten, Isoglossen & Volkskultur | Three dialect zones and four isoglosses |
| X | Landesgeschichte & Zeitleiste (999–1870) | 1,111 dated events synced with the 999–1870 timeline bar |

Four interactive 3×3 bivariate choropleths isolate matching village Fluren on hover or click: elevation against 1647–1867 growth (`biv_elev_growth`), elevation against toponymic stratum (`biv_elev_toponym`), 1867 population density against livestock per 100 inhabitants (`biv_pop_livestock`) and Flur area against non-agrarian intensity (`biv_flur_industry`).

## Cross-book analytical dock

The collapsible bottom dock (`Querschnitt`) holds five linked analytical views:

1. `Befunde` presents six cross-book theses with statistical summaries and direct buttons that load the matching plate or layer:
   - I. Elevation stratification of settlement (ρ = +0.36, +273 m; Kruskal–Wallis H = 24.34, p = 5.177e-06; medians of 282.0 m for Slavic names, 431.0 m for Old German and 555.0 m for woodland-clearance villages).
   - II. Geognosy shaping soil, woodland and industry (44.2% against 14.1% forest cover; 61 of 72 mining and hammer sites on Palaeozoic slate; Zechstein 16.0%, Rotliegend 6.6% forest).
   - III. Two paths of population growth, 1647–1867 (regional totals +355% Gera, +245% Oberland and +197% Schleiz; village medians Gera +187.1%, Lobenstein-Ebersdorf +189.8%, Schleiz +110.1%, n = 151).
   - IV. Water as pre-industrial infrastructure (207 water mills, 37 iron hammers, 2,262 documented ponds, 8 *Flößerei* streams, 47 mapped watercourses).
   - V. Deserted settlements, wars and town fires, 1300–1870 (77 *Wüstungen*, 154 fires and floods, 70 wars and 31 epidemics within 1,111 historical events).
   - VI. Entangled cultural and territorial spaces (5 territories, 70 parishes of which 23 cross borders, 3 dialect zones, 131 parish-filial links with 43 cross-border ties averaging 2.26 km).
2. `Profilschnitt` renders an 86.7 km north–south four-ribbon geotransect and lets the reader draw custom DEM elevation profiles directly on the map in both metric and historical units (*geographische Meilen* and *Wegstunden*).
3. `Korrelation` plots seven scatter comparisons with Pearson and Spearman coefficients, p-values, sample sizes, hover readouts and clicks that open the corresponding place dossier.
4. `Kreuztabelle` builds sortable matrices across eight geognostic formations, three *Landestheile* (matching printed 1867 census totals) and eight *Justizämter*.
5. `Chronologie & Export` pairs a clickable 14-bin event histogram (999–1870) linked to the timeline slider with downloads for the twelve GeoJSON layers and the compiled JSON bundle.

## Offline usage and architecture

This application behaves identically over HTTPS on GitHub Pages and locally via `file://` without a web server or external CDN requests. Leaflet 1.9.4 and all webfont files are vendored under `site/vendor/`.

To keep initial paint fast offline without `fetch()`, compiled data splits across two sequential `<script>` bundles:

- `site/data/atlas_v4_core.js` (6.9 MB): map geometry, hydrography metadata, point layers, `places_summary`, 510-subject `entity_index`, plates I–X and analytics (`window.REUSS_ATLAS_V4`).
- `site/data/atlas_v4_dossiers.js` (6.4 MB): complete six-domain dossiers for places, rivers, ponds, watersheds and polygons with verbatim passages and edition links (`window.REUSS_DOSSIERS_V4`).

Open `site/index.html` directly in a browser for offline reading, or serve `site/` over HTTP.

## Rebuilding and verification

Rebuild the compiled datasets and static site assets with Python 3:

```bash
python scripts/resolve_edition_references.py
python scripts/build_v4_atlas_data.py
python scripts/build_site.py
```

Run the zero-dependency headless Microsoft Edge CDP verification suite (covering local HTTP and offline `file://` modes, pixel-level river, pond and watershed clicks, Subject Spatial Spotlight, six-tab dossiers with quote pagination, all ten plates, bivariate isolation, all five `Querschnitt` tabs, custom DEM profile, bilingual toggle, URL hash deep-linking, zero modern references, zero console or 404 errors and desktop or mobile layouts in light and dark themes):

```bash
node tools/qa_verify.mjs
# Optionally capture verification screenshots:
node tools/qa_verify.mjs --shots-dir ./shots
```

## Repository layout

- `site/`: deployable static atlas (`index.html`, `css/`, `js/`, `img/`, `data/`, `vendor/`, `.nojekyll`).
- `data/`: compiled JSON bundle (`atlas_v4_bundle.json`), resolver outputs (`edition_resolved.json`, `water_dossiers.json`, `resolved_landmarks.json`) and `validation_report.json`.
- `geo/`: prepared pure-1870 vector and DEM base geometry.
- `scripts/`: Python pipeline for reference resolution, atlas compilation and site assembly.
- `tools/qa_verify.mjs`: headless Edge CDP verification script.
- `ARCHITECTURE_V4.md` and `DESIGN.md`: data split contract and cartographic design specification.

## Licence and sources

Software source code is released under the MIT Licence and compiled historical datasets and documentation under CC BY 4.0; see [LICENSE](LICENSE) for full terms and attributions. Primary source: Georg Brückner, *Volks- und Landeskunde des Fürstenthums Reuß j. L.* (Gera 1870), digitised by the Bayerische Staatsbibliothek München and published in the digital text edition linked above. Elevation relief derives from Mapzen / AWS Open Data Terrarium DEM tiles (SRTM, GMTED, EU-DEM), base geometries from OpenStreetMap (ODbL 1.0) and place concordances from GeoNames (CC BY 4.0) and Wikidata (CC0 1.0).
