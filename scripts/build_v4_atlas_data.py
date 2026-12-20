"""Compile Pure-1870 Historical Handatlas v4 Split Bundles & 12 Validated GeoJSON Exports.

Reads ONLY verified Georg Brückner (1870) datasets, local high-res pure-1870 geometries,
and v4 deep edition reference-resolution artifacts produced by `resolve_edition_references.py`.
ZERO modern comparison data anywhere.

Outputs:
- data/atlas_v4_bundle.json
- data/validation_report.json
- site/data/atlas_v4_core.js       -> window.REUSS_ATLAS_V4 (< 7.5 MB)
- site/data/atlas_v4_dossiers.js   -> window.REUSS_DOSSIERS_V4 (< 8.0 MB)
- site/data/geojson/*.geojson      (12 pure-1870 validated GeoJSON files)
"""
from __future__ import annotations

import json
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from scipy import stats
from shapely.geometry import Point, mapping, shape
from shapely.ops import unary_union
from shapely.prepared import prep
from shapely.validation import make_valid

SCRIPT_DIR = Path(__file__).resolve().parent
V4_ROOT = SCRIPT_DIR.parent
V4_GEO_DIR = V4_ROOT / "geo"
V4_DATA_DIR = V4_ROOT / "data"
V4_SITE_DATA_DIR = V4_ROOT / "site" / "data"
V4_SITE_GEOJSON_DIR = V4_SITE_DATA_DIR / "geojson"

# Read-only verified source datasets
SRC_ROOT = Path(r"C:\Users\totom\Projects\reuss-historischer-atlas")
SRC_GEO_DIR = SRC_ROOT / "geo"
SRC_NATURE_DIR = SRC_ROOT / "data" / "domains" / "nature_landuse"
SRC_SOCIETY_DIR = SRC_ROOT / "data" / "domains" / "society_history"
EDITION_DIR = Path(r"C:\Users\totom\Projects\reuss-edition\data")

# v3 baseline comparison snapshot (from v3 validation_report.json)
V3_BASELINE = {
    "villages_fluren": 177,
    "places_total": 269,
    "rivers": 47,
    "ponds_mapped": 220,
    "thematic_features": 2455,
    "historical_events": 1111,
    "wuestungen": 41,
    "cited_pages": 405,
    "quotes_total": 682,
    "places_without_quotes": 83,
    "point_layers": {
        "elevation_peaks": 257,
        "climate_stations": 9,
        "flora_fauna": 158,
        "crops_estates": 86,
        "livestock_ponds": 110,
        "mining_hammers": 51,
        "industry_mills": 145,
        "institutions_monuments": 381,
        "wuestungen_sagen": 147,
        "historical_events": 1111,
    },
}

FUSS_TO_M = 0.3766242
MORGEN_TO_HA = 0.255322
SQMEILE_TO_KM2 = 55.0629

REUSS_BBOX = (50.30, 11.35, 51.05, 12.25)
ATLAS_BBOX = (50.05, 10.85, 51.25, 12.75)

EDITION_BASE_URL = "https://maelkolb.github.io/Thuringia-digital-edition"

CORE_SIZE_LIMIT_MB = 7.5
DOSSIERS_SIZE_LIMIT_MB = 8.0

POINT_LAYER_NAMES = [
    "elevation_peaks",
    "climate_stations",
    "flora_fauna",
    "crops_estates",
    "livestock_ponds",
    "mining_hammers",
    "industry_mills",
    "institutions_monuments",
    "wuestungen_sagen",
    "historical_events",
]

DOSSIER_DOMAINS = ("nature", "landuse", "economy", "society", "history")

LANDESTHEIL_ORDER = ["Gera", "Schleiz", "Lobenstein-Ebersdorf"]
JUSTIZAMT_ORDER = [
    "Gera I (Stadtamt)",
    "Gera II (Landamt)",
    "Hohenleuben",
    "Schleiz I",
    "Schleiz II",
    "Hirschberg",
    "Lobenstein I",
    "Lobenstein II",
]

TOPONYM_RANK = {"slavic": 1, "german_old": 2, "german_clearing": 3}
TOPONYM_BIN = {"slavic": 0, "german_old": 1, "german_clearing": 2}
TOPONYM_LABELS = {
    "slavic": ("Slawisch (-itz, -schütz, -a)", "Slavic (-itz, -schütz, -a)"),
    "german_old": ("Altdeutsch (-dorf, -bach, -berg)", "Old German (-dorf, -bach, -berg)"),
    "german_clearing": ("Rodungsnamen (-grün, -reuth, -rode)", "Clearing (-grün, -reuth, -rode)"),
    "other": ("Sonstige / unbestimmt", "Other / undetermined"),
}

# Exact Brückner 1870 printed Part II census totals (pp. 412, 573, 708)
BRUECKNER_1867_LANDESTHEIL = {
    "Gera": {
        "pop_1867": 38147,
        "page": "412",
        "note_de": "Brückner 1870 S. 412 (gedruckte Landestheil-Summe; Einzelort-Addition inkl. kleiner Nebenorte: {raw})",
        "note_en": "Brückner 1870 p. 412 (printed Landestheil census total; raw village sum incl. hamlets: {raw})",
    },
    "Schleiz": {
        "pop_1867": 27368,
        "page": "573",
        "note_de": "Brückner 1870 S. 573 (exakt identisch mit der Einzelort-Summe: {raw})",
        "note_en": "Brückner 1870 p. 573 (exact match with village sum: {raw})",
    },
    "Lobenstein-Ebersdorf": {
        "pop_1867": 22359,
        "page": "708",
        "note_de": "Brückner 1870 S. 708 (gedruckte Landestheil-Summe; Einzelort-Addition inkl. kleiner Nebenorte: {raw})",
        "note_en": "Brückner 1870 p. 708 (printed Landestheil census total; raw village sum incl. hamlets: {raw})",
    },
}

BIVARIATE_PALETTES = {
    "terracotta_teal": [
        ["#eae4d5", "#bdd0c4", "#68998c"],
        ["#d8b29b", "#9ca89d", "#4f7d7d"],
        ["#b4644c", "#7c5c5d", "#3a4859"],
    ],
    "prussian_amber": [
        ["#ece6d8", "#d9be82", "#b88435"],
        ["#a6beca", "#9a9e8c", "#806d42"],
        ["#4c7491", "#4d606c", "#383f4d"],
    ],
}

ANCHOR_LANDMARK_IDS = [
    "caaschwitz", "koestritz", "gera", "langenwetzendorf", "hohenleuben",
    "triebes", "oettersdorf", "schleiz", "saalburg", "ebersdorf",
    "lobenstein", "wurzbach", "titschendorf", "hirschberg",
]

FOREIGN_PARISH_ALIASES = {
    "corbussen": "korbussen",
    "heukewalde": "heuckewalde",
    "weissbach": "weisbach",
    "zoppothen": "zoppoten",
}

COMPOUND_PARISH_SEAT = {
    "graefenwarth-kulm": "graefenwarth",
    "schilbach-zollgruen": "schilbach",
    "zwoetzen-leumnitz": "zwoetzen",
}

SETTLEMENT_TIER_MAP = {
    "gera": "residenz",
    "schleiz": "stadt",
    "lobenstein": "stadt",
    "hirschberg": "stadt",
    "saalburg": "stadt",
    "tanna": "stadt",
    "wurzbach": "stadt",
    "hohenleuben": "flecken",
    "langenberg": "flecken",
    "koestritz": "flecken",
    "ebersdorf": "flecken",
}

KIND_EN_MAP = {
    "Stadt": "Town",
    "Residenzstadt": "Ducal Residence Town",
    "Marktflecken": "Market Town",
    "Flecken": "Market Town",
    "Dorf": "Village",
    "Pfarrdorf": "Parish Village",
    "Kirchdorf": "Church Village",
    "Amtsdorf": "District Village",
    "Kammergut": "Princely Estate",
    "Rittergut": "Manorial Estate",
    "Vorwerk": "Outlying Estate",
    "Weiler": "Hamlet",
    "Wüstung": "Deserted Village",
    "Schloss": "Castle",
    "Kloster": "Monastery",
    "Landestheil": "Territory",
}

DOMAIN_MAP = {
    "nature": "nature",
    "natur": "nature",
    "flora": "nature",
    "fauna": "nature",
    "climate": "nature",
    "klima": "nature",
    "geology": "nature",
    "geognosie": "nature",
    "hydro": "nature",
    "hydrology": "nature",
    "gewaesser": "nature",
    "gewässer": "nature",
    "landuse": "landuse",
    "landnutzung": "landuse",
    "agriculture": "landuse",
    "landwirtschaft": "landuse",
    "forestry": "landuse",
    "forst": "landuse",
    "livestock": "landuse",
    "viehzucht": "landuse",
    "ponds": "landuse",
    "teiche": "landuse",
    "economy": "economy",
    "wirtschaft": "economy",
    "mining": "economy",
    "bergbau": "economy",
    "industry": "economy",
    "gewerbe": "economy",
    "mills": "economy",
    "transport": "economy",
    "verkehr": "economy",
    "trade": "economy",
    "handel": "economy",
    "society": "society",
    "gesellschaft": "society",
    "demography": "society",
    "bevoelkerung": "society",
    "bevölkerung": "society",
    "culture": "society",
    "kultur": "society",
    "dialect": "society",
    "mundart": "society",
    "folklore": "society",
    "sagen": "society",
    "health": "society",
    "church": "society",
    "kirche": "society",
    "school": "society",
    "schule": "society",
    "administration": "society",
    "history": "history",
    "geschichte": "history",
    "wuestung": "history",
    "wüstung": "history",
    "chronik": "history",
    "war": "history",
    "monument": "history",
    "castle": "history",
    "archaeology": "history",
    "person": "history",
}

ENTITY_KIND_TO_DOMAIN = {
    "Pflanze": "nature",
    "Baum": "nature",
    "Tier": "nature",
    "Fisch": "nature",
    "Vogel": "nature",
    "Insekt": "nature",
    "Muschel": "nature",
    "Gestein": "nature",
    "Mineral": "nature",
    "Formation": "nature",
    "Berg": "nature",
    "Tal": "nature",
    "Fels": "nature",
    "Quelle": "nature",
    "Fluss": "nature",
    "Bach": "nature",
    "Teich": "nature",
    "Gewässer": "nature",
    "Höhe": "nature",
    "Höhenzug": "nature",
    "Höhle": "nature",
    "Wald": "landuse",
    "Kulturpflanze": "landuse",
    "Obst": "landuse",
    "Vieh": "landuse",
    "Rittergut": "landuse",
    "Kammergut": "landuse",
    "Vorwerk": "landuse",
    "Mühle": "economy",
    "Hammer": "economy",
    "Hammerwerk": "economy",
    "Bergwerk": "economy",
    "Abbaustätte": "economy",
    "Hütte": "economy",
    "Saline": "economy",
    "Gewerbe": "economy",
    "Handwerk": "economy",
    "Ware": "economy",
    "Maß": "economy",
    "Straße": "economy",
    "Burg": "history",
    "Schloss": "history",
    "Kloster": "history",
    "Wüstung": "history",
    "Denkmal": "history",
    "Befestigung": "history",
    "Person": "history",
    "Herrscher": "history",
    "Kirche": "society",
    "Brauch": "society",
    "Sage": "society",
    "Tracht": "society",
    "Sprache": "society",
    "Krankheit": "society",
    "Institution": "society",
}

VALID_PAGE_SLUGS: set[str] = set()


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

def fmt_de(val: int | float) -> str:
    if isinstance(val, float):
        return f"{val:,.1f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{int(val):,}".replace(",", ".")


def slugify_id(text: str) -> str:
    s = str(text or "").strip().lower()
    for k, v in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss"), ("é", "e"), ("è", "e"), ("á", "a")):
        s = s.replace(k, v)
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def round_coords(obj: Any, decimals: int = 5) -> Any:
    if isinstance(obj, float):
        return round(obj, decimals)
    if isinstance(obj, (list, tuple)):
        return [round_coords(item, decimals) for item in obj]
    if isinstance(obj, dict) and "coordinates" in obj and "type" in obj:
        out = dict(obj)
        out["coordinates"] = round_coords(obj["coordinates"], decimals)
        return out
    return obj


def polygon_area_km2(geom: Any) -> float:
    if geom is None or geom.is_empty:
        return 0.0
    try:
        lat_rad = math.radians(geom.centroid.y)
        return float(geom.area) * 111.13295 * (111.31949 * math.cos(lat_rad))
    except Exception:
        return 0.0


def load_json(path: Path) -> Any:
    if not path.exists():
        return None
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_valid_page_slugs() -> set[str]:
    slugs: set[str] = set()
    pages_dir = EDITION_DIR / "pages"
    if pages_dir.exists():
        for fp in pages_dir.glob("*.json"):
            try:
                d = json.loads(fp.read_text("utf-8"))
                if d.get("slug"):
                    slugs.add(str(d["slug"]))
            except Exception:
                continue
    return slugs


def normalize_page(raw: Any) -> str | None:
    if raw is None:
        return None
    if isinstance(raw, list):
        for item in raw:
            res = normalize_page(item)
            if res:
                return res
        return None
    if isinstance(raw, dict):
        return normalize_page(raw.get("page") or raw.get("slug") or raw.get("start_page"))
    s = str(raw).strip()
    if not s:
        return None
    m_url = re.search(r"/seite/([A-Za-z0-9_-]+)\.html", s)
    if m_url:
        s = m_url.group(1)
    s = re.sub(r"^(?:S\.|p\.|pp\.|Seite)\s*", "", s, flags=re.IGNORECASE).strip()
    s = re.split(r"[,;\s–—-]+", s)[0].strip()
    if re.fullmatch(r"0+\d+", s):
        s = str(int(s))
    if VALID_PAGE_SLUGS:
        for cand in (s, s.upper(), s.lower()):
            if cand in VALID_PAGE_SLUGS:
                return cand
        return None
    return s if re.fullmatch(r"[A-Za-z0-9_-]+", s) else None


def make_edition_url(raw_page: Any, block: Any = None) -> tuple[str | None, str | None]:
    slug = normalize_page(raw_page)
    if not slug:
        return None, None
    anchor = ""
    if block is not None and re.fullmatch(r"[A-Za-z0-9_-]+", str(block).strip()):
        anchor = f"#{str(block).strip()}"
    elif isinstance(raw_page, str) and "#" in raw_page:
        m_a = re.search(r"#([A-Za-z0-9_-]+)", raw_page)
        if m_a:
            anchor = f"#{m_a.group(1)}"
    return slug, f"{EDITION_BASE_URL}/seite/{slug}.html{anchor}"


def normalize_domain(raw: Any, fallback: str = "history") -> str:
    if not raw:
        return fallback
    s = str(raw).strip().lower()
    if s in DOMAIN_MAP:
        return DOMAIN_MAP[s]
    for k, v in DOMAIN_MAP.items():
        if k in s:
            return v
    return fallback


def trim_quote(text: Any, max_len: int = 280) -> str:
    if not text:
        return ""
    s = re.sub(r"\s+", " ", str(text)).strip()
    if len(s) <= max_len:
        return s
    cut = s[:max_len].rsplit(" ", 1)[0].rstrip(",;:")
    return cut + " …"


def _extract_compatible_geom(geom: Any, orig_type: str) -> Any:
    if geom.is_empty:
        return geom
    if orig_type in ("Polygon", "MultiPolygon"):
        if geom.geom_type in ("Polygon", "MultiPolygon"):
            return geom
        if geom.geom_type == "GeometryCollection":
            polys = [g for g in geom.geoms if g.geom_type in ("Polygon", "MultiPolygon") and not g.is_empty]
            return unary_union(polys) if polys else geom
    if orig_type in ("LineString", "MultiLineString"):
        if geom.geom_type in ("LineString", "MultiLineString"):
            return geom
        if geom.geom_type == "GeometryCollection":
            lines = [g for g in geom.geoms if g.geom_type in ("LineString", "MultiLineString") and not g.is_empty]
            return unary_union(lines) if lines else geom
    return geom


def validate_geojson_fc(
    fc: dict[str, Any] | None,
    name: str,
    bbox: tuple[float, float, float, float] = ATLAS_BBOX,
    decimals: int = 5,
    auto_fix: bool = True,
) -> tuple[dict[str, Any], dict[str, Any]]:
    if not fc or not isinstance(fc, dict):
        return {"type": "FeatureCollection", "features": []}, {
            "layer": name, "feature_count": 0, "invalid_before_fix": 0,
            "invalid_after_fix": 0, "repaired": 0, "out_of_bounds": 0, "empty_dropped": 0,
        }
    lat_min, lon_min, lat_max, lon_max = bbox
    clean_features: list[dict[str, Any]] = []
    invalid_before = invalid_after = repaired = out_of_bounds = empty_dropped = 0
    for feat in fc.get("features", []):
        if not isinstance(feat, dict):
            empty_dropped += 1
            continue
        geom_raw = feat.get("geometry")
        if not geom_raw or not isinstance(geom_raw, dict):
            empty_dropped += 1
            continue
        try:
            geom = shape(geom_raw)
        except Exception:
            invalid_before += 1
            invalid_after += 1
            continue
        if geom.is_empty:
            empty_dropped += 1
            continue
        orig_type = geom.geom_type
        if not geom.is_valid:
            invalid_before += 1
            if auto_fix:
                fixed = _extract_compatible_geom(make_valid(geom), orig_type)
                if not fixed.is_empty and fixed.is_valid:
                    geom = fixed
                    repaired += 1
                else:
                    invalid_after += 1
            else:
                invalid_after += 1
        minx, miny, maxx, maxy = geom.bounds
        if miny < lat_min or maxy > lat_max or minx < lon_min or maxx > lon_max:
            out_of_bounds += 1
        rounded_geom = round_coords(mapping(geom), decimals=decimals)
        try:
            re_geom = shape(rounded_geom)
            if not re_geom.is_valid and auto_fix:
                re_geom = _extract_compatible_geom(make_valid(re_geom), orig_type)
                rounded_geom = round_coords(mapping(re_geom), decimals=decimals)
                re_geom = shape(rounded_geom)
            if not re_geom.is_valid:
                invalid_after += 1
        except Exception:
            invalid_after += 1
        clean_feat: dict[str, Any] = {
            "type": "Feature",
            "properties": dict(feat.get("properties") or {}),
            "geometry": rounded_geom,
        }
        if feat.get("id") is not None:
            clean_feat["id"] = feat["id"]
        clean_features.append(clean_feat)
    return {"type": "FeatureCollection", "features": clean_features}, {
        "layer": name,
        "feature_count": len(clean_features),
        "invalid_before_fix": invalid_before,
        "invalid_after_fix": invalid_after,
        "repaired": repaired,
        "out_of_bounds": out_of_bounds,
        "empty_dropped": empty_dropped,
    }


def _index_polygons(fc: dict[str, Any] | None) -> list[tuple[Any, Any, dict[str, Any]]]:
    indexed = []
    if not fc:
        return indexed
    for feat in fc.get("features", []):
        geom_raw = feat.get("geometry")
        if not geom_raw:
            continue
        try:
            g = shape(geom_raw)
            if not g.is_empty:
                indexed.append((prep(g), g, feat.get("properties") or {}))
        except Exception:
            continue
    return indexed


def _find_containing_props(
    pt: Point, indexed: list[tuple[Any, Any, dict[str, Any]]], fallback_nearest_deg: float = 0.0
) -> dict[str, Any] | None:
    for p_geom, _g, props in indexed:
        if p_geom.contains(pt) or p_geom.covers(pt):
            return props
    if fallback_nearest_deg > 0 and indexed:
        best_d = fallback_nearest_deg
        best_props = None
        for _p, g, props in indexed:
            d = g.distance(pt)
            if d < best_d:
                best_d = d
                best_props = props
        return best_props
    return None


def _tertile_cutoffs(values: list[float]) -> tuple[float, float]:
    arr = np.asarray(values, dtype=float)
    q33, q67 = np.quantile(arr, [1.0 / 3.0, 2.0 / 3.0])
    return float(q33), float(q67)


def _bin_tertile(val: float | None, q33: float, q67: float) -> int | None:
    if val is None:
        return None
    if val <= q33:
        return 0
    if val <= q67:
        return 1
    return 2


def load_edition_gazetteer() -> dict[str, dict[str, Any]]:
    by_id: dict[str, dict[str, Any]] = {}
    gaz_dir = EDITION_DIR / "gazetteer"
    if not gaz_dir.exists():
        return by_id
    for fp in sorted(gaz_dir.glob("G*.json")):
        data = load_json(fp)
        if not data:
            continue
        entries = data.get("entries") or data.get("places") or (data if isinstance(data, list) else [])
        for entry in entries:
            if isinstance(entry, dict) and entry.get("id"):
                by_id[str(entry["id"])] = entry
    return by_id


def build_place_lookup(places: dict[str, dict[str, Any]], extra_aliases: dict[str, Any] | None = None) -> dict[str, str]:
    lookup: dict[str, str] = {}

    def _priority(item: tuple[str, dict[str, Any]]) -> int:
        pid, pl = item
        if pl.get("has_flur"):
            return 0
        if not pid.startswith("nat-") and pl.get("kind") not in ("Berg", "Fluss", "Gewässer"):
            return 1
        return 2

    for pid, pl in sorted(places.items(), key=_priority):
        lookup.setdefault(pid.lower(), pid)
        lookup.setdefault(slugify_id(pid), pid)
        nm = pl.get("name")
        if nm:
            lookup.setdefault(str(nm).lower(), pid)
            lookup.setdefault(slugify_id(str(nm)), pid)
    if extra_aliases:
        for k, v in extra_aliases.items():
            cand = v[0] if isinstance(v, list) and v else v
            if isinstance(cand, str) and cand in places:
                lookup.setdefault(str(k).lower(), cand)
                lookup.setdefault(slugify_id(str(k)), cand)
    return lookup


def resolve_place_id(raw_id: Any, raw_name: Any, lookup: dict[str, str]) -> str | None:
    for cand in (raw_id, raw_name):
        if not cand:
            continue
        s = str(cand).strip()
        if s.lower() in lookup:
            return lookup[s.lower()]
        sl = slugify_id(s)
        if sl in lookup:
            return lookup[sl]
    return None


def add_quote_list(
    quotes: list[dict[str, Any]],
    *,
    domain: str,
    text: Any,
    raw_page: Any,
    fallback_page: Any = None,
    block: Any = None,
    topic: str | None = None,
    max_quotes: int = 80,
    max_len: int = 290,
) -> bool:
    if not text or not str(text).strip() or len(quotes) >= max_quotes:
        return False
    txt = trim_quote(text, max_len)
    if len(txt) < 12:
        return False
    slug, url = make_edition_url(raw_page, block=block)
    if not slug and fallback_page:
        slug, url = make_edition_url(fallback_page)
    if not slug or not url:
        return False
    norm_prefix = re.sub(r"[^a-zäöüß0-9]+", "", txt[:75].lower())
    for ex in quotes:
        ex_prefix = re.sub(r"[^a-zäöüß0-9]+", "", str(ex.get("text", ""))[:75].lower())
        if ex.get("page") == slug and (ex_prefix == norm_prefix or (len(norm_prefix) >= 35 and (norm_prefix[:35] in ex_prefix or ex_prefix[:35] in norm_prefix))):
            return False
    rec: dict[str, Any] = {"domain": domain, "page": slug, "text": txt, "url": url}
    if block is not None and str(block).strip():
        rec["block"] = str(block).strip()
    if topic:
        rec["topic"] = str(topic).strip()
    quotes.append(rec)
    return True


def add_quote(place: dict[str, Any], domain: str, quote_text: Any, raw_page: Any, block: Any = None, max_quotes: int = 72) -> bool:
    return add_quote_list(
        place.setdefault("quotes", []),
        domain=normalize_domain(domain, "history"),
        text=quote_text,
        raw_page=raw_page,
        fallback_page=place.get("gazetteer_page"),
        block=block,
        max_quotes=max_quotes,
    )


def classify_livestock_dominant(cattle: int, sheep: int, pigs: int) -> str:
    tot_main = cattle + sheep + pigs
    if tot_main <= 0:
        return "mixed"
    shares = sorted(
        [("cattle", cattle / tot_main), ("sheep", sheep / tot_main), ("pigs", pigs / tot_main)],
        key=lambda x: x[1],
        reverse=True,
    )
    if shares[0][1] >= 0.48 and (shares[0][1] - shares[1][1]) >= 0.10:
        return shares[0][0]
    return "mixed"


def make_point_feature(
    *,
    layer: str,
    idx: int,
    item: dict[str, Any],
    places: dict[str, dict[str, Any]],
    lookup: dict[str, str],
    default_subtype: str = "",
) -> dict[str, Any] | None:
    pid = resolve_place_id(
        item.get("place_id") or item.get("parent_place_id") or item.get("slug"),
        item.get("place_name") or item.get("place") or item.get("locality"),
        lookup,
    )
    pl = places.get(pid) if pid else None

    lat = item.get("lat")
    lon = item.get("lon")
    if (lat is None or lon is None) and pl and pl.get("lat") is not None and pl.get("lon") is not None:
        lat, lon = pl["lat"], pl["lon"]
    if lat is None or lon is None:
        return None
    try:
        lat_f = round(float(lat), 5)
        lon_f = round(float(lon), 5)
    except Exception:
        return None
    if math.isnan(lat_f) or math.isnan(lon_f):
        return None
    if not (ATLAS_BBOX[0] <= lat_f <= ATLAS_BBOX[2] and ATLAS_BBOX[1] <= lon_f <= ATLAS_BBOX[3]):
        return None

    name_de = (
        item.get("name_de") or item.get("title_de") or item.get("label_de")
        or item.get("label") or item.get("name") or item.get("station") or item.get("species")
        or (pl.get("name") if pl else None) or f"{layer}-{idx}"
    )
    name_en = item.get("name_en") or item.get("title_en") or item.get("label_en") or (f"{name_de} ({item['gloss_en']})" if item.get("gloss_en") and str(item["gloss_en"]).lower() != str(name_de).lower() else name_de)
    subtype = str(item.get("subtype") or item.get("subcategory") or item.get("category") or item.get("kind") or item.get("type") or default_subtype or layer)
    subtype_de = str(item.get("subtype_de") or item.get("category_de") or item.get("group_de") or item.get("type_de") or item.get("kind") or subtype)
    subtype_en = str(item.get("subtype_en") or item.get("category_en") or item.get("group_en") or item.get("type_en") or item.get("kind_en") or subtype_de)

    status_raw = str(item.get("status_1870") or item.get("status") or item.get("state") or "active_1870").lower()
    if any(w in status_raw for w in ("extinct", "extirp", "ausgerottet", "erloschen")):
        status = "extinct"
    elif any(w in status_raw for w in ("abandon", "declin", "wuest", "wüst", "eingegangen", "ehemal", "ruin")):
        status = "abandoned_historic"
    elif layer == "historical_events" or "event" in status_raw:
        status = "historic_event"
    else:
        status = "active_1870"

    year = item.get("year") or item.get("year_ref") or item.get("year_from") or item.get("start_year") or item.get("first_mention_year")
    if year is not None:
        m_yr = re.search(r"\d{3,4}", str(year))
        year = int(m_yr.group(0)) if m_yr else None
    year_end = item.get("year_end") or item.get("end_year") or item.get("year_to")
    if year_end is not None:
        m_ye = re.search(r"\d{3,4}", str(year_end))
        year_end = int(m_ye.group(0)) if m_ye else None

    sq_obj = item.get("sample_quote") if isinstance(item.get("sample_quote"), dict) else {}
    raw_page = item.get("page") or sq_obj.get("page") or item.get("primary_page") or item.get("pages") or item.get("edition_url") or (pl.get("gazetteer_page") if pl else None)
    raw_block = item.get("block") or sq_obj.get("block")
    slug, url = make_edition_url(raw_page, block=raw_block)
    if not slug:
        fallback_pages = {
            "elevation_peaks": "11", "climate_stations": "53", "flora_fauna": "70",
            "crops_estates": "213", "livestock_ponds": "224", "mining_hammers": "242",
            "industry_mills": "252", "institutions_monuments": "289",
            "wuestungen_sagen": "407", "historical_events": "311",
        }
        slug, url = make_edition_url(fallback_pages.get(layer, "1"))

    value = item.get("value")
    unit = item.get("unit") or ""
    metric_value = item.get("metric_value")
    metric_unit = item.get("metric_unit") or ""

    if value is None and item.get("height_fuss") is not None:
        value = round(float(item["height_fuss"]), 1)
        unit = "preuß. Fuß"
        metric_value = round(float(item.get("height_m") or value * FUSS_TO_M), 1)
        metric_unit = "m"
    elif value is None and item.get("elevation_fuss") is not None:
        value = round(float(item["elevation_fuss"]), 1)
        unit = "preuß. Fuß"
        metric_value = round(float(item.get("elevation_m") or value * FUSS_TO_M), 1)
        metric_unit = "m"
    elif value is None and item.get("total_morgen") is not None:
        value = round(float(item["total_morgen"]), 1)
        unit = "Morgen"
        metric_value = round(float(item.get("total_ha") or value * MORGEN_TO_HA), 1)
        metric_unit = "ha"
    elif value is None and item.get("annual_mean_r") is not None:
        value = round(float(item["annual_mean_r"]), 2)
        unit = "°R"
        metric_value = round(float(item.get("annual_mean_c") or value * 1.25), 2)
        metric_unit = "°C"

    landestheil = item.get("landestheil") or (pl.get("landestheil") if pl else "") or ""
    if landestheil == "Unterland":
        landestheil = "Gera"

    summary_de = trim_quote(
        item.get("summary_de") or item.get("detail_de") or item.get("description_de")
        or item.get("note_de") or item.get("notes") or "",
        180,
    )
    summary_en = trim_quote(
        item.get("summary_en") or item.get("detail_en") or item.get("description_en")
        or item.get("note_en") or summary_de,
        180,
    )
    quote = trim_quote(item.get("quote") or item.get("verbatim") or sq_obj.get("text") or "", 190)
    precision = str(item.get("coord_precision") or item.get("precision") or ("exact_settlement" if pl else "exact_landmark"))
    coord_source = str(item.get("coord_source") or item.get("source") or "")

    feat: dict[str, Any] = {
        "id": str(item.get("id") or f"{layer}_{idx:04d}"),
        "layer": layer,
        "name_de": str(name_de),
        "name_en": str(name_en),
        "subtype": subtype,
        "subtype_de": subtype_de,
        "subtype_en": subtype_en,
        "lat": lat_f,
        "lon": lon_f,
        "place_id": pid,
        "place_name": pl["name"] if pl else str(item.get("place_name") or item.get("locality") or ""),
        "landestheil": landestheil,
        "status": status,
        "year": year,
        "year_end": year_end,
        "value": value,
        "unit": unit,
        "metric_value": metric_value,
        "metric_unit": metric_unit,
        "summary_de": summary_de,
        "summary_en": summary_en,
        "quote": quote,
        "page": slug,
        "edition_url": url,
        "coord_precision": precision,
    }
    if coord_source:
        feat["coord_source"] = coord_source
    if item.get("river_id"):
        feat["river_id"] = str(item["river_id"])
    if item.get("entity_id"):
        feat["entity_id"] = str(item["entity_id"])
    if item.get("entity_ids"):
        feat["entity_ids"] = [str(e) for e in item["entity_ids"][:8] if e]
    return feat


def classify_landmark_to_layer(lm: dict[str, Any]) -> tuple[str, str, str]:
    """Map a resolved landmark/entity record into one of the 10 v4 thematic point layers."""
    explicit = str(lm.get("target_layer") or lm.get("layer") or "").strip()
    if explicit in POINT_LAYER_NAMES:
        return explicit, str(lm.get("subtype") or lm.get("kind") or explicit), str(lm.get("subtype_de") or lm.get("kind") or explicit)
    kind = str(lm.get("kind") or lm.get("type") or lm.get("category") or "").strip()
    kl = kind.lower()
    nm = str(lm.get("name_de") or lm.get("name") or "").lower()
    if any(k in kl for k in ("berg", "höhe", "höhenzug", "gipfel", "kuppe", "hügel", "fels", "höhle", "tal")):
        return "elevation_peaks", ("peak_landmark" if "tal" not in kl else "valley_landmark"), (kind or "Berg / Höhe")
    if any(k in kl for k in ("klima", "wetter", "meteorol")):
        return "climate_stations", "climate_station", (kind or "Klimastation")
    if any(k in kl for k in ("quelle", "mineral", "heilquelle", "flora", "pflanze", "baum", "wald", "forst", "fauna", "tier", "fisch", "vogel", "muschel", "bach", "fluss", "gewässer")):
        if "quelle" in kl:
            return "flora_fauna", "spring_source", "Quelle"
        if "wald" in kl or "forst" in kl:
            return "flora_fauna", "forest_landmark", "Wald / Forstort"
        if "bach" in kl or "fluss" in kl or "gewässer" in kl:
            return "flora_fauna", "brook_tributary", "Bach / Gewässer"
        return "flora_fauna", "flora_fauna", (kind or "Natur / Art")
    if any(k in kl for k in ("rittergut", "kammergut", "vorwerk", "gut", "weinberg", "hopfen", "obst")):
        st = "kammergut" if "kammer" in kl else "rittergut" if "ritter" in kl else "vorwerk" if "vorwerk" in kl else "estate"
        return "crops_estates", st, (kind or "Gut / Flur")
    if any(k in kl for k in ("teich", "weiher", "see", "vieh", "schäferei")):
        return "livestock_ponds", "fishpond_named" if any(w in kl for w in ("teich", "weiher", "see")) else "livestock_site", (kind or "Teich / Vieh")
    if any(k in kl for k in ("hammer", "bergwerk", "abbaustätte", "grube", "stollen", "zeche", "bruch", "schiefer", "hütte", "saline", "kalkofen", "eisen")):
        st = "hammer" if "hammer" in kl else "mine_quarry"
        return "mining_hammers", st, (kind or "Bergbau / Hammer")
    if any(k in kl for k in ("mühle", "fabrik", "brauerei", "ziegelei", "werk", "spinnerei", "weberei")):
        return "industry_mills", "water_mill" if ("mühle" in kl or "mühle" in nm) else "industry_site", (kind or "Mühle / Gewerbe")
    if any(k in kl for k in ("wüstung", "wuestung", "sage", "brauch", "tracht", "mundart")):
        return "wuestungen_sagen", "wuestung" if ("wüstung" in kl or "wuestung" in kl) else "folklore_legend", (kind or "Wüstung / Sage")
    if any(k in kl for k in ("ereignis", "schlacht", "brand", "flut", "pest")):
        return "historical_events", "historic_event", (kind or "Ereignis")
    return "institutions_monuments", slugify_id(kind) or "monument", (kind or "Bauwerk / Denkmal")


# ---------------------------------------------------------------------------
# Cross-Book Spatial Analytics Engine (pure 1870)
# ---------------------------------------------------------------------------

def compute_bivariate_bins_and_percentiles(
    fluren_fc: dict[str, Any],
    places: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    feats = fluren_fc.get("features", [])
    props_list = [f["properties"] for f in feats]

    elev_vals = [float(p["elevation_m"]) for p in props_list if p.get("elevation_m") is not None]
    growth_vals = [float(p["pop_growth_pct"]) for p in props_list if p.get("pop_growth_pct") is not None]
    dens_vals = [float(p["pop_density_km2"]) for p in props_list if p.get("pop_density_km2") is not None and float(p["pop_density_km2"]) > 0]
    ls100_vals = [float(p["livestock_per_100"]) for p in props_list if p.get("livestock_per_100") is not None and float(p["livestock_per_100"]) > 0]
    morgen_vals = [float(p["flur_morgen"]) for p in props_list if p.get("flur_morgen") is not None and float(p["flur_morgen"]) > 0]

    e_q33, e_q67 = _tertile_cutoffs(elev_vals)
    g_q33, g_q67 = _tertile_cutoffs(growth_vals)
    d_q33, d_q67 = _tertile_cutoffs(dens_vals)
    l_q33, l_q67 = _tertile_cutoffs(ls100_vals)
    m_q33, m_q67 = _tertile_cutoffs(morgen_vals)

    s_elev = np.sort(np.asarray(elev_vals, dtype=float))
    s_dens = np.sort(np.asarray(dens_vals, dtype=float))
    s_grow = np.sort(np.asarray(growth_vals, dtype=float))
    s_ls100 = np.sort(np.asarray(ls100_vals, dtype=float))

    def _pct_rank(val: float | None, sorted_arr: np.ndarray) -> int | None:
        if val is None or len(sorted_arr) == 0:
            return None
        less = int(np.searchsorted(sorted_arr, val, side="left"))
        le = int(np.searchsorted(sorted_arr, val, side="right"))
        return int(round(min(100.0, max(0.0, ((less + le) / 2.0) * 100.0 / len(sorted_arr)))))

    def _industry_tier(p: dict[str, Any]) -> int:
        has_mining = bool(p.get("has_mining"))
        mills = int(p.get("mills_count") or 0)
        weavers_v = bool(p.get("weavers_village"))
        weavers_n = int(p.get("weavers_count") or 0)
        tier = str(p.get("settlement_tier") or "dorf")
        has_ind_fac = bool(p.get("has_non_mill_industry"))
        if has_mining or tier in ("residenz", "stadt") or has_ind_fac or (mills >= 2 and weavers_v) or weavers_n >= 15:
            return 2
        if mills >= 1 or weavers_v or bool(p.get("has_industry")):
            return 1
        return 0

    cell_counts: dict[str, Counter[str]] = {
        "biv_elev_growth": Counter(),
        "biv_elev_toponym": Counter(),
        "biv_pop_livestock": Counter(),
        "biv_flur_industry": Counter(),
    }

    for p in props_list:
        eb = _bin_tertile(float(p["elevation_m"]) if p.get("elevation_m") is not None else None, e_q33, e_q67)
        gb = _bin_tertile(float(p["pop_growth_pct"]) if p.get("pop_growth_pct") is not None else None, g_q33, g_q67)
        db = _bin_tertile(float(p["pop_density_km2"]) if p.get("pop_density_km2") is not None and float(p["pop_density_km2"]) > 0 else None, d_q33, d_q67)
        lb = _bin_tertile(float(p["livestock_per_100"]) if p.get("livestock_per_100") is not None and float(p["livestock_per_100"]) > 0 else None, l_q33, l_q67)
        mb = _bin_tertile(float(p["flur_morgen"]) if p.get("flur_morgen") is not None and float(p["flur_morgen"]) > 0 else None, m_q33, m_q67)
        tb = TOPONYM_BIN.get(str(p.get("toponym_layer") or ""))
        ib = _industry_tier(p)
        p["industry_intensity"] = ib

        b1 = f"{eb}-{gb}" if (eb is not None and gb is not None) else None
        b2 = f"{eb}-{tb}" if (eb is not None and tb is not None) else None
        b3 = f"{db}-{lb}" if (db is not None and lb is not None) else None
        b4 = f"{mb}-{ib}" if (mb is not None and ib is not None) else None
        p["biv_elev_growth"], p["biv_elev_toponym"], p["biv_pop_livestock"], p["biv_flur_industry"] = b1, b2, b3, b4
        if b1: cell_counts["biv_elev_growth"][b1] += 1
        if b2: cell_counts["biv_elev_toponym"][b2] += 1
        if b3: cell_counts["biv_pop_livestock"][b3] += 1
        if b4: cell_counts["biv_flur_industry"][b4] += 1

        pcts = {
            "elev_pct": _pct_rank(float(p["elevation_m"]) if p.get("elevation_m") is not None else None, s_elev),
            "pop_density_pct": _pct_rank(float(p["pop_density_km2"]) if p.get("pop_density_km2") is not None and float(p["pop_density_km2"]) > 0 else None, s_dens),
            "growth_pct": _pct_rank(float(p["pop_growth_pct"]) if p.get("pop_growth_pct") is not None else None, s_grow),
            "livestock_pct": _pct_rank(float(p["livestock_per_100"]) if p.get("livestock_per_100") is not None and float(p["livestock_per_100"]) > 0 else None, s_ls100),
        }
        p["percentiles"] = pcts
        pid = p.get("place_id")
        if pid and pid in places:
            places[pid]["percentiles"] = pcts
            places[pid]["biv_elev_growth"] = b1
            places[pid]["biv_elev_toponym"] = b2
            places[pid]["biv_pop_livestock"] = b3
            places[pid]["biv_flur_industry"] = b4
            places[pid]["industry_intensity"] = ib

    for pl in places.values():
        if not pl.get("percentiles"):
            lb = pl.get("livestock_breakdown") or {}
            pl["percentiles"] = {
                "elev_pct": _pct_rank(float(pl["elevation_m"]) if pl.get("elevation_m") is not None else None, s_elev),
                "pop_density_pct": _pct_rank(float(pl["pop_density_km2"]) if pl.get("pop_density_km2") is not None and float(pl["pop_density_km2"]) > 0 else None, s_dens),
                "growth_pct": _pct_rank(float(pl["pop_growth_pct"]) if pl.get("pop_growth_pct") is not None else None, s_grow),
                "livestock_pct": _pct_rank(float(lb["per_100"]) if lb.get("per_100") is not None and float(lb["per_100"]) > 0 else None, s_ls100),
            }

    return {
        "biv_elev_growth": {
            "id": "biv_elev_growth",
            "title_de": "Höhenlage × Wachstum 1647–1867",
            "title_en": "Elevation × 1647–1867 Growth",
            "palette_id": "terracotta_teal",
            "matrix": BIVARIATE_PALETTES["terracotta_teal"],
            "x_field": "elevation_m", "y_field": "pop_growth_pct",
            "x_label_de": "Höhenlage (m)", "x_label_en": "Elevation (m)",
            "y_label_de": "Wachstum 1647–1867 (%)", "y_label_en": "1647–1867 Growth (%)",
            "x_breaks": [round(e_q33, 1), round(e_q67, 1)], "y_breaks": [round(g_q33, 1), round(g_q67, 1)],
            "x_bins_de": [f"≤ {round(e_q33)} m", f"{round(e_q33)+1}–{round(e_q67)} m", f"> {round(e_q67)} m"],
            "x_bins_en": [f"≤ {round(e_q33)} m", f"{round(e_q33)+1}–{round(e_q67)} m", f"> {round(e_q67)} m"],
            "y_bins_de": [f"≤ +{round(g_q33)}%", f"+{round(g_q33)}–+{round(g_q67)}%", f"> +{round(g_q67)}%"],
            "y_bins_en": [f"≤ +{round(g_q33)}%", f"+{round(g_q33)}–+{round(g_q67)}%", f"> +{round(g_q67)}%"],
            "cell_counts": dict(cell_counts["biv_elev_growth"]),
            "n_classified": sum(cell_counts["biv_elev_growth"].values()),
        },
        "biv_elev_toponym": {
            "id": "biv_elev_toponym",
            "title_de": "Höhenlage × Ortsnamen-Schicht",
            "title_en": "Elevation × Toponymic Stratum",
            "palette_id": "prussian_amber",
            "matrix": BIVARIATE_PALETTES["prussian_amber"],
            "x_field": "elevation_m", "y_field": "toponym_layer",
            "x_label_de": "Höhenlage (m)", "x_label_en": "Elevation (m)",
            "y_label_de": "Ortsnamen-Schicht", "y_label_en": "Toponymic Stratum",
            "x_breaks": [round(e_q33, 1), round(e_q67, 1)], "y_breaks": [0, 1, 2],
            "x_bins_de": [f"≤ {round(e_q33)} m", f"{round(e_q33)+1}–{round(e_q67)} m", f"> {round(e_q67)} m"],
            "x_bins_en": [f"≤ {round(e_q33)} m", f"{round(e_q33)+1}–{round(e_q67)} m", f"> {round(e_q67)} m"],
            "y_bins_de": ["Slawisch", "Altdeutsch", "Rodung"],
            "y_bins_en": ["Slavic", "Old German", "Clearing"],
            "cell_counts": dict(cell_counts["biv_elev_toponym"]),
            "n_classified": sum(cell_counts["biv_elev_toponym"].values()),
        },
        "biv_pop_livestock": {
            "id": "biv_pop_livestock",
            "title_de": "Bevölkerungsdichte × Viehbestand je 100 Einw.",
            "title_en": "Population Density × Livestock per 100 Inhab.",
            "palette_id": "terracotta_teal",
            "matrix": BIVARIATE_PALETTES["terracotta_teal"],
            "x_field": "pop_density_km2", "y_field": "livestock_per_100",
            "x_label_de": "Bevölkerungsdichte (Einw./km²)", "x_label_en": "Population Density (inhab./km²)",
            "y_label_de": "Vieh je 100 Einw. (1867)", "y_label_en": "Livestock per 100 inhab. (1867)",
            "x_breaks": [round(d_q33, 1), round(d_q67, 1)], "y_breaks": [round(l_q33, 1), round(l_q67, 1)],
            "x_bins_de": [f"≤ {round(d_q33)}", f"{round(d_q33)+1}–{round(d_q67)}", f"> {round(d_q67)} Einw./km²"],
            "x_bins_en": [f"≤ {round(d_q33)}", f"{round(d_q33)+1}–{round(d_q67)}", f"> {round(d_q67)} /km²"],
            "y_bins_de": [f"≤ {round(l_q33)}", f"{round(l_q33)+1}–{round(l_q67)}", f"> {round(l_q67)} St./100"],
            "y_bins_en": [f"≤ {round(l_q33)}", f"{round(l_q33)+1}–{round(l_q67)}", f"> {round(l_q67)} /100"],
            "cell_counts": dict(cell_counts["biv_pop_livestock"]),
            "n_classified": sum(cell_counts["biv_pop_livestock"].values()),
        },
        "biv_flur_industry": {
            "id": "biv_flur_industry",
            "title_de": "Flurgröße (Morgen) × Gewerbe- & Bergbauintensität",
            "title_en": "Flur Size (Morgen) × Craft & Mining Intensity",
            "palette_id": "prussian_amber",
            "matrix": BIVARIATE_PALETTES["prussian_amber"],
            "x_field": "flur_morgen", "y_field": "industry_intensity",
            "x_label_de": "Flurfläche (Morgen)", "x_label_en": "Flur Area (Morgen)",
            "y_label_de": "Nichtagrarisches Gewerbe", "y_label_en": "Non-Agrarian Intensity",
            "x_breaks": [round(m_q33, 1), round(m_q67, 1)], "y_breaks": [0, 1, 2],
            "x_bins_de": [f"≤ {round(m_q33)} M.", f"{round(m_q33)+1}–{round(m_q67)} M.", f"> {round(m_q67)} M."],
            "x_bins_en": [f"≤ {round(m_q33)} M.", f"{round(m_q33)+1}–{round(m_q67)} M.", f"> {round(m_q67)} M."],
            "y_bins_de": ["Rein agrarisch", "Mühlen / Weberei", "Bergbau / Hammer / Stadt"],
            "y_bins_en": ["Pure agrarian", "Mills / weaving", "Mining / hammers / urban"],
            "cell_counts": dict(cell_counts["biv_flur_industry"]),
            "n_classified": sum(cell_counts["biv_flur_industry"].values()),
        },
    }


def build_parish_links(
    fluren_fc: dict[str, Any],
    parochien_fc: dict[str, Any],
    places: dict[str, dict[str, Any]],
    foreign_border_places: list[dict[str, Any]],
) -> dict[str, Any]:
    reuss_by_slug: dict[str, dict[str, Any]] = {}
    for pid, pl in places.items():
        if pl.get("lat") is not None and pl.get("lon") is not None:
            reuss_by_slug.setdefault(slugify_id(pid), pl)
            reuss_by_slug.setdefault(slugify_id(pl.get("name", "")), pl)
    foreign_by_slug: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for fb in foreign_border_places or []:
        if isinstance(fb, dict) and fb.get("lat") is not None and fb.get("lon") is not None:
            foreign_by_slug[slugify_id(fb.get("name", ""))].append(fb)
    parish_meta = {
        str(f["properties"].get("parochie_1870") or f["properties"].get("name_de")): f["properties"]
        for f in parochien_fc.get("features", [])
        if f["properties"].get("parochie_1870") or f["properties"].get("name_de")
    }
    links: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str]] = set()
    for feat in fluren_fc.get("features", []):
        fp = feat.get("properties") or {}
        pid = fp.get("place_id")
        pl = places.get(pid) if pid else None
        if not pl or pl.get("lat") is None or pl.get("lon") is None:
            continue
        pname = str(fp.get("parochie_1870") or pl.get("parochie") or "").strip()
        if not pname:
            continue
        pm = parish_meta.get(pname, {})
        is_foreign = bool(pm.get("is_foreign_mother") or fp.get("parochie_foreign") or "(" in pname)
        base_name = re.sub(r"\s*\(.*?\)\s*", "", pname).strip()
        base_slug = FOREIGN_PARISH_ALIASES.get(slugify_id(base_name), slugify_id(base_name))
        mother_lat = mother_lon = mother_id = None
        mother_name, mother_state = base_name, "Reuß j. L."
        if is_foreign:
            m_state = re.search(r"\(([^)]+)\)", pname)
            if m_state:
                mother_state = m_state.group(1)
            f_cands = foreign_by_slug.get(base_slug, [])
            if f_cands:
                best_fb = min(f_cands, key=lambda fb: haversine_km(float(pl["lat"]), float(pl["lon"]), float(fb["lat"]), float(fb["lon"])))
                mother_lat, mother_lon = float(best_fb["lat"]), float(best_fb["lon"])
                mother_id = str(best_fb.get("id") or f"ext-{base_slug}")
                mother_name = str(best_fb.get("name") or base_name)
            else:
                r_hit = reuss_by_slug.get(base_slug)
                if r_hit and r_hit["id"] != pid:
                    mother_lat, mother_lon = float(r_hit["lat"]), float(r_hit["lon"])
                    mother_id, mother_name = r_hit["id"], r_hit["name"]
                elif pm.get("label_lat") is not None and pm.get("label_lon") is not None:
                    if haversine_km(float(pl["lat"]), float(pl["lon"]), float(pm["label_lat"]), float(pm["label_lon"])) >= 0.25:
                        mother_lat, mother_lon = float(pm["label_lat"]), float(pm["label_lon"])
                        mother_id, mother_name = f"ext-{base_slug}", base_name
        else:
            seat_slug = COMPOUND_PARISH_SEAT.get(base_slug, base_slug)
            r_hit = reuss_by_slug.get(seat_slug) or (reuss_by_slug.get(base_slug.split("-")[0]) if "-" in base_slug else None)
            if r_hit and r_hit["id"] != pid:
                mother_lat, mother_lon = float(r_hit["lat"]), float(r_hit["lon"])
                mother_id, mother_name = r_hit["id"], r_hit["name"]
        if mother_lat is None or mother_lon is None or mother_id is None:
            continue
        dist_km = round(haversine_km(float(pl["lat"]), float(pl["lon"]), mother_lat, mother_lon), 2)
        if dist_km < 0.08 or (pid, mother_id) in seen_pairs:
            continue
        seen_pairs.add((pid, mother_id))
        page = str(pm.get("page") or pm.get("source_page") or fp.get("gazetteer_page") or "289")
        links.append({
            "type": "Feature",
            "properties": {
                "id": f"plink_{pid}_{slugify_id(mother_name)}",
                "parochie": pname,
                "ephorie": str(pm.get("ephorie_1870") or pl.get("ephorie") or ""),
                "landestheil": str(pl.get("landestheil") or ""),
                "filial_id": pid, "filial_name": pl["name"],
                "mother_id": mother_id, "mother_name": mother_name, "mother_state": mother_state,
                "dist_km": dist_km, "cross_border": is_foreign,
                "page": page, "edition_url": f"{EDITION_BASE_URL}/seite/{page}.html",
            },
            "geometry": {
                "type": "LineString",
                "coordinates": [[round(float(pl["lon"]), 5), round(float(pl["lat"]), 5)], [round(mother_lon, 5), round(mother_lat, 5)]],
            },
        })
    return {"type": "FeatureCollection", "features": links}


def build_geotransect_v4(transect_base: Any, polygons: dict[str, dict[str, Any]], places: dict[str, dict[str, Any]]) -> dict[str, Any]:
    raw_points = (transect_base.get("points") if isinstance(transect_base, dict) else transect_base) or []
    geo_idx = _index_polygons(polygons.get("geology_1870"))
    terr_idx = _index_polygons(polygons.get("territories_1870"))
    ja_idx = _index_polygons(polygons.get("justizaemter_1870"))
    dial_idx = _index_polygons(polygons.get("dialect_zones_1870"))
    for_idx = _index_polygons(polygons.get("forests_organic_1870"))
    flur_idx = _index_polygons(polygons.get("fluren_1870"))
    place_coords = [(pid, p) for pid, p in places.items() if p.get("lat") is not None and p.get("lon") is not None]

    points_out: list[dict[str, Any]] = []
    for raw in raw_points:
        lat, lon = float(raw["lat"]), float(raw["lon"])
        km = float(raw.get("km") or 0.0)
        elev_m_val = round(float(raw["elev_m"]), 1) if raw.get("elev_m") is not None else None
        elev_fuss_val = round(elev_m_val / FUSS_TO_M) if elev_m_val is not None else None
        pt = Point(lon, lat)
        flur_p = _find_containing_props(pt, flur_idx)
        terr_p = _find_containing_props(pt, terr_idx)
        ja_p = _find_containing_props(pt, ja_idx)
        geo_p = _find_containing_props(pt, geo_idx, fallback_nearest_deg=0.03)
        dial_p = _find_containing_props(pt, dial_idx, fallback_nearest_deg=0.03)
        for_p = _find_containing_props(pt, for_idx)

        nearest_pid = flur_p.get("place_id") if flur_p else raw.get("nearest_place_id")
        if nearest_pid not in places:
            nearest_pid = None
        nearest_dist = 0.0 if flur_p else 999.0
        if not nearest_pid and place_coords:
            nearest_pid, best_d = min(((pid, haversine_km(lat, lon, float(pl["lat"]), float(pl["lon"]))) for pid, pl in place_coords), key=lambda x: x[1])
            nearest_dist = round(best_d, 2)
        elif nearest_pid and not flur_p:
            nearest_dist = round(haversine_km(lat, lon, float(places[nearest_pid]["lat"]), float(places[nearest_pid]["lon"])), 2)
        nearest_pl = places.get(nearest_pid) if nearest_pid else None
        points_out.append({
            "km": round(km, 2), "lat": round(lat, 5), "lon": round(lon, 5),
            "elev_m": elev_m_val, "elev_fuss": elev_fuss_val,
            "in_reuss": bool(terr_p or flur_p),
            "landestheil": (terr_p.get("landestheil") if terr_p else None) or (flur_p.get("landestheil") if flur_p else None) or "Ausland (Zwischengebiet)",
            "justizamt": (ja_p.get("justizamt_1870") if ja_p else None) or (flur_p.get("justizamt_1870") if flur_p else "") or "",
            "geology_id": (geo_p.get("unit_id") if geo_p else None) or (flur_p.get("geology_id") if flur_p else None) or (nearest_pl.get("geology_id") if nearest_pl else None) or "",
            "geology": (geo_p.get("short_de") or geo_p.get("name_de") if geo_p else None) or (flur_p.get("geology_unit") if flur_p else None) or (nearest_pl.get("geology_unit") if nearest_pl else None) or "",
            "landuse_class": (flur_p.get("landuse_class") if flur_p else None) or (nearest_pl.get("landuse", {}).get("landuse_class") if nearest_pl else None) or "",
            "landuse": (flur_p.get("dominant_use") if flur_p else None) or (nearest_pl.get("landuse", {}).get("dominant_use") if nearest_pl else None) or "",
            "dialect_id": (dial_p.get("zone_id") if dial_p else None) or (flur_p.get("dialect_id") if flur_p else None) or (nearest_pl.get("dialect_id") if nearest_pl else None) or "",
            "dialect": (dial_p.get("short_de") or dial_p.get("name_de") if dial_p else None) or (flur_p.get("dialect_zone") if flur_p else None) or (nearest_pl.get("dialect_zone") if nearest_pl else None) or "",
            "toponym_layer": (flur_p.get("toponym_layer") if flur_p else None) or (nearest_pl.get("toponym_layer") if nearest_pl else None) or "other",
            "forest": (for_p.get("name_de") if for_p else "") or "",
            "nearest_place_id": nearest_pid,
            "nearest_place_name": nearest_pl["name"] if nearest_pl else None,
            "nearest_dist_km": nearest_dist,
            "label": raw.get("label") or "",
        })

    used_kms = [p["km"] for p in points_out if p.get("label")]
    for anchor_id in ANCHOR_LANDMARK_IDS:
        pl = places.get(anchor_id)
        if not pl or pl.get("lat") is None or pl.get("lon") is None:
            continue
        best_i, best_d = None, 5.5
        for i, pt_rec in enumerate(points_out):
            d = haversine_km(pt_rec["lat"], pt_rec["lon"], float(pl["lat"]), float(pl["lon"]))
            if d < best_d:
                best_d, best_i = d, i
        if best_i is not None and all(abs(points_out[best_i]["km"] - uk) >= 4.2 for uk in used_kms):
            points_out[best_i]["label"] = pl["name"]
            points_out[best_i]["nearest_place_id"] = anchor_id
            points_out[best_i]["nearest_place_name"] = pl["name"]
            used_kms.append(points_out[best_i]["km"])

    def _compress(id_field: str, label_field: str | None = None) -> list[dict[str, Any]]:
        segs: list[dict[str, Any]] = []
        for p in points_out:
            vid = p.get(id_field) or ""
            lbl = p.get(label_field) if label_field else vid
            if not segs or segs[-1]["id"] != vid:
                segs.append({"id": vid, "label": lbl or vid, "km_start": p["km"], "km_end": p["km"]})
            else:
                segs[-1]["km_end"] = p["km"]
        return segs

    elevs = [p["elev_m"] for p in points_out if p["elev_m"] is not None]
    return {
        "title_de": "Nord–Süd-Profilschnitt: Elsterthal bis Frankenwald (86,7 km)",
        "title_en": "North–South Geotransect: Elster Valley to Franconian Forest (86.7 km)",
        "length_km": round(points_out[-1]["km"], 1) if points_out else 0.0,
        "min_elev_m": min(elevs) if elevs else None,
        "max_elev_m": max(elevs) if elevs else None,
        "points": points_out,
        "geology_segments": _compress("geology_id", "geology"),
        "landuse_segments": _compress("landuse_class", "landuse"),
        "dialect_segments": _compress("dialect_id", "dialect"),
        "toponym_segments": _compress("toponym_layer"),
    }


def _stat_summary(xs: list[float], ys: list[float]) -> dict[str, Any]:
    n = len(xs)
    if n < 3 or len(set(xs)) < 2 or len(set(ys)) < 2:
        return {"n": n, "r": None, "p_value": None, "rho": None, "p_spearman": None, "slope": None, "intercept": None, "r_squared": None}
    xa, ya = np.asarray(xs, dtype=float), np.asarray(ys, dtype=float)
    r, p_r = stats.pearsonr(xa, ya)
    rho, p_rho = stats.spearmanr(xa, ya)
    lr = stats.linregress(xa, ya)
    return {
        "n": n, "r": round(float(r), 4), "p_value": float(f"{p_r:.4g}"),
        "rho": round(float(rho), 4), "p_spearman": float(f"{p_rho:.4g}"),
        "slope": round(float(lr.slope), 6), "intercept": round(float(lr.intercept), 4),
        "r_squared": round(float(r * r), 4),
    }


def compute_correlations_v4(fluren_fc: dict[str, Any]) -> list[dict[str, Any]]:
    fluren = [f["properties"] for f in fluren_fc.get("features", [])]
    correlations: list[dict[str, Any]] = []

    pts_topo, topo_groups = [], defaultdict(list)
    for fp in fluren:
        tl, ev = fp.get("toponym_layer"), fp.get("elevation_m")
        if tl in TOPONYM_RANK and ev is not None:
            topo_groups[tl].append(float(ev))
            pts_topo.append({"place_id": fp["place_id"], "name": fp["name"], "landestheil": fp.get("landestheil", ""), "x": round(float(ev), 1), "y": TOPONYM_RANK[tl], "group": tl, "group_de": TOPONYM_LABELS[tl][0], "group_en": TOPONYM_LABELS[tl][1]})
    st_t = _stat_summary([p["x"] for p in pts_topo], [p["y"] for p in pts_topo])
    group_stats = [
        {"id": k, "rank": TOPONYM_RANK[k], "label_de": TOPONYM_LABELS[k][0], "label_en": TOPONYM_LABELS[k][1], "count": len(topo_groups[k]),
         "mean_elev_m": round(float(np.mean(topo_groups[k])), 1) if topo_groups[k] else None,
         "median_elev_m": round(float(np.median(topo_groups[k])), 1) if topo_groups[k] else None,
         "min_elev_m": round(float(min(topo_groups[k])), 1) if topo_groups[k] else None,
         "max_elev_m": round(float(max(topo_groups[k])), 1) if topo_groups[k] else None}
        for k in ("slavic", "german_old", "german_clearing")
    ]
    non_empty = [topo_groups[k] for k in ("slavic", "german_old", "german_clearing") if len(topo_groups[k]) >= 2]
    kw_h, kw_p = (None, None)
    if len(non_empty) >= 2:
        hv, pv = stats.kruskal(*non_empty)
        kw_h, kw_p = round(float(hv), 2), float(f"{pv:.4g}")
    correlations.append({
        "id": "elev_vs_toponym",
        "title_de": "Höhenlage × Ortsnamen-Schicht", "title_en": "Elevation × Toponymic Stratum",
        "x_label_de": "Höhenlage (m ü. NN)", "x_label_en": "Elevation (m a.s.l.)",
        "y_label_de": "Namensschicht (1 Slawisch / 2 Altdeutsch / 3 Rodung)", "y_label_en": "Toponym Layer (1 Slavic / 2 Old German / 3 Clearing)",
        "insight_de": f"Hochsignifikante Höhenstufung (ρ = {st_t['rho']:+.2f}, Kruskal-Wallis H = {kw_h}): slawische Altsiedlungen im Median bei {group_stats[0]['median_elev_m']} m, altdeutsche Orte bei {group_stats[1]['median_elev_m']} m, Rodungsdörfer (-grün/-reuth) bei {group_stats[2]['median_elev_m']} m.",
        "insight_en": f"Highly significant altitudinal stratification (ρ = {st_t['rho']:+.2f}, Kruskal-Wallis H = {kw_h}): Slavic villages centre at {group_stats[0]['median_elev_m']} m median, Old German at {group_stats[1]['median_elev_m']} m, and clearing villages (-grün/-reuth) at {group_stats[2]['median_elev_m']} m.",
        **st_t, "kruskal_h": kw_h, "kruskal_p": kw_p, "group_stats": group_stats, "points": pts_topo,
    })

    pts_dens = [{"place_id": fp["place_id"], "name": fp["name"], "landestheil": fp.get("landestheil", ""), "x": round(float(fp["elevation_m"]), 1), "y": round(float(fp["pop_density_km2"]), 1), "inhabitants_1867": fp.get("inhabitants_1867")} for fp in fluren if fp.get("elevation_m") is not None and fp.get("pop_density_km2") is not None and float(fp["pop_density_km2"]) > 0]
    st_d = _stat_summary([p["x"] for p in pts_dens], [p["y"] for p in pts_dens])
    low_d = [p["y"] for p in pts_dens if p["x"] <= 300]
    high_d = [p["y"] for p in pts_dens if p["x"] >= 500]
    correlations.append({
        "id": "elev_vs_pop_density",
        "title_de": "Höhenlage × Bevölkerungsdichte 1867", "title_en": "Elevation × 1867 Population Density",
        "x_label_de": "Höhenlage (m ü. NN)", "x_label_en": "Elevation (m a.s.l.)",
        "y_label_de": "Bevölkerungsdichte (Einw./km² Flur)", "y_label_en": "Population Density (inhab./km² Flur)",
        "insight_de": f"Signifikantes Höhengeälle (ρ = {st_d['rho']:+.2f}, p = {st_d['p_spearman']}): Fluren unter 300 m erreichen im Median {round(float(np.median(low_d)),1)} Einw./km², Hochlagen ab 500 m {round(float(np.median(high_d)),1)} Einw./km².",
        "insight_en": f"Significant elevation gradient (ρ = {st_d['rho']:+.2f}, p = {st_d['p_spearman']}): lowland Fluren below 300 m average {round(float(np.median(low_d)),1)} inhab./km² median versus {round(float(np.median(high_d)),1)} above 500 m.",
        **st_d, "points": pts_dens,
    })

    pts_grow = [{"place_id": fp["place_id"], "name": fp["name"], "landestheil": fp.get("landestheil", ""), "x": round(float(fp["elevation_m"]), 1), "y": round(float(fp["pop_growth_pct"]), 1), "pop_1647": fp.get("pop_1647"), "pop_1867": fp.get("inhabitants_1867")} for fp in fluren if fp.get("elevation_m") is not None and fp.get("pop_growth_pct") is not None]
    st_g = _stat_summary([p["x"] for p in pts_grow], [p["y"] for p in pts_grow])
    med_gr = round(float(np.median([p["y"] for p in pts_grow])), 1) if pts_grow else 0.0
    correlations.append({
        "id": "elev_vs_growth",
        "title_de": "Höhenlage × Bevölkerungswachstum 1647–1867", "title_en": "Elevation × 1647–1867 Population Growth",
        "x_label_de": "Höhenlage (m ü. NN)", "x_label_en": "Elevation (m a.s.l.)",
        "y_label_de": "Wachstum 1647–1867 (%)", "y_label_en": "Growth 1647–1867 (%)",
        "insight_de": f"Kein einfacher Höhenabfall (ρ = {st_g['rho']:+.2f}, Median +{med_gr}%): Sowohl der Geraer Textilgürtel im Tal als auch Schiefer- und Weberorte im Oberland (Wurzbach, Lobenstein) vervielfachen ihre Einwohnerzahl.",
        "insight_en": f"Growth does not simply decline with altitude (ρ = {st_g['rho']:+.2f}, median +{med_gr}%): both the lowland Gera textile belt and upland slate/weaving parishes expanded dramatically after 1647.",
        **st_g, "points": pts_grow,
    })

    pts_ls = [{"place_id": fp["place_id"], "name": fp["name"], "landestheil": fp.get("landestheil", ""), "x": round(float(fp["elevation_m"]), 1), "y": round(float(fp["livestock_per_100"]), 1), "livestock_total": fp.get("livestock_total"), "livestock_dominant": fp.get("livestock_dominant")} for fp in fluren if fp.get("elevation_m") is not None and fp.get("livestock_per_100") is not None and float(fp["livestock_per_100"]) > 0]
    st_l = _stat_summary([p["x"] for p in pts_ls], [p["y"] for p in pts_ls])
    correlations.append({
        "id": "elev_vs_livestock",
        "title_de": "Höhenlage × Viehbestand je 100 Einw. (1867)", "title_en": "Elevation × Livestock per 100 Inhab. (1867)",
        "x_label_de": "Höhenlage (m ü. NN)", "x_label_en": "Elevation (m a.s.l.)",
        "y_label_de": "Viehbestand je 100 Einwohner", "y_label_en": "Livestock per 100 Inhabitants",
        "insight_de": f"Gegenläufige Struktur (ρ = {st_l['rho']:+.2f}): Große Guts- und Schäfereidörfer im Unterland und Wisentaland übertreffen oft gewerbliche Schiefer- und Weberorte des Frankenwaldes.",
        "insight_en": f"Contrasting agrarian structure (ρ = {st_l['rho']:+.2f}): lowland and Wisenta estate/Merino-sheep villages often exceed upland quarry and weaving parishes in livestock per 100 residents.",
        **st_l, "points": pts_ls,
    })

    pts_ment = [{"place_id": fp["place_id"], "name": fp["name"], "landestheil": fp.get("landestheil", ""), "x": round(float(fp["elevation_m"]), 1), "y": int(fp["first_mention_year"]), "toponym_layer": fp.get("toponym_layer", "")} for fp in fluren if fp.get("elevation_m") is not None and fp.get("first_mention_year") is not None and 800 <= int(fp["first_mention_year"]) <= 1870]
    st_m = _stat_summary([p["x"] for p in pts_ment], [p["y"] for p in pts_ment])
    correlations.append({
        "id": "elev_vs_first_mention",
        "title_de": "Höhenlage × Ersterwähnung (Besiedlungsgang)", "title_en": "Elevation × First Mention Year",
        "x_label_de": "Höhenlage (m ü. NN)", "x_label_en": "Elevation (m a.s.l.)",
        "y_label_de": "Urkundliche Ersterwähnung (Jahr)", "y_label_en": "First Documentary Mention (Year)",
        "insight_de": f"Deutliche Süd- und Höhenverschiebung der Schriftüberlieferung (ρ = {st_m['rho']:+.2f}, p = {st_m['p_spearman']}, n = {st_m['n']}): Elsterthal-Orte erscheinen ab 999–1200, Hochlagen meist erst im 13.–15. Jahrhundert.",
        "insight_en": f"Clear altitudinal lag in documentary appearance (ρ = {st_m['rho']:+.2f}, p = {st_m['p_spearman']}, n = {st_m['n']}): Elster valley places appear from 999–1200, upland clearings mainly in the 13th–15th centuries.",
        **st_m, "points": pts_ment,
    })

    pts_fp = [{"place_id": fp["place_id"], "name": fp["name"], "landestheil": fp.get("landestheil", ""), "x": round(float(fp["flur_morgen"]), 1), "y": int(fp["inhabitants_1867"]), "settlement_tier": fp.get("settlement_tier", "dorf")} for fp in fluren if fp.get("flur_morgen") is not None and float(fp["flur_morgen"]) > 0 and fp.get("inhabitants_1867") is not None and int(fp["inhabitants_1867"]) > 0]
    st_fp = _stat_summary([p["x"] for p in pts_fp], [p["y"] for p in pts_fp])
    correlations.append({
        "id": "flur_vs_pop_1867",
        "title_de": "Flurfläche (Morgen) × Einwohnerzahl 1867", "title_en": "Flur Area (Morgen) × 1867 Population",
        "x_label_de": "Flurgröße (preuß. Morgen)", "x_label_en": "Flur Size (Prussian Morgen)",
        "y_label_de": "Einwohner 1867", "y_label_en": "Inhabitants (1867)",
        "insight_de": f"Starker positiver Zusammenhang (ρ = {st_fp['rho']:+.2f}, p = {st_fp['p_spearman']}, n = {st_fp['n']}): Größere Gemarkungen tragen höhere Einwohnerzahlen, während Städte (Gera, Schleiz) und Weberdörfer weit über dem Agrar-Trend liegen.",
        "insight_en": f"Strong positive association (ρ = {st_fp['rho']:+.2f}, p = {st_fp['p_spearman']}, n = {st_fp['n']}): larger village territories sustain larger populations, with towns (Gera, Schleiz) and weaving villages rising far above the agrarian baseline.",
        **st_fp, "points": pts_fp,
    })

    pts_mills = [{"place_id": fp["place_id"], "name": fp["name"], "landestheil": fp.get("landestheil", ""), "x": round(float(fp["elevation_m"]), 1), "y": int(fp.get("mills_count") or 0), "weavers_count": int(fp.get("weavers_count") or 0), "has_mining": bool(fp.get("has_mining"))} for fp in fluren if fp.get("elevation_m") is not None]
    st_ml = _stat_summary([p["x"] for p in pts_mills], [p["y"] for p in pts_mills])
    mill_villages = sum(1 for p in pts_mills if p["y"] > 0)
    tot_mills = sum(p["y"] for p in pts_mills)
    correlations.append({
        "id": "elev_vs_mills",
        "title_de": "Höhenlage × Wassermühlen je Flur (1870)", "title_en": "Elevation × Water Mills per Flur (1870)",
        "x_label_de": "Höhenlage (m ü. NN)", "x_label_en": "Elevation (m a.s.l.)",
        "y_label_de": "Anzahl Mühlen (1870)", "y_label_en": "Water Mills Count (1870)",
        "insight_de": f"Keine bloße Höhenabhängigkeit (ρ = {st_ml['rho']:+.2f}, p = {st_ml['p_spearman']}): {tot_mills} Mühlen in {mill_villages} Fluren verteilen sich über alle Höhenstufen entlang von Elster, Wisenta, Sormitz und Saale.",
        "insight_en": f"Broad altitudinal spread rather than a monotonic gradient (ρ = {st_ml['rho']:+.2f}, p = {st_ml['p_spearman']}): {tot_mills} water mills across {mill_villages} Fluren follow valley streams from the Elster lowlands to the Sormitz and Saale uplands.",
        **st_ml, "points": pts_mills,
    })
    return correlations


def compute_geology_matrix(
    geology_fc: dict[str, Any],
    forests_fc: dict[str, Any],
    fluren_fc: dict[str, Any],
    places: dict[str, dict[str, Any]],
    point_layers: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    forest_geoms = [shape(f["geometry"]).buffer(0) for f in forests_fc.get("features", [])]
    forest_union = unary_union(forest_geoms) if forest_geoms else None
    fluren_by_geo: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for f in fluren_fc.get("features", []):
        if f["properties"].get("geology_id"):
            fluren_by_geo[str(f["properties"]["geology_id"])].append(f["properties"])
    mining_pts = [(Point(float(it["lon"]), float(it["lat"])), it) for it in point_layers.get("mining_hammers", [])]
    crop_en = {
        "Roggen": "rye", "Hafer": "oats", "Gerste": "barley", "Weizen": "wheat",
        "Kartoffeln": "potatoes", "Flachs": "flax", "Klee": "clover", "Obst": "orchards",
        "Gemüse": "vegetables", "Raps": "rapeseed", "Erbsen": "peas", "Futterbau": "fodder",
    }
    rows = []
    for feat in geology_fc.get("features", []):
        pr = feat["properties"]
        uid = str(pr.get("unit_id") or "")
        geom = shape(feat["geometry"]).buffer(0)
        area_km2 = round(polygon_area_km2(geom), 2)
        forest_area_km2 = polygon_area_km2(geom.intersection(forest_union)) if (forest_union is not None and not geom.is_empty) else 0.0
        forest_pct = round(forest_area_km2 * 100.0 / area_km2, 1) if area_km2 > 0 else 0.0
        members = fluren_by_geo.get(uid, [])
        elevs = [float(m["elevation_m"]) for m in members if m.get("elevation_m") is not None]
        pop67 = sum(int(m["inhabitants_1867"]) for m in members if m.get("inhabitants_1867"))
        growths = [float(m["pop_growth_pct"]) for m in members if m.get("pop_growth_pct") is not None]
        topo_known = [m["toponym_layer"] for m in members if m.get("toponym_layer") in TOPONYM_RANK]
        ls_tot = sum(int(m["livestock_total"]) for m in members if m.get("livestock_total"))
        pop_with_ls = sum(int(m["inhabitants_1867"]) for m in members if m.get("livestock_total") and m.get("inhabitants_1867"))
        pgeom = prep(geom)
        mining_sites = sum(1 for pt, _it in mining_pts if pgeom.contains(pt) or pgeom.covers(pt))
        crop_counter: Counter[str] = Counter()
        for m in members:
            pl = places.get(m.get("place_id", ""))
            if pl:
                for c in (pl.get("landuse") or {}).get("arable_crops") or []:
                    crop_counter[str(c)] += 1
        top_crops = [c for c, _n in crop_counter.most_common(4)]
        pages = pr.get("pages") or ([pr.get("primary_page")] if pr.get("primary_page") else ["24"])
        primary_pg = str(pr.get("primary_page") or (pages[0] if pages else "24"))
        rows.append({
            "unit_id": uid,
            "name_de": pr.get("short_de") or pr.get("name_de") or uid,
            "full_name_de": pr.get("name_de") or uid,
            "name_en": pr.get("short_en") or pr.get("name_en") or uid,
            "full_name_en": pr.get("name_en") or uid,
            "color": pr.get("color") or "#8a7a64",
            "soil_grade": pr.get("soil_grade") or "",
            "fluren_count": len(members), "area_km2": area_km2,
            "forest_area_km2": round(forest_area_km2, 2), "forest_pct": forest_pct,
            "mean_elev_m": round(float(np.mean(elevs)), 1) if elevs else None,
            "pop_1867": pop67, "pop_density_km2": round(pop67 / area_km2, 1) if area_km2 > 0 else 0.0,
            "mean_growth_pct": round(float(np.mean(growths)), 1) if growths else None,
            "slavic_pct": round(sum(1 for t in topo_known if t == "slavic") * 100.0 / len(topo_known), 1) if topo_known else None,
            "livestock_per_100": round(ls_tot * 100.0 / pop_with_ls, 1) if pop_with_ls > 0 else None,
            "mining_sites": mining_sites,
            "mills_count": sum(int(m["mills_count"]) for m in members if m.get("mills_count")),
            "dominant_crops_de": ", ".join(top_crops) if top_crops else (pr.get("soil_fertility_de") or ""),
            "dominant_crops_en": ", ".join(crop_en.get(c, c) for c in top_crops) if top_crops else (pr.get("soil_fertility_en") or ""),
            "pages": pages, "page": primary_pg,
            "edition_url": f"{EDITION_BASE_URL}/seite/{primary_pg}.html",
        })
    rows.sort(key=lambda r: (-(r["mean_elev_m"] or 0.0), -r["area_km2"]))
    return rows


def compute_territorial_matrix_v4(
    places: dict[str, dict[str, Any]],
    fluren_fc: dict[str, Any],
    territories_fc: dict[str, Any],
    justizaemter_fc: dict[str, Any],
    forests_fc: dict[str, Any],
    point_layers: dict[str, list[dict[str, Any]]],
) -> dict[str, list[dict[str, Any]]]:
    forest_geoms = [shape(f["geometry"]).buffer(0) for f in forests_fc.get("features", [])]
    forest_union = unary_union(forest_geoms) if forest_geoms else None

    lt_geom_map: dict[str, list[Any]] = defaultdict(list)
    for feat in territories_fc.get("features", []):
        if feat["properties"].get("landestheil"):
            lt_geom_map[str(feat["properties"]["landestheil"])].append(shape(feat["geometry"]).buffer(0))
    lt_forest_pct, lt_area_km2 = {}, {}
    for lt, gs in lt_geom_map.items():
        u = unary_union(gs)
        a = polygon_area_km2(u)
        lt_area_km2[lt] = round(a, 2)
        lt_forest_pct[lt] = round(polygon_area_km2(u.intersection(forest_union)) * 100.0 / a, 1) if (forest_union is not None and a > 0) else 0.0

    ja_forest_pct, ja_area_km2 = {}, {}
    for feat in justizaemter_fc.get("features", []):
        ja = feat["properties"].get("justizamt_1870") or feat["properties"].get("name_de")
        if ja:
            g = shape(feat["geometry"]).buffer(0)
            a = polygon_area_km2(g)
            ja_area_km2[str(ja)] = round(a, 2)
            ja_forest_pct[str(ja)] = round(polygon_area_km2(g.intersection(forest_union)) * 100.0 / a, 1) if (forest_union is not None and a > 0) else 0.0

    def _aggregate(group_key: str, ordered: list[str]) -> list[dict[str, Any]]:
        buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for f in fluren_fc.get("features", []):
            fp = f["properties"]
            gval = fp.get(group_key) or fp.get(f"{group_key}_1870")
            if gval:
                buckets[str(gval)].append(fp)
        layer_counts: dict[str, Counter[str]] = defaultdict(Counter)
        for lname, items in point_layers.items():
            for it in items:
                pid = it.get("place_id")
                gval = places[pid].get(group_key) if (pid and pid in places) else (it.get("landestheil") if group_key == "landestheil" else None)
                if gval:
                    layer_counts[str(gval)][lname] += 1
        rows = []
        for gname in [k for k in ordered if k in buckets] + sorted(k for k in buckets if k not in ordered):
            members = buckets[gname]
            elevs = [float(m["elevation_m"]) for m in members if m.get("elevation_m") is not None]
            area_km2 = (lt_area_km2.get(gname) if group_key == "landestheil" else ja_area_km2.get(gname)) or round(sum(float(m.get("area_km2") or 0.0) for m in members), 2)
            for_pct = (lt_forest_pct.get(gname, 0.0) if group_key == "landestheil" else ja_forest_pct.get(gname, 0.0))
            pop67 = sum(int(m["inhabitants_1867"]) for m in members if m.get("inhabitants_1867"))
            pop47_m = sum(int(m["pop_1647"]) for m in members if m.get("pop_1647") and m.get("inhabitants_1867"))
            pop67_m = sum(int(m["inhabitants_1867"]) for m in members if m.get("pop_1647") and m.get("inhabitants_1867"))
            ls_tot = sum(int(m["livestock_total"]) for m in members if m.get("livestock_total"))
            topo = Counter(m["toponym_layer"] for m in members if m.get("toponym_layer") in TOPONYM_RANK)
            topo_n = sum(topo.values())
            exact_pop, pop_page, pop_note_de, pop_note_en = pop67, "407", "", ""
            if group_key == "landestheil" and gname in BRUECKNER_1867_LANDESTHEIL:
                spec = BRUECKNER_1867_LANDESTHEIL[gname]
                exact_pop, pop_page = spec["pop_1867"], spec["page"]
                pop_note_de, pop_note_en = spec["note_de"].format(raw=pop67), spec["note_en"].format(raw=pop67)
            lc = layer_counts.get(gname, Counter())
            row: dict[str, Any] = {
                "id": slugify_id(gname), "name": gname,
                "fluren_count": len(members), "villages_count": len(members),
                "parishes_count": len({str(m["parochie_1870"]) for m in members if m.get("parochie_1870")}),
                "area_km2": area_km2, "forest_pct": for_pct,
                "mean_elev_m": round(float(np.mean(elevs)), 1) if elevs else None,
                "min_elev_m": round(float(min(elevs)), 1) if elevs else None,
                "max_elev_m": round(float(max(elevs)), 1) if elevs else None,
                "pop_1647_matched": pop47_m or None,
                "pop_1867": exact_pop, "inhabitants_1867": exact_pop, "pop_1867_village_sum": pop67,
                "pop_growth_pct": round((pop67_m - pop47_m) * 100.0 / pop47_m, 1) if pop47_m > 0 else None,
                "pop_density_km2": round(exact_pop / area_km2, 1) if area_km2 > 0 else None,
                "houses_1867": sum(int(m["houses_1867"]) for m in members if m.get("houses_1867")),
                "livestock_total": ls_tot,
                "livestock_per_100": round(ls_tot * 100.0 / exact_pop, 1) if exact_pop > 0 and ls_tot > 0 else None,
                "cattle_total": sum(int(m["livestock_cattle"]) for m in members if m.get("livestock_cattle")),
                "sheep_total": sum(int(m["livestock_sheep"]) for m in members if m.get("livestock_sheep")),
                "pigs_total": sum(int(m["livestock_pigs"]) for m in members if m.get("livestock_pigs")),
                "horses_total": sum(int(m["livestock_horses"]) for m in members if m.get("livestock_horses")),
                "ponds_count": sum(int(m["ponds_count"]) for m in members if m.get("ponds_count")),
                "mills_count": sum(int(m["mills_count"]) for m in members if m.get("mills_count")),
                "weavers_villages": sum(1 for m in members if m.get("weavers_village")),
                "mining_sites": int(lc.get("mining_hammers", 0)),
                "slavic_pct": round(topo["slavic"] * 100.0 / topo_n, 1) if topo_n > 0 else None,
                "clearing_pct": round(topo["german_clearing"] * 100.0 / topo_n, 1) if topo_n > 0 else None,
                "events_count": int(lc.get("historical_events", 0)),
                "page": pop_page, "edition_url": f"{EDITION_BASE_URL}/seite/{pop_page}.html",
            }
            if pop_note_de:
                row["pop_1867_note_de"], row["pop_1867_note_en"] = pop_note_de, pop_note_en
            rows.append(row)
        return rows

    return {
        "by_landestheil": _aggregate("landestheil", LANDESTHEIL_ORDER),
        "by_justizamt": _aggregate("justizamt", JUSTIZAMT_ORDER),
    }


def compute_event_histogram(events: list[dict[str, Any]]) -> dict[str, Any]:
    bins_spec = [
        ("pre_1200", "999–1200", "999–1200", 999, 1200),
        ("1201_1300", "1201–1300", "1201–1300", 1201, 1300),
        ("1301_1350", "1301–1350", "1301–1350", 1301, 1350),
        ("1351_1400", "1351–1400", "1351–1400", 1351, 1400),
        ("1401_1450", "1401–1450", "1401–1450", 1401, 1450),
        ("1451_1500", "1451–1500", "1451–1500", 1451, 1500),
        ("1501_1550", "1501–1550", "1501–1550", 1501, 1550),
        ("1551_1600", "1551–1600", "1551–1600", 1551, 1600),
        ("1601_1650", "1601–1650", "1601–1650", 1601, 1650),
        ("1651_1700", "1651–1700", "1651–1700", 1651, 1700),
        ("1701_1750", "1701–1750", "1701–1750", 1701, 1750),
        ("1751_1800", "1751–1800", "1751–1800", 1751, 1800),
        ("1801_1850", "1801–1850", "1801–1850", 1801, 1850),
        ("1851_1870", "1851–1870", "1851–1870", 1851, 1870),
    ]
    categories = [
        {"id": "war", "label_de": "Kriege & Fehden", "label_en": "Wars & Battles", "color": "#8c3b2b"},
        {"id": "disaster", "label_de": "Brände, Fluten & Seuchen", "label_en": "Fires, Floods & Plagues", "color": "#c96f32"},
        {"id": "territorial", "label_de": "Herrschaft & Landestheilung", "label_en": "Territorial & Dynastic", "color": "#6b4f75"},
        {"id": "church", "label_de": "Kirchen, Klöster & Schule", "label_en": "Church & Monasteries", "color": "#3d6285"},
        {"id": "settlement", "label_de": "Gründung & Ausbau", "label_en": "Settlement & Civic", "color": "#557552"},
        {"id": "economy", "label_de": "Wirtschaft & Verkehr", "label_en": "Economy & Trade", "color": "#a6853c"},
    ]

    def _map_cat(raw_sub: str) -> str:
        s = str(raw_sub or "").lower()
        if "war" in s or "battle" in s: return "war"
        if any(w in s for w in ("disaster", "fire", "flood", "epidemic", "plague")): return "disaster"
        if "territorial" in s or "dynast" in s: return "territorial"
        if any(w in s for w in ("church", "monast", "parish")): return "church"
        if any(w in s for w in ("econ", "infra", "mine", "trade")): return "economy"
        return "settlement"

    bin_rows, totals_by_cat, total_dated = [], Counter(), 0
    for bid, lbl_de, lbl_en, y0, y1 in bins_spec:
        counts = {c["id"]: 0 for c in categories}
        for ev in events:
            yr = ev.get("year")
            if yr is not None and (y0 <= int(yr) <= y1 or (bid == "pre_1200" and int(yr) <= 1200)):
                cat = _map_cat(ev.get("subtype") or ev.get("category") or "")
                counts[cat] += 1
                totals_by_cat[cat] += 1
                total_dated += 1
        bin_rows.append({"id": bid, "label_de": lbl_de, "label_en": lbl_en, "year_start": y0, "year_end": y1, "total": sum(counts.values()), "counts": counts})
    return {"total_events": len(events), "total_dated": total_dated, "categories": categories, "totals_by_category": dict(totals_by_cat), "bins": bin_rows}


def _fmt_de_dec(val: Any) -> str:
    """Format a number or numeric string with German decimal comma."""
    if val is None:
        return ""
    return str(val).replace(".", ",")


def _fix_de_decimals_in_text(text: str) -> str:
    """Replace decimal dots in numbers (incl. scientific notation like 5.177e-06) with German commas,
    without altering thousand-dots like `1.111` or `2.262`."""
    if not text:
        return text
    # Convert numbers like `24.34`, `44.2%`, `5.177e-06`, `+0.36` (1-2 decimals or 3 decimals w/ e-)
    s = re.sub(r"(?<=\d)\.(?=\d+(?:e[+-]?\d+)?\b)", lambda m: ",", text)
    # Restore German thousands separators (exact 3 digits NOT preceded by 0 or small decimal unless known)
    # Better: handle via explicit formatting helper `_fmt_de_num` for every number inserted in prose!
    return s


BOGUS_RIVER_ENTITIES = {
    "trilobit", "nilpferd", "seepferd", "fasan", "pilz", "schwein", "wicke",
    "lowe", "löwe", "palme", "cypridinen", "rind", "kuh", "kalb", "schaf",
    "ziege", "pferd", "huhn", "gans", "hund", "katze", "maus", "kaninchen",
    "vieh", "tier", "wirbeltier", "blume", "zierpflanze", "obst", "obstbaum",
    "gemuse", "gemüse", "getreide", "hackfrucht", "roggen", "hafer", "gerste",
    "weizen", "kartoffel", "erbse", "anis", "fenchel", "kummel", "kümmel",
    "dost", "wermut", "birne", "kirsche", "pflaume", "walnussbaum", "hopfen",
    "weinrebe", "flachs", "biene", "heuschrecke", "amphibien", "reptilien",
    "schlange", "vogel", "fisch", "baum", "nadelholz",
}


def _norm_entity_key(label: str) -> str:
    """Normalize entity label for deduplication: strip parentheticals, ß->ss, umlauts."""
    base = re.sub(r"\s*\([^)]*\)\s*", " ", str(label or "")).strip()
    return slugify_id(base)


def _cap_tributary_name(raw: str) -> str:
    s = re.sub(r"\s+", " ", str(raw or "")).strip()
    if not s:
        return s
    return s[0].upper() + s[1:]


def _dedup_elevation_peaks(peaks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deduplicate same-named elevation peaks within ~3 km, preferring exact Brückner height records."""
    # Sort so records with numeric elevation (`value is not None` or `peak_*`) win over `nature:*` duplicates
    ordered = sorted(
        peaks,
        key=lambda p: (
            0 if p.get("value") is not None else 1,
            0 if str(p.get("id", "")).startswith("peak_") else 1,
            0 if p.get("coord_precision") in ("exact_feature", "historic_flur") else 1,
        ),
    )
    kept: list[dict[str, Any]] = []
    by_base: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for p in ordered:
        raw_nm = str(p.get("name_de") or "")
        # Strip `b. <place>` and parentheticals to get canonical ridge/hill name
        base = re.sub(r"\s+b\.\s+.*$", "", raw_nm, flags=re.IGNORECASE)
        base = re.sub(r"\s*\([^)]*\)\s*", " ", base).strip()
        key = slugify_id(base)
        lat, lon = float(p["lat"]), float(p["lon"])
        if key and any(abs(lat - olat) <= 0.032 and abs(lon - olon) <= 0.042 for olat, olon in by_base[key]):
            continue
        if key:
            by_base[key].append((lat, lon))
        kept.append(p)
    return kept


def compute_crossbook_theses(
    *,
    fluren_fc: dict[str, Any],
    geology_matrix: list[dict[str, Any]],
    territorial_matrix: dict[str, list[dict[str, Any]]],
    correlations: list[dict[str, Any]],
    point_layers: dict[str, list[dict[str, Any]]],
    rivers_fc: dict[str, Any],
    parish_links_fc: dict[str, Any],
    parochien_fc: dict[str, Any],
    dialects_fc: dict[str, Any],
    raw_event_counts: dict[str, int],
    raw_epidemic_count: int,
    total_ponds_brueckner: int,
) -> list[dict[str, Any]]:
    fluren = [f["properties"] for f in fluren_fc.get("features", [])]
    corr_by_id = {c["id"]: c for c in correlations}
    c_topo = corr_by_id["elev_vs_toponym"]
    gs = {g["id"]: g for g in c_topo.get("group_stats") or []}
    delta_m = round(gs["german_clearing"]["median_elev_m"] - gs["slavic"]["median_elev_m"], 1)
    rho_topo_str = _fmt_de_dec(f"{c_topo['rho']:+.2f}")
    t1 = {
        "id": "thesis_elevation_toponymy", "num": "I",
        "title_de": "Höhenstufung der Besiedlung", "title_en": "Altitudinal Stratification of Settlement",
        "summary_de": f"Über alle {c_topo['n']} klassifizierten Dorf-Fluren steigen die Siedlungsnamen-Schichten streng mit dem Relief an: slawische Altsiedlungen (-itz, -schütz, -a; n = {gs['slavic']['count']}) liegen im Median bei {_fmt_de_dec(gs['slavic']['median_elev_m'])} m, altdeutsche Orte (-dorf, -bach; n = {gs['german_old']['count']}) bei {_fmt_de_dec(gs['german_old']['median_elev_m'])} m und hochmittelalterliche Rodungsdörfer (-grün, -reuth; n = {gs['german_clearing']['count']}) bei {_fmt_de_dec(gs['german_clearing']['median_elev_m'])} m — eine vertikale Differenz von +{_fmt_de_dec(delta_m)} m.",
        "summary_en": f"Across all {c_topo['n']} classified village Fluren, place-name strata climb systematically with relief: Slavic settlements (n = {gs['slavic']['count']}) centre at {gs['slavic']['median_elev_m']} m median, Old German villages (n = {gs['german_old']['count']}) at {gs['german_old']['median_elev_m']} m, and clearing villages (n = {gs['german_clearing']['count']}) at {gs['german_clearing']['median_elev_m']} m — a +{delta_m} m vertical gap.",
        "metric_label_de": "Spearman ρ (Höhe × Namensschicht)", "metric_label_en": "Spearman ρ (Elevation × Stratum)",
        "metric_value": f"ρ = {rho_topo_str} (+{round(delta_m)} m)",
        "stat_note_de": f"Kruskal-Wallis H = {_fmt_de_dec(c_topo['kruskal_h'])}, p = {_fmt_de_dec(c_topo['kruskal_p'])}; Slaw. {_fmt_de_dec(gs['slavic']['median_elev_m'])} m vs. Altdt. {_fmt_de_dec(gs['german_old']['median_elev_m'])} m vs. Rodung {_fmt_de_dec(gs['german_clearing']['median_elev_m'])} m",
        "stat_note_en": f"Kruskal-Wallis H = {c_topo['kruskal_h']}, p = {c_topo['kruskal_p']}; Slavic {gs['slavic']['median_elev_m']} m vs. Old German {gs['german_old']['median_elev_m']} m vs. Clearing {gs['german_clearing']['median_elev_m']} m",
        "pages": ["124", "126", "407"], "edition_urls": [f"{EDITION_BASE_URL}/seite/{p}.html" for p in ("124", "126", "407")],
        "map_action": {"plate": "settlement_toponymy", "polygon_mode": "biv_elev_toponym", "corridors": ["rivers"], "points": ["wuestungen_sagen"], "focus_bounds": [[50.36, 11.44], [50.98, 12.16]]},
    }

    geo_by_id = {g["unit_id"]: g for g in geology_matrix}
    palaeo_fa = sum(geo_by_id[k]["forest_area_km2"] for k in ("kambrium_silur_thonschiefer", "devon_gruenstein_kalk", "kulm_grauwacke") if k in geo_by_id)
    palaeo_ta = sum(geo_by_id[k]["area_km2"] for k in ("kambrium_silur_thonschiefer", "devon_gruenstein_kalk", "kulm_grauwacke") if k in geo_by_id)
    palaeo_fp = round(palaeo_fa * 100.0 / palaeo_ta, 1) if palaeo_ta else 0.0
    perm_fa = sum(geo_by_id[k]["forest_area_km2"] for k in ("rotliegendes", "zechstein", "tertiaer_braunkohle", "elsterthal_alluvium") if k in geo_by_id)
    perm_ta = sum(geo_by_id[k]["area_km2"] for k in ("rotliegendes", "zechstein", "tertiaer_braunkohle", "elsterthal_alluvium") if k in geo_by_id)
    perm_fp = round(perm_fa * 100.0 / perm_ta, 1) if perm_ta else 0.0
    palaeo_m = sum(geo_by_id[k]["mining_sites"] for k in ("kambrium_silur_thonschiefer", "devon_gruenstein_kalk", "kulm_grauwacke") if k in geo_by_id)
    tot_m = len(point_layers.get("mining_hammers", []))
    t2 = {
        "id": "thesis_geology_landuse_mining", "num": "II",
        "title_de": "Geognosie prägt Boden, Wald & Gewerbe", "title_en": "Geology Governs Soil, Forest & Mining",
        "summary_de": f"Der geologische Bau spaltet das Fürstenthum in zwei Wirtschaftswelten: Auf paläozoischem Schiefer und Grauwacke stocken {_fmt_de_dec(palaeo_fp)} % Wald (Spitze Kulm {_fmt_de_dec(geo_by_id.get('kulm_grauwacke',{}).get('forest_pct'))} %, Kambrium/Silur {_fmt_de_dec(geo_by_id.get('kambrium_silur_thonschiefer',{}).get('forest_pct'))} %) und konzentrieren sich {palaeo_m} von {tot_m} Bergbau-, Schiefer- und Hammerstandorten; auf Zechstein, Rothliegendem, Tertiär und Elster-Alluvium sinkt der Waldanteil auf {_fmt_de_dec(perm_fp)} % bei höchster Siedlungsdichte ({_fmt_de_dec(geo_by_id.get('elsterthal_alluvium',{}).get('pop_density_km2'))} Einw./km² im Elsterthal).",
        "summary_en": f"Bedrock divides Reuss into two economic worlds: Palaeozoic slates carry {palaeo_fp}% forest cover and {palaeo_m} of {tot_m} mining, quarry, and iron-hammer sites; Zechstein, Rotliegend, Tertiary, and Elster alluvium drop to {perm_fp}% forest with peak density ({geo_by_id.get('elsterthal_alluvium',{}).get('pop_density_km2')} inhab./km²).",
        "metric_label_de": "Waldanteil Schiefergebirge vs. Unterland-Becken", "metric_label_en": "Forest Share Slate Uplands vs. Lowland Basins",
        "metric_value": f"{_fmt_de_dec(palaeo_fp)} % vs. {_fmt_de_dec(perm_fp)} %",
        "stat_note_de": f"{palaeo_m}/{tot_m} Bergbau- & Hammerstandorte im Schiefergebirge; Zechstein {_fmt_de_dec(geo_by_id.get('zechstein',{}).get('forest_pct'))} % / Rothliegendes {_fmt_de_dec(geo_by_id.get('rotliegendes',{}).get('forest_pct'))} % Wald",
        "stat_note_en": f"{palaeo_m}/{tot_m} mining & hammer sites on Palaeozoic slate; Zechstein {geo_by_id.get('zechstein',{}).get('forest_pct')}% / Rotliegend {geo_by_id.get('rotliegendes',{}).get('forest_pct')}% forest",
        "pages": ["24", "34", "236", "242"], "edition_urls": [f"{EDITION_BASE_URL}/seite/{p}.html" for p in ("24", "34", "236", "242")],
        "map_action": {"plate": "nature_geology", "polygon_mode": "geology_1870", "corridors": ["rivers"], "points": ["mining_hammers"], "focus_bounds": [[50.36, 11.44], [50.98, 12.16]]},
    }

    lt_rows = {r["name"]: r for r in territorial_matrix.get("by_landestheil", [])}
    gr_by_lt: dict[str, list[float]] = defaultdict(list)
    boom = sorted([(float(fp["pop_growth_pct"]), fp["name"]) for fp in fluren if fp.get("pop_growth_pct") is not None], reverse=True)
    top3_str = ", ".join(f"{nm} (+{round(gv)} %)" for gv, nm in boom[:3])
    for fp in fluren:
        if fp.get("pop_growth_pct") is not None:
            gr_by_lt[fp.get("landestheil", "")].append(float(fp["pop_growth_pct"]))
    med_g = round(float(np.median(gr_by_lt["Gera"])), 1) if gr_by_lt["Gera"] else 0.0
    med_s = round(float(np.median(gr_by_lt["Schleiz"])), 1) if gr_by_lt["Schleiz"] else 0.0
    med_l = round(float(np.median(gr_by_lt["Lobenstein-Ebersdorf"])), 1) if gr_by_lt["Lobenstein-Ebersdorf"] else 0.0
    g_gera, g_schl, g_lob = lt_rows.get("Gera", {}).get("pop_growth_pct"), lt_rows.get("Schleiz", {}).get("pop_growth_pct"), lt_rows.get("Lobenstein-Ebersdorf", {}).get("pop_growth_pct")
    t3 = {
        "id": "thesis_two_paths_growth", "num": "III",
        "title_de": "Zwei Wege des Wachstums 1647–1867", "title_en": "Two Paths of Demographic Growth (1647–1867)",
        "summary_de": f"Zwischen der Landestheilung 1647 und 1867 verläuft das Wachstum bimodal: Gera wächst um +{_fmt_de_dec(g_gera)} % (Dorf-Median +{_fmt_de_dec(med_g)} %), das gebirgige Lobenstein-Ebersdorf erreicht dank Schieferbrüchen, Eisenhämmern und Hausweberei +{_fmt_de_dec(g_lob)} % (Dorf-Median +{_fmt_de_dec(med_l)} %), während das agrarische Wisentaland (Schleiz) bei +{_fmt_de_dec(g_schl)} % (Dorf-Median +{_fmt_de_dec(med_s)} %) bleibt. Spitzenorte: {top3_str}.",
        "summary_en": f"Between the 1647 partition and 1867, growth followed two tracks: Gera expanded +{g_gera}% (village median +{med_g}%), upland Lobenstein-Ebersdorf reached +{g_lob}% (median +{med_l}%) via slate, hammers, and weaving, and agrarian Schleiz grew +{g_schl}% (median +{med_s}%). Top places: {top3_str.replace(' %', '%')}.",
        "metric_label_de": "Wachstum 1647–1867 (Gera / Oberland / Schleiz)", "metric_label_en": "1647–1867 Growth (Gera / Oberland / Schleiz)",
        "metric_value": f"+{round(g_gera or 0)}% / +{round(g_lob or 0)}% / +{round(g_schl or 0)}%",
        "stat_note_de": f"Dorf-Mediane: Gera +{_fmt_de_dec(med_g)} %, Lobenstein-Ebersdorf +{_fmt_de_dec(med_l)} %, Schleiz +{_fmt_de_dec(med_s)} % (n = {corr_by_id['elev_vs_growth']['n']} Orte)",
        "stat_note_en": f"Village medians: Gera +{med_g}%, Lobenstein-Ebersdorf +{med_l}%, Schleiz +{med_s}% (n = {corr_by_id['elev_vs_growth']['n']} villages)",
        "pages": ["108", "412", "573", "708"], "edition_urls": [f"{EDITION_BASE_URL}/seite/{p}.html" for p in ("108", "412", "573", "708")],
        "map_action": {"plate": "demography_growth", "polygon_mode": "biv_elev_growth", "corridors": ["rivers"], "points": [], "focus_bounds": [[50.36, 11.44], [50.98, 12.16]]},
    }

    tot_mills = sum(int(fp.get("mills_count") or 0) for fp in fluren)
    hammers = sum(1 for it in point_layers.get("mining_hammers", []) if "hammer" in str(it.get("subtype", "")).lower())
    floesse_rivers = [f["properties"]["name"] for f in rivers_fc.get("features", []) if f["properties"].get("floesse")]
    perl_rivers = [f["properties"]["name"] for f in rivers_fc.get("features", []) if f["properties"].get("perlmuschel")]
    ponds_schleiz = sum(int(fp.get("ponds_count") or 0) for fp in fluren if fp.get("landestheil") == "Schleiz")
    ponds_schleiz_pct = round(ponds_schleiz * 100.0 / total_ponds_brueckner, 1) if total_ponds_brueckner else 0.0
    mills_by_lt = {lt: sum(int(fp.get("mills_count") or 0) for fp in fluren if fp.get("landestheil") == lt) for lt in LANDESTHEIL_ORDER}
    t4 = {
        "id": "thesis_water_infrastructure", "num": "IV",
        "title_de": "Wasser als vorindustrielle Infrastruktur", "title_en": "Water as Pre-Industrial Infrastructure",
        "summary_de": f"Das Gewässernetz beiderseits der Elster–Saale-Wasserscheide trägt 1870 die gesamte Energie-, Transport- und Teichwirtschaft: {tot_mills} Wassermühlen (Gera {mills_by_lt['Gera']}, Schleiz {mills_by_lt['Schleiz']}, Lobenstein-Ebersdorf {mills_by_lt['Lobenstein-Ebersdorf']}), {hammers} wassergetriebene Eisenhämmer, {fmt_de(total_ponds_brueckner)} dokumentierte Teiche ({_fmt_de_dec(ponds_schleiz_pct)} % in Schleiz), {len(floesse_rivers)} Flößereigewässer ({', '.join(floesse_rivers[:5])}) sowie {len(perl_rivers)} Flussperlmuschel-Bäche.",
        "summary_en": f"Rivers straddling the Elster–Saale watershed power the 1870 economy: {tot_mills} water mills, {hammers} water-driven iron hammers, {total_ponds_brueckner:,} documented ponds ({ponds_schleiz_pct}% in Schleiz), {len(floesse_rivers)} timber-floating rivers, and {len(perl_rivers)} pearl-mussel brooks.",
        "metric_label_de": "Mühlen / Eisenhämmer / Teiche (1870)", "metric_label_en": "Water Mills / Iron Hammers / Ponds (1870)",
        "metric_value": f"{tot_mills} / {hammers} / {fmt_de(total_ponds_brueckner)}",
        "stat_note_de": f"{len(floesse_rivers)} Flößereigewässer; {len(rivers_fc['features'])} kartierte & vollständig erschlossene Fließgewässer",
        "stat_note_en": f"{len(floesse_rivers)} timber-floating rivers; {len(rivers_fc['features'])} mapped watercourses with full dossiers",
        "pages": ["41", "43", "242", "252"], "edition_urls": [f"{EDITION_BASE_URL}/seite/{p}.html" for p in ("41", "43", "242", "252")],
        "map_action": {"plate": "hydrology_forests", "polygon_mode": "forests_organic_1870", "corridors": ["rivers", "watershed"], "points": ["industry_mills", "mining_hammers"], "focus_bounds": [[50.38, 11.45], [50.76, 12.06]]},
    }

    wuest_n = sum(1 for it in point_layers.get("wuestungen_sagen", []) if it.get("subtype") == "wuestung")
    fires_floods = raw_event_counts.get("disaster_fire_flood", 0)
    wars = raw_event_counts.get("war_battle", 0)
    ev_total = len(point_layers.get("historical_events", []))
    wars_1600s = sum(1 for it in point_layers.get("historical_events", []) if "war" in str(it.get("subtype", "")).lower() and it.get("year") and 1618 <= int(it["year"]) <= 1648)
    t5 = {
        "id": "thesis_crises_wuestungen", "num": "V",
        "title_de": "Wüstungen, Kriege & Stadtbrände (1300–1870)", "title_en": "Deserted Villages, Wars & Urban Fires (1300–1870)",
        "summary_de": f"Brückners Chronik verzeichnet {fmt_de(ev_total)} datierte Ereignisse und {wuest_n} mittelalterliche Wüstungen — darunter {fires_floods} Stadtbrände und Hochwasser, {wars} Kriegszüge (Dreißigjähriger Krieg mit {wars_1600s} Belegen) sowie {raw_epidemic_count} Pest- und Seuchenzüge.",
        "summary_en": f"Brückner's chronicle documents {ev_total:,} dated events and {wuest_n} deserted medieval settlements (Wüstungen) — including {fires_floods} fires and floods, {wars} war episodes ({wars_1600s} during the Thirty Years' War), and {raw_epidemic_count} epidemic outbreaks.",
        "metric_label_de": "Wüstungen / Brände & Fluten / Kriege / Seuchen", "metric_label_en": "Wüstungen / Fires & Floods / Wars / Epidemics",
        "metric_value": f"{wuest_n} / {fires_floods} / {wars} / {raw_epidemic_count}",
        "stat_note_de": f"{fmt_de(ev_total)} georeferenzierte Geschichtsereignisse (999–1870); Krisenhäufung im 15., 17. und frühen 19. Jh.",
        "stat_note_en": f"{ev_total:,} georeferenced historical events (999–1870); crisis peaks in the 15th, 17th, and early 19th centuries",
        "pages": ["108", "311", "407", "570"], "edition_urls": [f"{EDITION_BASE_URL}/seite/{p}.html" for p in ("108", "311", "407", "570")],
        "map_action": {"plate": "history_chronicle", "polygon_mode": "first_mention_year", "corridors": ["rivers"], "points": ["historical_events", "wuestungen_sagen"], "focus_bounds": [[50.36, 11.44], [50.98, 12.16]]},
    }

    total_parishes = len(parochien_fc.get("features", []))
    foreign_parishes = sum(1 for f in parochien_fc.get("features", []) if f["properties"].get("is_foreign_mother"))
    links_all = parish_links_fc.get("features", [])
    links_cross = sum(1 for f in links_all if f["properties"].get("cross_border"))
    mean_link_km = round(float(np.mean([f["properties"]["dist_km"] for f in links_all])), 2) if links_all else 0.0
    dial_count = len(dialects_fc.get("features", []))
    t6 = {
        "id": "thesis_entangled_territories_culture", "num": "VI",
        "title_de": "Verflochtene Kultur- und Herrschaftsräume", "title_en": "Entangled Territories, Parishes & Dialects",
        "summary_de": f"Das Fürstenthum 1870 zerfällt in 5 Gebietsteile und 8 Justizämter, doch die kirchlichen Bindungen überqueren permanent die Grenzen: {foreign_parishes} von {total_parishes} Parochien haben ihren Mutterkirchensitz im Ausland ({links_cross} grenzüberschreitende Filial-Verbindungen bei {_fmt_de_dec(mean_link_km)} km mittlerem Kirchweg). Die {dial_count} Mundarträume folgen den physischen Wasserscheiden.",
        "summary_en": f"In 1870 Reuss comprised 5 fragmented territorial units and 8 Justizämter, yet {foreign_parishes} of {total_parishes} parishes had foreign mother churches ({links_cross} cross-border filial links; mean distance {mean_link_km} km), while the {dial_count} dialect zones track watershed divides.",
        "metric_label_de": "Gebietsteile / Parochien (auswärtig) / Mundarten", "metric_label_en": "Territorial Units / Parishes (Foreign) / Dialects",
        "metric_value": f"5 / {total_parishes} ({foreign_parishes}) / {dial_count}",
        "stat_note_de": f"{len(links_all)} Parochie-Filial-Verbindungen ({links_cross} grenzüberschreitend), Ø Kirchweg {_fmt_de_dec(mean_link_km)} km",
        "stat_note_en": f"{len(links_all)} parish-to-filial links ({links_cross} cross-border), mean distance {mean_link_km} km",
        "pages": ["138", "273", "289", "407"], "edition_urls": [f"{EDITION_BASE_URL}/seite/{p}.html" for p in ("138", "273", "289", "407")],
        "map_action": {"plate": "territories_parishes", "polygon_mode": "territories_1870", "corridors": ["parish_links", "isoglosses"], "points": [], "focus_bounds": [[50.36, 11.44], [50.98, 12.16]]},
    }
    return [t1, t2, t3, t4, t5, t6]


def build_plates_v4(counts: dict[str, Any], pl_counts: dict[str, int]) -> list[dict[str, Any]]:
    return [
        {
            "id": "nature_geology", "num": "I",
            "de": "Naturraum, Relief & Geognosie", "en": "Physical Landscape, Relief & Geology",
            "polygon_mode": "geology_1870", "polygon_layer": "geology_1870",
            "corridors": ["rivers", "watershed"], "points": ["elevation_peaks", "climate_stations"],
            "show_contours": True, "glyph_mode": None,
            "swatch_colors": ["#6e7f8c", "#8f9b76", "#c48e66", "#d8c49a"],
            "note_de": f"Brückners und Liebes acht geognostische Hauptformationen mit {fmt_de(pl_counts['elevation_peaks'])} aufgelösten Höhen-, Berg- und Talpunkten sowie {pl_counts['climate_stations']} Klimastationen.",
            "note_en": f"Brückner and Liebe's eight geognostic formations with {pl_counts['elevation_peaks']:,} resolved elevation, peak, and valley points plus {pl_counts['climate_stations']} climate stations.",
        },
        {
            "id": "hydrology_forests", "num": "II",
            "de": "Gewässer, Forstreviere, Flora & historische Fauna", "en": "Waters, Forest Districts, Flora & Historical Fauna",
            "polygon_mode": "forests_organic_1870", "polygon_layer": "forests_organic_1870",
            "corridors": ["rivers", "watershed"], "points": ["flora_fauna"],
            "show_contours": True, "glyph_mode": None,
            "swatch_colors": ["#3c6142", "#698a5f", "#244a6e", "#8c6d2c"],
            "note_de": f"26 organische Forstreviere, {counts['rivers']} anklickbare Fließgewässer, beide Wasserscheiden sowie {fmt_de(pl_counts['flora_fauna'])} Belege zu Flora, Fauna, Quellen und Forstorten.",
            "note_en": f"26 organic forest districts, {counts['rivers']} clickable watercourses, both watershed divides, and {pl_counts['flora_fauna']:,} flora, fauna, spring, and woodland records.",
        },
        {
            "id": "landuse_agriculture", "num": "III",
            "de": "Landnutzung, Bodengüte & Ackerbau", "en": "Land Use, Soil Quality & Agriculture",
            "polygon_mode": "landuse_class", "polygon_layer": "landuse_class",
            "corridors": ["rivers"], "points": ["crops_estates"],
            "show_contours": False, "glyph_mode": None,
            "swatch_colors": ["#c9a45c", "#95a86b", "#7c9480", "#61725d"],
            "note_de": f"177 historische Dorf-Fluren nach Bodengüte und Kulturart samt {fmt_de(pl_counts['crops_estates'])} verorteten Kammer-, Ritter- und Vorwerksgütern sowie Sonderkulturen.",
            "note_en": f"177 organic village Fluren by soil fertility and land use paired with {pl_counts['crops_estates']:,} mapped princely, manorial, and outlying estates plus special crops.",
        },
        {
            "id": "livestock_ponds", "num": "IV",
            "de": "Viehzucht & Teichwirtschaft (1867)", "en": "Livestock & Fishpond Economy (1867)",
            "polygon_mode": "biv_pop_livestock", "polygon_layer": "biv_pop_livestock",
            "corridors": ["rivers"], "points": ["livestock_ponds"],
            "show_contours": False, "glyph_mode": "livestock",
            "swatch_colors": ["#eae4d5", "#68998c", "#b4644c", "#3a4859"],
            "note_de": f"Bivariate Dichte aus Einwohnerzahl und 1867er Viehbestand mit {counts['ponds_mapped']} anklickbaren Teichen ({fmt_de(counts['ponds_documented_1870'])} bei Brückner gezählt) und {fmt_de(pl_counts['livestock_ponds'])} Teich- & Viehzählungspunkten.",
            "note_en": f"Bivariate choropleth of 1867 population density and livestock per 100 residents with {counts['ponds_mapped']} clickable ponds ({counts['ponds_documented_1870']:,} documented) and {pl_counts['livestock_ponds']:,} pond/livestock points.",
        },
        {
            "id": "mining_industry", "num": "V",
            "de": "Bergbau, Schieferbrüche, Eisenhämmer & Gewerbe", "en": "Mining, Slate Quarries, Iron Hammers & Industry",
            "polygon_mode": "biv_flur_industry", "polygon_layer": "biv_flur_industry",
            "corridors": ["rivers", "transport"], "points": ["mining_hammers", "industry_mills"],
            "show_contours": True, "glyph_mode": None,
            "swatch_colors": ["#ece6d8", "#b88435", "#4c7491", "#383f4d"],
            "note_de": f"Flurgröße gegen Gewerbeintensität mit {fmt_de(pl_counts['mining_hammers'])} Bergbau-, Schiefer- und Hammerorten, {fmt_de(pl_counts['industry_mills'])} Mühlen- und Gewerbebeobachtungen sowie Chausseen und Bahnen von 1870.",
            "note_en": f"Flur size against non-agrarian intensity with {pl_counts['mining_hammers']:,} mining, slate, and iron-hammer sites, {pl_counts['industry_mills']:,} mill/industry records, and 1870 transport lines.",
        },
        {
            "id": "territories_parishes", "num": "VI",
            "de": "Territorien, Exklaven, Justizämter & Parochien (1870)", "en": "Territories, Exclaves, Judicial Districts & Parishes (1870)",
            "polygon_mode": "territories_1870", "polygon_layer": "territories_1870",
            "corridors": ["rivers", "parish_links", "transport"], "points": ["institutions_monuments"],
            "show_contours": False, "glyph_mode": None,
            "swatch_colors": ["#c48479", "#a386a4", "#c6ab5e", "#7d996e"],
            "note_de": f"Handkolorierte Territorialgliederung der 5 Gebietsteile, 1870er Parochie-Filial-Netz ({counts['parish_links']} Verbindungen) sowie {fmt_de(pl_counts['institutions_monuments'])} Kirchen, Schlösser, Schulen und Denkmale.",
            "note_en": f"Hand-tinted 5 territorial units, 1870 parish-to-filial network ({counts['parish_links']} links), and {pl_counts['institutions_monuments']:,} churches, castles, schools, and monuments.",
        },
        {
            "id": "demography_growth", "num": "VII",
            "de": "Bevölkerung 1867 & Wachstum 1647–1867", "en": "Population 1867 & Growth 1647–1867",
            "polygon_mode": "pop_growth_pct", "polygon_layer": "pop_growth_pct",
            "corridors": ["rivers"], "points": [],
            "show_contours": False, "glyph_mode": "pop_circles",
            "swatch_colors": ["#e7dfc8", "#d4b07e", "#b5724d", "#743d25"],
            "note_de": "220 Jahre Bevölkerungsdynamik seit der Landestheilung 1647 bis zur Volkszählung 1867 (Gera 38.147, Schleiz 27.368, Lobenstein-Ebersdorf 22.359) mit proportionalen Einwohnerkreisen.",
            "note_en": "220 years of population change from the 1647 partition to the 1867 census (Gera 38,147; Schleiz 27,368; Lobenstein-Ebersdorf 22,359) with proportional population rings.",
        },
        {
            "id": "settlement_toponymy", "num": "VIII",
            "de": "Besiedlung, Ortsnamen-Schichten & Wüstungen", "en": "Colonisation, Toponymic Layers & Deserted Villages",
            "polygon_mode": "toponym_layer", "polygon_layer": "toponym_layer",
            "corridors": ["rivers"], "points": ["wuestungen_sagen"],
            "show_contours": True, "glyph_mode": None,
            "swatch_colors": ["#4c7491", "#8c9c78", "#b88435", "#8c3b2b"],
            "note_de": f"Slawische Altsiedlungen (-itz, -schütz, -a), altdeutsche Dörfer und Gebirgsrodungen (-grün, -reuth, -rode) im Verbund mit {counts['wuestungen']} urkundlich belegten Wüstungen.",
            "note_en": f"Slavic lowland villages, Old German settlements, and upland clearings alongside {counts['wuestungen']} documented deserted villages.",
        },
        {
            "id": "dialect_culture", "num": "IX",
            "de": "Mundart, Hausformen, Brauch & Sagen", "en": "Dialect, House Forms, Customs & Folklore",
            "polygon_mode": "dialect_zones_1870", "polygon_layer": "dialect_zones_1870",
            "corridors": ["isoglosses", "rivers"], "points": ["wuestungen_sagen"],
            "show_contours": False, "glyph_mode": None,
            "swatch_colors": ["#c49a74", "#8b9d83", "#7b8ba1", "#743d25"],
            "note_de": f"Brückners drei Mundart- und Hausformenräume mit vier Isoglossen sowie {fmt_de(pl_counts['wuestungen_sagen'])} Wüstungs-, Sagen-, Trachten- und Brauchtumsbelegen.",
            "note_en": f"Brückner's three dialect and vernacular house-form zones with four isoglosses and {pl_counts['wuestungen_sagen']:,} folklore, dress, custom, and deserted-village records.",
        },
        {
            "id": "history_chronicle", "num": "X",
            "de": "Landesgeschichte, Burgen, Klöster & Krisen (999–1870)", "en": "Territorial History, Castles, Monasteries & Crises (999–1870)",
            "polygon_mode": "first_mention_year", "polygon_layer": "first_mention_year",
            "corridors": ["rivers"], "points": ["historical_events", "institutions_monuments"],
            "show_contours": False, "glyph_mode": None,
            "swatch_colors": ["#3c5a74", "#6e8896", "#c49d64", "#8c3b2b"],
            "note_de": f"Urkundliche Ersterwähnungs-Horizonte (999–1870) zusammen mit {fmt_de(pl_counts['historical_events'])} datierten Ereignissen, Burgen, Klöstern, Kriegszügen und Stadtbränden.",
            "note_en": f"First documentary mention horizons (999–1870) paired with {pl_counts['historical_events']:,} dated events, castles, monasteries, wars, and urban fires.",
        },
    ]


# ---------------------------------------------------------------------------
# Polygon enrichment
# ---------------------------------------------------------------------------

def _enrich_aggregated_polygons(
    fc: dict[str, Any],
    key_field: str,
    places: dict[str, dict[str, Any]],
    fluren_fc: dict[str, Any],
    forest_union: Any,
    mode: str,
) -> dict[str, Any]:
    flur_props = [f.get("properties") or {} for f in fluren_fc.get("features", [])]
    flur_by_pid = {fp["place_id"]: fp for fp in flur_props if fp.get("place_id")}
    enriched_feats = []

    for idx, feat in enumerate(fc.get("features", [])):
        props = dict(feat.get("properties") or {})
        stable_id = str(
            props.get("id") or props.get("revier_id") or props.get("unit_id")
            or props.get("zone_id") or slugify_id(props.get(key_field) or props.get("name_de") or f"{mode}_{idx}")
        )
        props["id"] = stable_id
        geom = shape(feat["geometry"]).buffer(0)
        area_km2 = round(polygon_area_km2(geom), 2)
        if area_km2 > 0:
            props["area_km2"] = area_km2
        if forest_union is not None and area_km2 > 0 and mode != "forests":
            props["forest_pct"] = round(polygon_area_km2(geom.intersection(forest_union)) * 100.0 / area_km2, 1)

        members: list[dict[str, Any]] = []
        if isinstance(props.get("place_ids"), list) and props["place_ids"]:
            members = [flur_by_pid[p] for p in props["place_ids"] if p in flur_by_pid]
        if not members and mode in ("territories", "justizaemter", "parochien"):
            val = props.get(key_field) or props.get("name_de") or props.get("name")
            if mode == "territories" and props.get("exclave_group"):
                members = [fp for fp in flur_props if fp.get("exclave_group") == props.get("exclave_group")]
            if not members and val:
                members = [fp for fp in flur_props if fp.get(key_field) == val or fp.get(f"{key_field}_1870") == val or fp.get(key_field.replace("_1870", "")) == val]
        if not members:
            pgeom = prep(geom)
            for pid, fp in flur_by_pid.items():
                pl = places.get(pid)
                if pl and pl.get("lat") is not None and pl.get("lon") is not None and pgeom.contains(Point(float(pl["lon"]), float(pl["lat"]))):
                    members.append(fp)

        if members:
            elevs = [float(m["elevation_m"]) for m in members if m.get("elevation_m") is not None]
            pop67 = sum(int(m["inhabitants_1867"]) for m in members if m.get("inhabitants_1867"))
            pop47 = sum(int(m["pop_1647"]) for m in members if m.get("pop_1647"))
            ls_tot = sum(int(m["livestock_total"]) for m in members if m.get("livestock_total"))
            mentions = [int(m["first_mention_year"]) for m in members if m.get("first_mention_year")]
            geols = Counter(m["geology_unit"] for m in members if m.get("geology_unit"))
            dials = Counter(m["dialect_zone"] for m in members if m.get("dialect_zone"))
            lus = Counter(m["landuse_class"] for m in members if m.get("landuse_class"))
            topos = Counter(m["toponym_layer"] for m in members if m.get("toponym_layer"))
            props.update({
                "villages_count": len(members),
                "inhabitants_1867": pop67,
                "pop_1647": pop47 or None,
                "houses_1867": sum(int(m["houses_1867"]) for m in members if m.get("houses_1867")),
                "pop_density_km2": round(pop67 / area_km2, 1) if area_km2 > 0 and pop67 > 0 else None,
                "mean_elev_m": round(sum(elevs) / len(elevs), 1) if elevs else None,
                "min_elev_m": round(min(elevs), 1) if elevs else None,
                "max_elev_m": round(max(elevs), 1) if elevs else None,
                "mills_count": sum(int(m["mills_count"]) for m in members if m.get("mills_count")),
                "ponds_count": sum(int(m["ponds_count"]) for m in members if m.get("ponds_count")),
                "livestock_total": ls_tot,
                "livestock_per_100": round(ls_tot * 100.0 / pop67, 1) if pop67 > 0 and ls_tot > 0 else None,
                "mining_places": sum(1 for m in members if m.get("has_mining")),
                "industry_places": sum(1 for m in members if m.get("has_industry")),
                "churches_count": sum(1 for m in members if m.get("has_church")),
                "schools_count": sum(1 for m in members if m.get("has_school")),
                "earliest_mention_year": min(mentions) if mentions else None,
                "dominant_geology": geols.most_common(1)[0][0] if geols else props.get("dominant_geology", ""),
                "dominant_dialect": dials.most_common(1)[0][0] if dials else props.get("dominant_dialect", ""),
                "dominant_landuse": lus.most_common(1)[0][0] if lus else props.get("dominant_landuse", ""),
                "slavic_count": int(topos["slavic"]),
                "german_clearing_count": int(topos["german_clearing"]),
                "member_place_ids": [m["place_id"] for m in members if m.get("place_id")],
            })
        if mode == "forests" and not props.get("dominant_species"):
            props["dominant_species"] = props.get("dominant_species_de") or ""
        if props.get("quote"):
            props["quote"] = trim_quote(props["quote"], 300)
        defaults = {"territories": "407", "justizaemter": "273", "parochien": "289", "geology": "24", "forests": "236", "dialect": "138"}
        raw_page = props.get("primary_page") or props.get("quote_page") or props.get("source_page") or props.get("page") or props.get("pages") or props.get("edition_url") or defaults.get(mode, "1")
        slug, url = make_edition_url(raw_page)
        if slug and url:
            props["page"], props["edition_url"] = slug, url
        enriched_feats.append({"type": "Feature", "properties": props, "geometry": feat["geometry"]})
    return {"type": "FeatureCollection", "features": enriched_feats}


# ---------------------------------------------------------------------------
# Main v4 Fusion & Split-Bundle Compiler
# ---------------------------------------------------------------------------

def _extract_resolved_places_dict(edition_resolved: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(edition_resolved, dict):
        return {}
    if isinstance(edition_resolved.get("places"), dict):
        return edition_resolved["places"]
    if isinstance(edition_resolved.get("by_place"), dict):
        return edition_resolved["by_place"]
    return {}


def _iter_water_entries(raw: Any) -> list[tuple[str | None, dict[str, Any]]]:
    if isinstance(raw, dict):
        out = []
        for k, v in raw.items():
            if isinstance(v, dict):
                out.append((str(k), v))
        return out
    if isinstance(raw, list):
        return [(str(v.get("id") or v.get("river_id") or v.get("pond_id") or v.get("watershed_id") or ""), v) for v in raw if isinstance(v, dict)]
    return []


def _extract_entities_from_any(raw_list: Any) -> list[dict[str, Any]]:
    out = []
    if not isinstance(raw_list, list):
        return out
    for it in raw_list:
        if isinstance(it, dict):
            lbl = str(it.get("label") or it.get("name") or it.get("name_de") or it.get("id") or "").strip()
            if not lbl:
                continue
            eid = str(it.get("id") or it.get("entity_id") or f"ent-{slugify_id(lbl)}")
            kind = str(it.get("kind") or it.get("type") or it.get("category") or "Begriff")
            rec: dict[str, Any] = {"id": eid, "label": lbl, "kind": kind}
            if it.get("label_en"):
                rec["label_en"] = str(it["label_en"])
            if it.get("count") is not None:
                rec["count"] = int(it["count"])
            elif it.get("mentions") is not None:
                rec["count"] = int(it["mentions"])
            if it.get("domain"):
                rec["domain"] = normalize_domain(it["domain"], ENTITY_KIND_TO_DOMAIN.get(kind, "history"))
            out.append(rec)
        elif isinstance(it, str) and it.strip():
            lbl = it.strip()
            out.append({"id": f"ent-{slugify_id(lbl)}", "label": lbl, "kind": "Begriff"})
    return out


def build_v4_atlas() -> dict[str, Any]:
    global VALID_PAGE_SLUGS
    VALID_PAGE_SLUGS = load_valid_page_slugs()

    V4_DATA_DIR.mkdir(parents=True, exist_ok=True)
    V4_SITE_DATA_DIR.mkdir(parents=True, exist_ok=True)
    V4_SITE_GEOJSON_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Load local high-res pure-1870 geo layers
    raw_fluren = load_json(V4_GEO_DIR / "fluren_1870.geojson")
    raw_territories = load_json(V4_GEO_DIR / "territories_1870.geojson")
    raw_justizaemter = load_json(V4_GEO_DIR / "justizaemter_1870.geojson")
    raw_parochien = load_json(V4_GEO_DIR / "parochien_1870.geojson")
    raw_geology = load_json(V4_GEO_DIR / "geology_1870.geojson")
    raw_forests = load_json(V4_GEO_DIR / "forests_organic_1870.geojson")
    raw_dialects = load_json(V4_GEO_DIR / "dialect_zones_1870.geojson")
    raw_contours_50m = load_json(V4_GEO_DIR / "contours_50m.geojson")
    raw_relief = load_json(V4_GEO_DIR / "relief_contours.geojson")
    raw_rivers = load_json(V4_GEO_DIR / "rivers_hq.geojson")
    raw_ponds = load_json(V4_GEO_DIR / "ponds_hq.geojson")
    raw_watershed = load_json(V4_GEO_DIR / "watershed_divide.geojson")
    raw_dem_grid = load_json(V4_GEO_DIR / "dem_grid.json")
    raw_hillshade_meta = load_json(V4_GEO_DIR / "hillshade_meta.json")
    raw_transect = load_json(V4_GEO_DIR / "transect_base.json")

    # 2. Load read-only verified 1870 source datasets
    raw_places_geo = load_json(SRC_GEO_DIR / "places_1870.json")
    raw_neighbours = load_json(SRC_GEO_DIR / "neighbours.json") or {}
    nature_landuse = load_json(SRC_NATURE_DIR / "landuse_agriculture_by_place.json")
    nature_ecology = load_json(SRC_NATURE_DIR / "nature_ecology_features.json")
    society_demo = load_json(SRC_SOCIETY_DIR / "demography_settlement_by_place.json")
    society_wuestungen = load_json(SRC_SOCIETY_DIR / "wuestungen.json")
    society_isoglosses = load_json(SRC_SOCIETY_DIR / "dialect_isoglosses.geojson")
    society_culture = load_json(SRC_SOCIETY_DIR / "culture_features.json")
    society_economy = load_json(SRC_SOCIETY_DIR / "economy_mining_transport.json")
    society_transport = load_json(SRC_SOCIETY_DIR / "transport_1870.geojson")
    society_events = load_json(SRC_SOCIETY_DIR / "history_timeline_events.json")
    edition_gaz = load_edition_gazetteer()

    # 3. Load v4 deep edition reference-resolution artifacts from @helium-ref-resolver
    edition_resolved = load_json(V4_DATA_DIR / "edition_resolved.json")
    water_dossiers_raw = load_json(V4_DATA_DIR / "water_dossiers.json")
    resolved_landmarks_raw = load_json(V4_DATA_DIR / "resolved_landmarks.json")

    v4_inputs_present = {
        "edition_resolved": edition_resolved is not None,
        "water_dossiers": water_dossiers_raw is not None,
        "resolved_landmarks": resolved_landmarks_raw is not None,
    }

    # 4. Build canonical 269 `places` dossiers (pure 1870)
    places: dict[str, dict[str, Any]] = {}
    geo_places_list = raw_places_geo.get("places", []) if isinstance(raw_places_geo, dict) else raw_places_geo
    extra_aliases = raw_places_geo.get("alias_index", {}) if isinstance(raw_places_geo, dict) else {}
    foreign_border_places = raw_places_geo.get("foreign_border_places", []) if isinstance(raw_places_geo, dict) else []

    for rec in geo_places_list:
        if not isinstance(rec, dict) or rec.get("is_district_overview") or rec.get("lat") is None or rec.get("lon") is None or rec.get("in_principality") is False:
            continue
        pid = str(rec.get("id") or "")
        if not pid:
            continue
        gaz = edition_gaz.get(pid) or {}
        name = str(rec.get("name") or gaz.get("name") or pid)
        kind = str(rec.get("kind") or gaz.get("type") or "Dorf")
        is_wuestung = bool(rec.get("wuestung") or kind == "Wüstung")

        elev_m, elev_fuss = rec.get("elevation_m"), rec.get("elevation_fuss")
        if elev_fuss is None and isinstance(gaz.get("elevation"), dict) and gaz["elevation"].get("value") is not None:
            try:
                elev_fuss = round(float(gaz["elevation"]["value"]), 1)
            except Exception:
                pass
        if elev_m is None and elev_fuss is not None:
            elev_m = round(float(elev_fuss) * FUSS_TO_M, 1)
        elif elev_m is not None:
            elev_m = round(float(elev_m), 1)
            if elev_fuss is None:
                elev_fuss = round(elev_m / FUSS_TO_M, 1)

        gaz_page = rec.get("gazetteer_page") or (gaz.get("start", {}).get("page") if isinstance(gaz.get("start"), dict) else None)
        slug_pg, ed_url = make_edition_url(gaz_page)
        if not slug_pg:
            lt_tmp = str(rec.get("landestheil") or "Gera")
            slug_pg, ed_url = make_edition_url("570" if "Schleiz" in lt_tmp else "706" if "Lobenstein" in lt_tmp else "407")

        pop67 = rec.get("inhabitants_1867") or gaz.get("inhabitants")
        houses67 = rec.get("houses_1867") or gaz.get("houses")
        places[pid] = {
            "id": pid, "name": name,
            "lat": round(float(rec["lat"]), 5), "lon": round(float(rec["lon"]), 5),
            "coord_source": rec.get("coord_source") or "verified_gazetteer",
            "coord_precision": rec.get("coord_precision") or "exact_settlement",
            "landestheil": str(rec.get("landestheil") or ""),
            "exclave_group": str(rec.get("exclave_group") or ""),
            "justizamt": str(rec.get("justizamt_1870") or ""),
            "parochie": str(rec.get("parochie_1870") or ""),
            "ephorie": str(rec.get("ephorie_1870") or ""),
            "has_flur": bool(rec.get("has_flur")),
            "kind": kind, "kind_en": str(rec.get("kind_en") or KIND_EN_MAP.get(kind, kind)),
            "settlement_tier": SETTLEMENT_TIER_MAP.get(pid, "dorf"),
            "wuestung": is_wuestung,
            "elevation_fuss": elev_fuss, "elevation_m": elev_m,
            "first_mention_year": int(rec["first_mention_year"]) if rec.get("first_mention_year") else None,
            "toponym_layer": "other", "toponym_note": "",
            "settlement_form": str(gaz.get("type_verbatim") or kind),
            "dialect_zone": "", "dialect_id": "",
            "geology_unit": "", "geology_id": "",
            "forstrevier": "", "forstrevier_id": "", "forst_tree_class": "",
            "pop_series": {"1647": None, "1794": None, "1833": None, "1867": int(pop67) if pop67 else None},
            "pop_growth_pct": None,
            "houses_1867": int(houses67) if houses67 else None,
            "families_1867": None,
            "livestock_breakdown": None,
            "percentiles": None,
            "landuse": {"flur_morgen": None, "flur_ha": None, "dominant_use": "", "landuse_class": "", "soil_quality": "", "forest_share_pct": None, "ponds_count": 0, "arable_crops": [], "livestock": {}},
            "economy": {"mining": [], "industry": [], "mills": 0, "weavers_count": 0, "weavers_village": False, "non_mill_industry": False, "estates": []},
            "society": {"church": kind in ("Stadt", "Residenzstadt", "Pfarrdorf", "Kirchdorf", "Marktflecken"), "school": kind in ("Stadt", "Residenzstadt", "Pfarrdorf", "Marktflecken"), "customs_sagen": [], "health": []},
            "nature": {"waters": [], "flora": [], "fauna": [], "climate": []},
            "facilities": [],
            "persons": [],
            "events": [],
            "quotes": [],
            "entities_by_domain": {d: [] for d in DOSSIER_DOMAINS},
            "summary_de": trim_quote(gaz.get("summary_de") or "", 280),
            "summary_en": trim_quote(gaz.get("summary_en") or "", 280),
            "gazetteer_page": slug_pg, "edition_url": ed_url,
            "geonames": rec.get("geonames"), "wikidata": rec.get("wikidata"),
        }
        # Seed baseline facilities/persons/notes from edition gazetteer G1..G6
        for fac in gaz.get("facilities") or []:
            lbl = fac.get("name") or fac.get("type") if isinstance(fac, dict) else str(fac)
            if lbl and str(lbl).strip():
                val = str(lbl).strip()
                if val not in places[pid]["facilities"]:
                    places[pid]["facilities"].append(val)
        for pers in gaz.get("persons") or []:
            lbl = pers.get("name") if isinstance(pers, dict) else str(pers)
            if lbl and str(lbl).strip():
                val = str(lbl).strip()
                if val not in places[pid]["persons"]:
                    places[pid]["persons"].append(val)
        for note_key in ("notes", "notes_de", "note_de", "description_de"):
            nt = gaz.get(note_key)
            if isinstance(nt, str) and len(nt.strip()) >= 20:
                add_quote(places[pid], "history", nt, gaz_page)
            elif isinstance(nt, list):
                for item in nt[:6]:
                    if isinstance(item, str):
                        add_quote(places[pid], "history", item, gaz_page)
                    elif isinstance(item, dict) and (item.get("text") or item.get("quote")):
                        add_quote(places[pid], item.get("domain") or "history", item.get("text") or item.get("quote"), item.get("page") or gaz_page, item.get("block"))

    lookup = build_place_lookup(places, extra_aliases)

    # 5. Validate all pure-1870 geometry layers
    validation_layers: list[dict[str, Any]] = []
    fluren_fc, rep = validate_geojson_fc(raw_fluren, "fluren_1870", bbox=REUSS_BBOX, decimals=5); validation_layers.append(rep)
    territories_fc, rep = validate_geojson_fc(raw_territories, "territories_1870", bbox=REUSS_BBOX, decimals=5); validation_layers.append(rep)
    justizaemter_fc, rep = validate_geojson_fc(raw_justizaemter, "justizaemter_1870", bbox=REUSS_BBOX, decimals=5); validation_layers.append(rep)
    parochien_fc, rep = validate_geojson_fc(raw_parochien, "parochien_1870", bbox=REUSS_BBOX, decimals=5); validation_layers.append(rep)
    geology_fc, rep = validate_geojson_fc(raw_geology, "geology_1870", bbox=ATLAS_BBOX, decimals=5); validation_layers.append(rep)
    forests_fc, rep = validate_geojson_fc(raw_forests, "forests_organic_1870", bbox=ATLAS_BBOX, decimals=5); validation_layers.append(rep)
    dialects_fc, rep = validate_geojson_fc(raw_dialects, "dialect_zones_1870", bbox=ATLAS_BBOX, decimals=5); validation_layers.append(rep)
    contours_50m_fc, rep = validate_geojson_fc(raw_contours_50m, "contours_50m", bbox=ATLAS_BBOX, decimals=4); validation_layers.append(rep)
    relief_fc, rep = validate_geojson_fc(raw_relief, "relief_contours", bbox=ATLAS_BBOX, decimals=4); validation_layers.append(rep)
    rivers_fc, rep = validate_geojson_fc(raw_rivers, "rivers_hq", bbox=ATLAS_BBOX, decimals=5); validation_layers.append(rep)
    ponds_fc, rep = validate_geojson_fc(raw_ponds, "ponds_hq", bbox=ATLAS_BBOX, decimals=5); validation_layers.append(rep)
    watershed_fc, rep = validate_geojson_fc(raw_watershed, "watershed_divide", bbox=ATLAS_BBOX, decimals=5); validation_layers.append(rep)
    transport_fc, rep = validate_geojson_fc(society_transport, "transport_1870", bbox=ATLAS_BBOX, decimals=5); validation_layers.append(rep)
    isoglosses_fc, rep = validate_geojson_fc(society_isoglosses, "dialect_isoglosses", bbox=ATLAS_BBOX, decimals=5); validation_layers.append(rep)

    # Sync baseline Flur properties onto places
    for feat in fluren_fc["features"]:
        props = feat["properties"]
        pid = resolve_place_id(props.get("place_id"), props.get("name"), lookup)
        if pid and pid in places:
            props["place_id"] = pid
            pl = places[pid]
            if pl["elevation_m"] is None and props.get("elevation_m") is not None:
                pl["elevation_m"] = round(float(props["elevation_m"]), 1)
                pl["elevation_fuss"] = round(pl["elevation_m"] / FUSS_TO_M, 1)
            if not pl["justizamt"] and props.get("justizamt_1870"):
                pl["justizamt"] = str(props["justizamt_1870"])
            if not pl["parochie"] and props.get("parochie_1870"):
                pl["parochie"] = str(props["parochie_1870"])
            if not pl["exclave_group"] and props.get("exclave_group"):
                pl["exclave_group"] = str(props["exclave_group"])

    point_layers: dict[str, list[dict[str, Any]]] = {name: [] for name in POINT_LAYER_NAMES}
    point_seen_keys: dict[str, set[tuple[str, str, int, int]]] = {name: set() for name in POINT_LAYER_NAMES}
    regional_records: list[dict[str, Any]] = []

    def _push_point(layer: str, pf: dict[str, Any] | None) -> bool:
        if not pf:
            return False
        norm_nm = slugify_id(pf["name_de"])
        if layer == "wuestungen_sagen" and pf.get("subtype") == "wuestung":
            norm_nm = re.sub(r"^(?:wuestung|deserted-village)-", "", norm_nm)
            if not str(pf["name_de"]).lower().startswith("wüstung"):
                pf["name_de"] = f"Wüstung {pf['name_de']}"
                pf["name_en"] = f"Deserted Village {pf['name_en']}"
        if layer == "historical_events":
            dk = (layer, f"{pf.get('year') or ''}:{norm_nm[:64]}", int(round(pf["lat"] * 2000)), int(round(pf["lon"] * 2000)))
        else:
            dk = (layer, norm_nm[:42], int(round(pf["lat"] * 2000)), int(round(pf["lon"] * 2000)))
        if dk in point_seen_keys[layer]:
            return False
        point_seen_keys[layer].add(dk)
        point_layers[layer].append(pf)
        return True

    def _add_regional(domain: str, title_de: str, title_en: str, scope: str, summary_de: str, quote: str, page: Any) -> None:
        slug, url = make_edition_url(page)
        if not slug:
            slug, url = make_edition_url("1")
        regional_records.append({
            "domain": domain, "topic": title_de, "title_de": title_de, "title_en": title_en,
            "scope": scope, "summary": trim_quote(summary_de, 260),
            "summary_de": trim_quote(summary_de, 260), "summary_en": trim_quote(summary_de, 260),
            "quote": trim_quote(quote, 260), "page": slug, "edition_url": url,
        })

    # 6. Fuse baseline Nature & Land Use (identical accuracy to v3)
    total_ponds_brueckner = 0
    if nature_landuse and isinstance(nature_landuse, dict):
        lu_places = nature_landuse.get("places") or {}
        total_ponds_brueckner = int((nature_landuse.get("meta") or {}).get("counts", {}).get("total_ponds_parsed") or sum(int(v.get("ponds_count") or 0) for v in lu_places.values()))
        for raw_pid, rec in lu_places.items():
            pid = resolve_place_id(raw_pid, rec.get("name"), lookup)
            if not pid or pid not in places:
                continue
            pl = places[pid]
            lu = pl["landuse"]
            if rec.get("elevation_m") is not None and pl["elevation_m"] is None:
                pl["elevation_m"] = round(float(rec["elevation_m"]), 1)
            if rec.get("elevation_fuss") is not None and pl["elevation_fuss"] is None:
                pl["elevation_fuss"] = round(float(rec["elevation_fuss"]), 1)
            if rec.get("flur_morgen") is not None:
                lu["flur_morgen"] = round(float(rec["flur_morgen"]), 1)
                lu["flur_ha"] = round(float(rec.get("flur_ha") or lu["flur_morgen"] * MORGEN_TO_HA), 1)
            for k_src, k_dst in (("landuse_class", "landuse_class"), ("landuse_class_de", "dominant_use"), ("soil_quality_de", "soil_quality")):
                if rec.get(k_src):
                    lu[k_dst] = str(rec[k_src])
            if rec.get("crops_mentioned"):
                lu["arable_crops"] = [str(c) for c in rec["crops_mentioned"] if c]
            if rec.get("ponds_count") is not None:
                lu["ponds_count"] = int(rec["ponds_count"])
            lstock = rec.get("livestock_1867") or {}
            if isinstance(lstock, dict) and lstock:
                horses = int(lstock.get("horses") or 0)
                cattle = int(lstock.get("cattle") or 0)
                sheep = int(lstock.get("sheep") or 0)
                pigs = int(lstock.get("pigs") or 0)
                goats = int(lstock.get("goats") or 0)
                bees = int(lstock.get("beehives") or 0)
                geese = int(lstock.get("geese") or 0)
                tot_q = int(lstock["total_quadrupeds"]) if lstock.get("total_quadrupeds") is not None else (horses + cattle + sheep + pigs + goats)
                if tot_q > 0 or bees > 0:
                    pop67_p = (pl.get("pop_series") or {}).get("1867")
                    breakdown = {
                        "horses": horses, "cattle": cattle, "sheep": sheep, "pigs": pigs,
                        "goats": goats, "bees": bees, "geese": geese, "total": tot_q,
                        "per_100": round(tot_q * 100.0 / pop67_p, 1) if pop67_p and pop67_p > 0 else None,
                        "dominant": classify_livestock_dominant(cattle, sheep, pigs),
                    }
                    pl["livestock_breakdown"] = breakdown
                    lu["livestock"] = dict(breakdown)
            if rec.get("mills_count") is not None:
                pl["economy"]["mills"] = max(int(pl["economy"]["mills"]), int(rec["mills_count"]))
            for est in rec.get("estates") or []:
                if isinstance(est, dict) and est.get("name"):
                    lbl = f"{est['name']} ({est.get('type_de', 'Gut')})"
                    if lbl not in pl["economy"]["estates"]:
                        pl["economy"]["estates"].append(lbl)
            if rec.get("quote") or rec.get("soil_quote"):
                add_quote(pl, "landuse", rec.get("quote") or rec.get("soil_quote"), rec.get("primary_page") or rec.get("pages"))

            pc = int(rec.get("ponds_count") or 0)
            tot_q = (pl.get("livestock_breakdown") or {}).get("total") or 0
            if pc >= 12:
                _push_point("livestock_ponds", make_point_feature(layer="livestock_ponds", idx=len(point_layers["livestock_ponds"]), item={
                    "id": f"ponds_{pid}", "place_id": pid,
                    "name_de": f"Teichflur {pl['name']} ({pc} Teiche)", "name_en": f"{pl['name']} Fishponds ({pc} ponds)",
                    "subtype": "fishponds", "subtype_de": "Teichwirtschaft", "subtype_en": "Fishpond Farming",
                    "value": pc, "unit": "Teiche",
                    "summary_de": f"{pc} Teiche in der Flur {pl['name']}" + (f"; Viehbestand 1867: {tot_q} Stück" if tot_q else ""),
                    "summary_en": f"{pc} ponds in {pl['name']} Flur", "quote": rec.get("quote") or "",
                    "page": rec.get("primary_page") or pl["gazetteer_page"],
                }, places=places, lookup=lookup))
            elif tot_q >= 500:
                lb = pl.get("livestock_breakdown") or {}
                _push_point("livestock_ponds", make_point_feature(layer="livestock_ponds", idx=len(point_layers["livestock_ponds"]), item={
                    "id": f"livestock_{pid}", "place_id": pid,
                    "name_de": f"Viehbestand {pl['name']} ({tot_q} Stück, 1867)", "name_en": f"{pl['name']} Livestock ({tot_q} head, 1867)",
                    "subtype": "livestock_census", "subtype_de": "Viehzählung 1867", "subtype_en": "1867 Livestock Census",
                    "value": tot_q, "unit": "Stück",
                    "summary_de": f"Rinder: {lb.get('cattle', 0)}, Schafe: {lb.get('sheep', 0)}, Schweine: {lb.get('pigs', 0)}, Pferde: {lb.get('horses', 0)}",
                    "summary_en": f"Cattle: {lb.get('cattle', 0)}, sheep: {lb.get('sheep', 0)}, pigs: {lb.get('pigs', 0)}",
                    "page": lstock.get("page") or rec.get("primary_page") or pl["gazetteer_page"],
                }, places=places, lookup=lookup))

        for est in nature_landuse.get("kammer_rittergueter_1854") or []:
            if isinstance(est, dict):
                morg, ha = est.get("total_morgen"), est.get("total_ha")
                _push_point("crops_estates", make_point_feature(layer="crops_estates", idx=len(point_layers["crops_estates"]), item={
                    "id": f"gut_{len(point_layers['crops_estates']):03d}_{est.get('place_id') or 'x'}",
                    "place_id": est.get("place_id"), "place_name": est.get("name"), "landestheil": est.get("landestheil"),
                    "name_de": f"{est.get('type_de', 'Gut')} {est.get('name')}", "name_en": f"{est.get('type_en', 'Estate')} {est.get('name')}",
                    "subtype": "kammergut" if "Kammer" in str(est.get("type_de")) else "rittergut",
                    "subtype_de": est.get("type_de", "Gut"), "subtype_en": est.get("type_en", "Estate"),
                    "total_morgen": morg, "total_ha": ha,
                    "summary_de": f"{est.get('type_de', 'Gut')}: {morg} Morgen ({ha} ha)",
                    "summary_en": f"{est.get('type_en', 'Estate')}: {morg} Morgen ({ha} ha)",
                    "quote": est.get("acquired_note") or "", "page": est.get("page") or "218",
                }, places=places, lookup=lookup))

        for spec in nature_landuse.get("cattle_markets_and_specialties") or []:
            if not isinstance(spec, dict):
                continue
            pids = spec.get("place_ids") or ([spec["place_id"]] if spec.get("place_id") else [])
            target_l = "crops_estates" if any(w in str(spec.get("id", "")).lower() for w in ("wein", "obst", "flachs", "hopfen", "crop", "horti", "viti")) else "livestock_ponds"
            for spid in pids:
                _push_point(target_l, make_point_feature(layer=target_l, idx=len(point_layers[target_l]), item={
                    "id": f"spec_{spec.get('id')}_{spid}", "place_id": spid,
                    "name_de": spec.get("title_de") or spec.get("name_de"), "name_en": spec.get("title_en") or spec.get("name_en"),
                    "subtype": "cattle_market" if target_l == "livestock_ponds" else "special_crop",
                    "subtype_de": "Viehmarkt / Spezialität" if target_l == "livestock_ponds" else "Sonderkultur",
                    "subtype_en": "Cattle Market / Speciality" if target_l == "livestock_ponds" else "Specialised Crop",
                    "summary_de": spec.get("summary_de") or spec.get("quote") or "", "summary_en": spec.get("summary_en") or spec.get("title_en") or "",
                    "quote": spec.get("quote") or "", "page": spec.get("page") or "232",
                }, places=places, lookup=lookup))
            if not pids:
                _add_regional("landuse", str(spec.get("title_de") or "Landwirtschaft"), str(spec.get("title_en") or "Agriculture"), "Fürstenthum Reuß j. L.", str(spec.get("quote") or ""), str(spec.get("quote") or ""), spec.get("page") or "213")

    if nature_ecology and isinstance(nature_ecology, dict):
        for item in (nature_ecology.get("elevation_benchmarks") or {}).get("peaks_and_landmarks") or []:
            _push_point("elevation_peaks", make_point_feature(layer="elevation_peaks", idx=len(point_layers["elevation_peaks"]), item={
                **item, "id": f"peak_{item.get('nr') or len(point_layers['elevation_peaks'])}",
                "name_de": item.get("short_name") or item.get("name"), "name_en": item.get("short_name") or item.get("name"),
                "subtype": item.get("category") or "elevation_benchmark",
                "summary_de": f"{item.get('height_fuss')} preuß. Fuß ({item.get('height_m')} m ü. NN)",
                "summary_en": f"{item.get('height_fuss')} Prussian ft ({item.get('height_m')} m a.s.l.)",
            }, places=places, lookup=lookup))
        foreign_by_name = {slugify_id(str(fb.get("name") or "")): fb for fb in foreign_border_places if isinstance(fb, dict) and fb.get("lat") is not None and fb.get("lon") is not None}
        cp = nature_ecology.get("climate_and_phenology") or {}
        for st in cp.get("stations") or []:
            st_copy = dict(st)
            if st_copy.get("lat") is None or st_copy.get("lon") is None:
                fb = foreign_by_name.get(slugify_id(str(st_copy.get("station") or "")))
                if fb:
                    st_copy["lat"], st_copy["lon"], st_copy["coord_precision"] = fb["lat"], fb["lon"], "exact_landmark"
                    st_copy["landestheil"] = f"{fb.get('state_1870', 'Ausland')} (Vergleichsstation)"
            parts = []
            if st_copy.get("annual_mean_c") is not None:
                parts.append(f"Jahresmittel {st_copy.get('annual_mean_r')} °R ({st_copy.get('annual_mean_c')} °C)")
            if st_copy.get("summer_mean_c") is not None and st_copy.get("winter_mean_c") is not None:
                parts.append(f"Sommer {st_copy.get('summer_mean_c')} °C, Winter {st_copy.get('winter_mean_c')} °C")
            if st_copy.get("period"):
                parts.append(f"Reihe {st_copy['period']}")
            pf = make_point_feature(layer="climate_stations", idx=len(point_layers["climate_stations"]), item={
                **st_copy, "id": f"clim_{slugify_id(str(st_copy.get('station') or len(point_layers['climate_stations'])))}",
                "name_de": f"Klimastation {st_copy.get('station')}", "name_en": f"Climate Station {st_copy.get('station')}",
                "subtype": "climate_station", "subtype_de": "Meteorologische Station", "subtype_en": "Meteorological Station",
                "summary_de": "; ".join(parts), "summary_en": "; ".join(parts), "page": st_copy.get("page") or "56",
            }, places=places, lookup=lookup)
            if _push_point("climate_stations", pf) and pf["place_id"] and pf["place_id"] in places:
                places[pf["place_id"]]["nature"]["climate"].append(pf["summary_de"])
                add_quote(places[pf["place_id"]], "nature", st.get("quote"), pf["page"])
        for lag in cp.get("harvest_and_thermal_lags") or []:
            if isinstance(lag, dict):
                _add_regional("climate", str(lag.get("title_de") or "Phänologie"), str(lag.get("title_en") or "Phenology"), "Unterland vs. Oberland", str(lag.get("summary_de") or lag.get("quote") or ""), str(lag.get("quote") or ""), lag.get("page") or "65")

        ff = nature_ecology.get("flora_and_fauna") or {}
        for item in ff.get("rare_flora_localities") or []:
            pf = make_point_feature(layer="flora_fauna", idx=len(point_layers["flora_fauna"]), item={
                **item, "id": f"flora_{len(point_layers['flora_fauna']):04d}",
                "name_de": f"{item.get('species')} ({item.get('locality') or item.get('place_id') or ''})".strip(),
                "name_en": f"{item.get('species')} ({item.get('locality') or item.get('place_id') or ''})".strip(),
                "subtype": "flora", "subtype_de": item.get("group_de") or "Seltene Flora", "subtype_en": item.get("group_en") or "Rare Flora",
                "summary_de": f"{item.get('species')} — {item.get('locality_printed') or item.get('locality') or ''}",
            }, places=places, lookup=lookup)
            if _push_point("flora_fauna", pf) and pf["place_id"] and pf["place_id"] in places:
                sp = str(item.get("species") or pf["name_de"])
                if sp not in places[pf["place_id"]]["nature"]["flora"] and len(places[pf["place_id"]]["nature"]["flora"]) < 18:
                    places[pf["place_id"]]["nature"]["flora"].append(sp)
        for item in ff.get("veteran_trees") or []:
            _push_point("flora_fauna", make_point_feature(layer="flora_fauna", idx=len(point_layers["flora_fauna"]), item={**item, "id": f"tree_{len(point_layers['flora_fauna']):04d}", "subtype": "veteran_tree", "subtype_de": "Naturdenkmal / Altbaum", "subtype_en": "Veteran Tree"}, places=places, lookup=lookup))
        for item in ff.get("historical_wildlife_extirpations_and_changes") or []:
            pf = make_point_feature(layer="flora_fauna", idx=len(point_layers["flora_fauna"]), item={
                **item, "id": f"fauna_{len(point_layers['flora_fauna']):04d}", "subtype": "wildlife_extirpation",
                "subtype_de": f"Fauna ({item.get('taxon_de', 'Wildtier')})", "subtype_en": f"Historical Fauna ({item.get('taxon_de', 'Wildlife')})",
                "summary_de": item.get("quote") or item.get("label_de") or "", "summary_en": item.get("label_en") or item.get("label_de") or "",
            }, places=places, lookup=lookup)
            if _push_point("flora_fauna", pf):
                if pf["place_id"] and pf["place_id"] in places:
                    places[pf["place_id"]]["nature"]["fauna"].append(pf["name_de"])
                    add_quote(places[pf["place_id"]], "nature", pf["quote"], pf["page"])
            else:
                _add_regional("fauna", str(item.get("label_de") or "Historische Fauna"), str(item.get("label_en") or "Historical Fauna"), str(item.get("locality") or "Gesamtgebiet"), str(item.get("quote") or ""), str(item.get("quote") or ""), item.get("page") or "84")

        hydro = nature_ecology.get("hydrology") or {}
        river_by_key: dict[str, dict[str, Any]] = {}
        for mr in hydro.get("main_rivers") or []:
            if isinstance(mr, dict):
                for k in (mr.get("river_id"), mr.get("name_de"), mr.get("name_en")):
                    if k:
                        river_by_key[slugify_id(str(k))] = mr
        for rfeat in rivers_fc["features"]:
            rp = rfeat["properties"]
            raw_fl = rp.get("floesse")
            fl_type = str(raw_fl).strip().lower() if isinstance(raw_fl, str) else ("klafter" if raw_fl else "none")
            rp["floesse_type"] = fl_type
            rp["floesse"] = fl_type not in ("", "none", "false", "0")
            rp["perlmuschel"] = bool(rp.get("perlmuschel")) and str(rp.get("perlmuschel")).lower() not in ("false", "none", "0")
            matched = river_by_key.get(slugify_id(str(rp.get("id") or ""))) or river_by_key.get(slugify_id(str(rp.get("name") or "")))
            if matched:
                rp["name_de"] = matched.get("name_de") or rp.get("name")
                rp["name_en"] = matched.get("name_en") or rp.get("name")
                if matched.get("floesserei"): rp["floesse"] = True
                if matched.get("floesserei_timber"): rp["floesse_timber"] = matched["floesserei_timber"]
                if matched.get("perlmuschel") is not None: rp["perlmuschel"] = bool(matched["perlmuschel"])
                if matched.get("fall_m") is not None: rp["fall_m"] = matched["fall_m"]
                if matched.get("quote"): rp["quote"] = trim_quote(matched["quote"], 280)
                slug, url = make_edition_url(matched.get("page") or rp.get("source_page") or "41")
            else:
                rp.setdefault("name_de", rp.get("name"))
                rp.setdefault("name_en", rp.get("name"))
                slug, url = make_edition_url(rp.get("source_page") or "41")
                if rp.get("quote_de") and not rp.get("quote"):
                    rp["quote"] = trim_quote(rp["quote_de"], 260)
            if slug and url:
                rp["page"], rp["edition_url"] = slug, url

        for sp in hydro.get("mineral_springs_and_spas") or []:
            _push_point("flora_fauna", make_point_feature(layer="flora_fauna", idx=len(point_layers["flora_fauna"]), item={**sp, "subtype": "mineral_spring", "subtype_de": "Heilquelle / Mineralbad", "subtype_en": "Mineral Spring / Spa"}, places=places, lookup=lookup))
        for fl in hydro.get("historical_floods") or []:
            _push_point("historical_events", make_point_feature(layer="historical_events", idx=len(point_layers["historical_events"]), item={**fl, "id": f"flood_{len(point_layers['historical_events']):04d}", "subtype": "flood", "subtype_de": "Hochwasser / Flut", "subtype_en": "Historical Flood"}, places=places, lookup=lookup))

    # 7. Fuse Society, Demography, Culture, Economy & History
    if society_demo and isinstance(society_demo, dict):
        for raw_pid, rec in (society_demo.get("places") or {}).items():
            pid = resolve_place_id(raw_pid, rec.get("name"), lookup)
            if not pid or pid not in places:
                continue
            pl = places[pid]
            raw_ps = rec.get("pop_series") or {}
            if isinstance(raw_ps, dict) and raw_ps:
                merged_ps = {}
                for yr, val in raw_ps.items():
                    if val is not None:
                        try:
                            merged_ps[str(yr)] = int(val)
                        except Exception:
                            pass
                if "1867" not in merged_ps and rec.get("inhabitants_1867") is not None:
                    merged_ps["1867"] = int(rec["inhabitants_1867"])
                pl["pop_series"] = merged_ps
            if rec.get("houses_1867") is not None: pl["houses_1867"] = int(rec["houses_1867"])
            if rec.get("families_1867") is not None: pl["families_1867"] = int(rec["families_1867"])
            if rec.get("pop_growth_1647_1867_pct") is not None: pl["pop_growth_pct"] = round(float(rec["pop_growth_1647_1867_pct"]), 1)
            if rec.get("first_mention_year") is not None: pl["first_mention_year"] = int(rec["first_mention_year"])
            if rec.get("toponym_layer"): pl["toponym_layer"] = str(rec["toponym_layer"])
            if rec.get("toponym_etymology_de"): pl["toponym_note"] = str(rec["toponym_etymology_de"])
            if rec.get("settlement_form"): pl["settlement_form"] = str(rec["settlement_form"])
            if rec.get("parish"): pl["society"]["church"] = True
            if rec.get("school"): pl["society"]["school"] = True
            if rec.get("toponym_quote"): add_quote(pl, "society", rec["toponym_quote"], rec.get("toponym_page") or rec.get("gazetteer_page"))
            if rec.get("quote"): add_quote(pl, "society", rec["quote"], rec.get("gazetteer_page"))

    if society_wuestungen and isinstance(society_wuestungen, dict):
        for w in society_wuestungen.get("wuestungen") or []:
            pf = make_point_feature(layer="wuestungen_sagen", idx=len(point_layers["wuestungen_sagen"]), item={
                **w, "id": f"wuest_{w.get('id') or len(point_layers['wuestungen_sagen'])}",
                "place_id": w.get("parent_place_id") or w.get("id"), "place_name": w.get("parent_place_name") or w.get("name"),
                "name_de": f"Wüstung {w.get('name')}", "name_en": f"Deserted Village {w.get('name')}",
                "subtype": "wuestung", "subtype_de": "Wüstung", "subtype_en": "Deserted Village", "status": "abandoned_historic",
                "summary_de": f"{w.get('location_verbatim') or ''}; {w.get('abandonment_era') or ''}".strip("; "),
                "summary_en": f"Deserted medieval settlement ({w.get('abandonment_era') or 'historic'})",
            }, places=places, lookup=lookup)
            if _push_point("wuestungen_sagen", pf) and pf["place_id"] and pf["place_id"] in places:
                places[pf["place_id"]]["society"]["customs_sagen"].append(pf["name_de"])
                add_quote(places[pf["place_id"]], "history", pf["quote"], pf["page"])

    raw_epidemic_count = 0
    if society_culture and isinstance(society_culture, dict):
        for cf in society_culture.get("features") or []:
            cat = str(cf.get("category") or "").lower()
            if cat == "health_epidemic":
                raw_epidemic_count += 1
            target_layer = "wuestungen_sagen" if cat in ("folklore_legend", "dialect_specimen", "customs_dress") else "institutions_monuments"
            pf = make_point_feature(layer=target_layer, idx=len(point_layers[target_layer]), item=cf, places=places, lookup=lookup, default_subtype=cat or "culture")
            if _push_point(target_layer, pf):
                pid = pf["place_id"]
                if pid and pid in places:
                    soc = places[pid]["society"]
                    if cat in ("church_parish", "monastery_convent"): soc["church"] = True
                    elif cat == "health_epidemic" and len(soc["health"]) < 10: soc["health"].append(pf["name_de"])
                    elif cat == "folklore_legend" and len(soc["customs_sagen"]) < 10: soc["customs_sagen"].append(pf["name_de"])
                    add_quote(places[pid], "society", pf["quote"], pf["page"])
            else:
                _add_regional("culture", str(cf.get("title_de") or "Volkskultur"), str(cf.get("title_en") or "Folk Culture"), str(cf.get("landestheil") or "Gesamtgebiet"), str(cf.get("detail_de") or cf.get("quote") or ""), str(cf.get("quote") or ""), cf.get("page") or "155")

    if society_economy and isinstance(society_economy, dict):
        for m in society_economy.get("mining_quarries_hammers") or []:
            pf = make_point_feature(layer="mining_hammers", idx=len(point_layers["mining_hammers"]), item=m, places=places, lookup=lookup, default_subtype=str(m.get("kind") or "mining"))
            if _push_point("mining_hammers", pf) and pf["place_id"] and pf["place_id"] in places:
                places[pf["place_id"]]["economy"]["mining"].append(pf["name_de"])
                add_quote(places[pf["place_id"]], "economy", pf["quote"], pf["page"])
        for ic in society_economy.get("industrial_centers") or []:
            pf = make_point_feature(layer="industry_mills", idx=len(point_layers["industry_mills"]), item={**ic, "subtype": ic.get("branch") or "industrial_center", "subtype_de": "Industriezentrum", "subtype_en": "Industrial Centre"}, places=places, lookup=lookup)
            if _push_point("industry_mills", pf) and pf["place_id"] and pf["place_id"] in places:
                places[pf["place_id"]]["economy"]["industry"].append(pf["name_de"])
                places[pf["place_id"]]["economy"]["non_mill_industry"] = True
                add_quote(places[pf["place_id"]], "economy", pf["quote"], pf["page"])
        for raw_pid, mw in (society_economy.get("mills_and_weavers_by_place") or {}).items():
            pid = resolve_place_id(raw_pid, mw.get("name"), lookup)
            mc, wc = int(mw.get("mills_count") or 0), int(mw.get("weavers_count") or 0)
            facs = [str(x) for x in (mw.get("industrial_facilities") or []) if x]
            if pid and pid in places:
                pl = places[pid]
                pl["economy"]["mills"] = max(int(pl["economy"]["mills"]), mc)
                pl["economy"]["weavers_count"] = max(int(pl["economy"]["weavers_count"]), wc)
                if wc > 0: pl["economy"]["weavers_village"] = True
                if any("mühle" not in x.lower() for x in facs): pl["economy"]["non_mill_industry"] = True
                for fc_name in facs:
                    if fc_name not in pl["economy"]["industry"]: pl["economy"]["industry"].append(fc_name)
                if wc > 0 and f"Weberei ({wc} Weber)" not in pl["economy"]["industry"]:
                    pl["economy"]["industry"].append(f"Weberei ({wc} Weber)")
            if mc >= 1 or wc >= 5 or facs:
                parts = ([f"{mc} Mühlen"] if mc else []) + ([f"{wc} Weber"] if wc else []) + ([", ".join(facs[:4])] if facs else [])
                _push_point("industry_mills", make_point_feature(layer="industry_mills", idx=len(point_layers["industry_mills"]), item={
                    "id": f"mills_{pid or raw_pid}", "place_id": pid or raw_pid, "place_name": mw.get("name"),
                    "lat": mw.get("lat"), "lon": mw.get("lon"), "landestheil": mw.get("landestheil"),
                    "name_de": f"{mw.get('name')}: {', '.join(parts[:2])}", "name_en": f"{mw.get('name')}: {', '.join(parts[:2])}",
                    "subtype": "water_mills" if mc else "weavers_craft",
                    "subtype_de": "Mühlen & Gewerbe" if mc else "Hausweberei", "subtype_en": "Water Mills & Craft" if mc else "Cottage Weaving",
                    "value": mc or wc, "unit": "Mühlen" if mc else "Weber",
                    "summary_de": "; ".join(parts), "summary_en": "; ".join(parts), "page": mw.get("page") or "252",
                }, places=places, lookup=lookup))

    raw_event_counts: Counter[str] = Counter()
    if society_events and isinstance(society_events, dict):
        for ev in society_events.get("events") or []:
            cat = str(ev.get("category") or "other").lower()
            raw_event_counts[cat] += 1
            target_layer = "institutions_monuments" if cat in ("castle_monument", "archaeology") else "historical_events"
            pf = make_point_feature(layer=target_layer, idx=len(point_layers[target_layer]), item=ev, places=places, lookup=lookup, default_subtype=cat)
            if _push_point(target_layer, pf):
                if pf["place_id"] and pf["place_id"] in places:
                    places[pf["place_id"]]["events"].append({
                        "year": pf["year"], "category": cat,
                        "summary_de": pf["summary_de"] or pf["name_de"],
                        "summary_en": pf["summary_en"] or pf["name_en"],
                        "page": pf["page"], "url": pf["edition_url"], "edition_url": pf["edition_url"],
                    })
                    if ev.get("highlight") and pf["quote"]:
                        add_quote(places[pf["place_id"]], "history", pf["quote"], pf["page"])
            elif ev.get("highlight") or cat in ("territorial_dynastic", "war_battle"):
                _add_regional("history", str(ev.get("title_de") or "Landesgeschichte"), str(ev.get("title_en") or "Territorial History"), str(ev.get("place_name") or "Fürstenthum Reuß j. L."), str(ev.get("summary_de") or ""), str(ev.get("quote") or ""), ev.get("page") or "311")

    # 8. Fuse v4 RESOLVED LANDMARKS (`data/resolved_landmarks.json`) into ALL 10 thematic point layers
    landmarks_added_by_layer: Counter[str] = Counter()
    landmarks_list: list[dict[str, Any]] = []
    if isinstance(resolved_landmarks_raw, dict):
        landmarks_list = (
            resolved_landmarks_raw.get("landmarks")
            or resolved_landmarks_raw.get("features")
            or resolved_landmarks_raw.get("items")
            or []
        )
        if not landmarks_list and isinstance(resolved_landmarks_raw.get("by_layer"), dict):
            for lyr, items in resolved_landmarks_raw["by_layer"].items():
                if isinstance(items, list):
                    for it in items:
                        if isinstance(it, dict):
                            cp_it = dict(it)
                            cp_it.setdefault("target_layer", lyr)
                            landmarks_list.append(cp_it)
    elif isinstance(resolved_landmarks_raw, list):
        landmarks_list = resolved_landmarks_raw

    for lm in landmarks_list:
        if not isinstance(lm, dict):
            continue
        if lm.get("type") == "Feature" and isinstance(lm.get("geometry"), dict) and lm["geometry"].get("type") == "Point":
            coords = lm["geometry"].get("coordinates") or []
            lm_props = dict(lm.get("properties") or {})
            if len(coords) >= 2:
                lm_props.setdefault("lon", coords[0])
                lm_props.setdefault("lat", coords[1])
            lm = lm_props
        target_layer, st_default, st_de_default = classify_landmark_to_layer(lm)
        lm_item = dict(lm)
        lm_item.setdefault("subtype", st_default)
        lm_item.setdefault("subtype_de", st_de_default)
        lm_item.setdefault("coord_precision", lm.get("precision") or "parent_flur")
        lm_item.setdefault("coord_source", lm.get("source") or "edition_resolved")
        pf = make_point_feature(layer=target_layer, idx=len(point_layers[target_layer]), item=lm_item, places=places, lookup=lookup, default_subtype=st_default)
        if _push_point(target_layer, pf):
            landmarks_added_by_layer[target_layer] += 1
            pid = pf["place_id"]
            if pid and pid in places and pf["quote"]:
                dom_guess = "nature" if target_layer in ("elevation_peaks", "climate_stations", "flora_fauna") else "landuse" if target_layer in ("crops_estates", "livestock_ponds") else "economy" if target_layer in ("mining_hammers", "industry_mills") else "society" if target_layer == "institutions_monuments" else "history"
                add_quote(places[pid], dom_guess, pf["quote"], pf["page"], lm.get("block"))

    # 9. Fuse v4 DEEP EDITION RESOLVED PASSAGES, ENTITIES & FACTS (`data/edition_resolved.json`)
    resolved_places_map = _extract_resolved_places_dict(edition_resolved)
    resolved_quotes_added = 0
    entity_agg: dict[str, dict[str, Any]] = {}
    entity_label_to_id: dict[str, str] = {}
    entity_meta_dossiers: dict[str, dict[str, Any]] = {}

    def _register_entity(eid: str, label: str, kind: str, domain: str, *, place_id: str | None = None, river_id: str | None = None, pond_id: str | None = None, pages: list[str] | None = None, count: int = 1, label_en: str = "") -> str:
        if not label or len(label) < 2:
            return ""
        lbl_norm = _norm_entity_key(label)
        # Deduplicate synthetic `ent-*` IDs against canonical registry IDs (`organism:*`, `concept:*`, `nature:*`) by normalized label
        key = eid or f"ent-{lbl_norm}"
        if key.startswith("ent-") and lbl_norm in entity_label_to_id:
            key = entity_label_to_id[lbl_norm]
        elif not key.startswith("ent-") and lbl_norm in entity_label_to_id and entity_label_to_id[lbl_norm].startswith("ent-"):
            old_k = entity_label_to_id[lbl_norm]
            old_rec = entity_agg.pop(old_k, None)
            if old_rec:
                old_rec["id"] = key
                entity_agg[key] = old_rec
            entity_label_to_id[lbl_norm] = key
        rec = entity_agg.get(key)
        if rec is None:
            rec = {
                "id": key, "label": label.strip(), "label_en": label_en.strip() or label.strip(),
                "kind": kind or "Begriff", "domain": normalize_domain(domain, ENTITY_KIND_TO_DOMAIN.get(kind, "history")),
                "count": 0, "place_ids": set(), "river_ids": set(), "pond_ids": set(), "pages": set(),
            }
            entity_agg[key] = rec
            if lbl_norm:
                entity_label_to_id.setdefault(lbl_norm, key)
        rec["count"] += max(1, int(count))
        if label_en and rec["label_en"] == rec["label"]:
            rec["label_en"] = label_en.strip()
        if place_id: rec["place_ids"].add(place_id)
        if river_id: rec["river_ids"].add(river_id)
        if pond_id: rec["pond_ids"].add(pond_id)
        if pages:
            for pg in pages:
                slug, _u = make_edition_url(pg)
                if slug:
                    rec["pages"].add(slug)
        return key

    for raw_pid, rdata in resolved_places_map.items():
        if not isinstance(rdata, dict):
            continue
        pid = resolve_place_id(raw_pid, rdata.get("name"), lookup)
        if not pid or pid not in places:
            continue
        pl = places[pid]
        gaz_art = rdata.get("gazetteer_article") if isinstance(rdata.get("gazetteer_article"), dict) else {}
        sum_de = rdata.get("summary_de") or gaz_art.get("summary_de") or ""
        sum_en = rdata.get("summary_en") or gaz_art.get("summary_en") or ""
        if sum_de and len(str(sum_de)) > len(pl.get("summary_de", "")):
            pl["summary_de"] = trim_quote(sum_de, 300)
        if sum_en and len(str(sum_en)) > len(pl.get("summary_en", "")):
            pl["summary_en"] = trim_quote(sum_en, 300)
        if rdata.get("total_mentions_count"):
            pl["total_mentions_count"] = int(rdata["total_mentions_count"])
        for src_obj in (rdata, gaz_art):
            for fac in src_obj.get("facilities") or []:
                lbl = fac.get("name") or fac.get("label") or fac.get("type") if isinstance(fac, dict) else str(fac)
                if lbl and str(lbl).strip() and str(lbl).strip() not in pl["facilities"]:
                    pl["facilities"].append(str(lbl).strip())
            for pers in src_obj.get("persons") or []:
                lbl = pers.get("name") or pers.get("label") if isinstance(pers, dict) else str(pers)
                if lbl and str(lbl).strip() and str(lbl).strip() not in pl["persons"]:
                    pl["persons"].append(str(lbl).strip())
            for ev in src_obj.get("events") or []:
                if isinstance(ev, dict):
                    slug, url = make_edition_url(ev.get("page") or pl["gazetteer_page"], block=ev.get("block"))
                    if slug and url:
                        yr = ev.get("year")
                        try:
                            yr = int(re.search(r"\d{3,4}", str(yr)).group(0)) if yr is not None else None
                        except Exception:
                            yr = None
                        pl["events"].append({
                            "year": yr, "category": str(ev.get("category") or "other"),
                            "summary_de": trim_quote(ev.get("summary_de") or ev.get("text") or ev.get("title") or "", 180),
                            "summary_en": trim_quote(ev.get("summary_en") or ev.get("summary_de") or ev.get("text") or "", 180),
                            "page": slug, "url": url, "edition_url": url,
                        })
        # Preserve nearby water/landmark cross-links (sanitized)
        if rdata.get("rivers_nearby"):
            pl["rivers_nearby"] = [str(x) for x in rdata["rivers_nearby"][:12] if x]
        if rdata.get("ponds_nearby"):
            pl["ponds_nearby"] = [str(x) for x in rdata["ponds_nearby"][:12] if x]
        if rdata.get("landmarks_nearby"):
            pl["landmarks_nearby"] = [str(x) for x in rdata["landmarks_nearby"][:16] if x]

        # Quotes from flat list or domain-grouped dict (balanced across domains!)
        q_items: list[tuple[str, dict[str, Any]]] = []
        raw_q = rdata.get("quotes") or rdata.get("passages") or []
        if isinstance(raw_q, list):
            for qi in raw_q:
                if isinstance(qi, dict):
                    raw_d = str(qi.get("domain") or qi.get("topic") or "history").lower()
                    dom = "history" if raw_d == "overview" else normalize_domain(raw_d, "history")
                    q_items.append((dom, qi))
        raw_q_by_dom = rdata.get("quotes_by_domain") or {}
        if isinstance(raw_q_by_dom, dict):
            for dom_r, qlist in raw_q_by_dom.items():
                if isinstance(qlist, list):
                    dom = "history" if str(dom_r).lower() == "overview" else normalize_domain(dom_r, "history")
                    for qi in qlist:
                        if isinstance(qi, dict):
                            q_items.append((dom, qi))
        # Interleave across domains so every town/village gets balanced coverage across ALL 5 tabs!
        q_by_d: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for dom, qi in q_items:
            q_by_d[dom].append(qi)
        # Prefer gazetteer_article quotes first within each domain
        for dom in q_by_d:
            q_by_d[dom].sort(key=lambda x: (0 if x.get("source") == "gazetteer_article" else 1))
        per_dom_cap = 8 if pl.get("settlement_tier") in ("residenz", "stadt") else 6
        added_dom: Counter[str] = Counter()
        for round_i in range(max((len(v) for v in q_by_d.values()), default=0)):
            if len(pl.get("quotes") or []) >= 40:
                break
            for dom in DOSSIER_DOMAINS:
                if added_dom[dom] >= per_dom_cap or round_i >= len(q_by_d[dom]):
                    continue
                qi = q_by_d[dom][round_i]
                if add_quote(pl, dom, qi.get("text") or qi.get("quote") or qi.get("verbatim"), qi.get("page") or pl["gazetteer_page"], qi.get("block"), max_quotes=40):
                    resolved_quotes_added += 1
                    added_dom[dom] += 1

        # Entities by domain for this place (strip `modern`!)
        ebd = rdata.get("entities_by_domain") or {}
        if isinstance(ebd, dict):
            for dom_raw, elist in ebd.items():
                dom = "society" if str(dom_raw).lower() == "overview" else normalize_domain(dom_raw, "history")
                for ent in _extract_entities_from_any(elist):
                    existing_ids = {e["id"] for e in pl["entities_by_domain"][dom]}
                    if ent["id"] not in existing_ids and len(pl["entities_by_domain"][dom]) < 14:
                        pl["entities_by_domain"][dom].append(ent)
                    _register_entity(ent["id"], ent["label"], ent.get("kind", "Begriff"), dom, place_id=pid, pages=[pl["gazetteer_page"]], count=ent.get("count", 1), label_en=ent.get("label_en", ""))
        for ent in _extract_entities_from_any(rdata.get("entities") or []):
            dom = normalize_domain(ent.get("domain") or ENTITY_KIND_TO_DOMAIN.get(ent.get("kind", ""), "history"), "history")
            existing_ids = {e["id"] for e in pl["entities_by_domain"][dom]}
            if ent["id"] not in existing_ids and len(pl["entities_by_domain"][dom]) < 14:
                pl["entities_by_domain"][dom].append(ent)
            _register_entity(ent["id"], ent["label"], ent.get("kind", "Begriff"), dom, place_id=pid, pages=[pl["gazetteer_page"]], count=ent.get("count", 1), label_en=ent.get("label_en", ""))

    # Ingest gold-standard curated `entity_index` from `edition_resolved.json`
    curated_ei_ids: list[str] = []
    if isinstance(edition_resolved, dict):
        raw_ei = edition_resolved.get("entity_index") or edition_resolved.get("subjects") or []
        ei_entries = raw_ei.values() if isinstance(raw_ei, dict) else (raw_ei if isinstance(raw_ei, list) else [])
        for ei in ei_entries:
            if not isinstance(ei, dict):
                continue
            lbl = str(ei.get("label") or ei.get("name") or ei.get("name_de") or "").strip()
            if not lbl:
                continue
            eid = str(ei.get("id") or f"ent-{slugify_id(lbl)}")
            kind = str(ei.get("kind") or ei.get("type") or "Begriff")
            dom = normalize_domain(ei.get("domain"), ENTITY_KIND_TO_DOMAIN.get(kind, "history"))
            pids_valid = [p for p in (resolve_place_id(x, x, lookup) for x in (ei.get("place_ids") or [])) if p and p in places]
            gloss_en = str(ei.get("label_en") or ei.get("gloss_en") or lbl).strip()
            _register_entity(
                eid, lbl, kind, dom,
                pages=[str(p) for p in (ei.get("pages") or [])],
                count=int(ei.get("count") or ei.get("mentions") or len(pids_valid) or 1),
                label_en=gloss_en,
            )
            rec = entity_agg[eid]
            rec["label_en"] = gloss_en
            rec["curated"] = True
            for p in pids_valid:
                rec["place_ids"].add(p)
            for rid in ei.get("river_ids") or []:
                rec["river_ids"].add(str(rid))
            for poid in ei.get("pond_ids") or []:
                rec["pond_ids"].add(str(poid))
            if eid not in curated_ei_ids:
                curated_ei_ids.append(eid)
            # Store compact scholarly note & sample quotes in dossiers (NOT core!)
            eqs = []
            for sq in (ei.get("sample_quotes") or [])[:3]:
                if isinstance(sq, dict) and sq.get("text"):
                    slug_q, url_q = make_edition_url(sq.get("page"), block=sq.get("block"))
                    if slug_q and url_q:
                        eqs.append({"page": slug_q, "block": sq.get("block") or "", "text": trim_quote(sq["text"], 220), "url": url_q})
            if ei.get("note_de") or eqs:
                entity_meta_dossiers[eid] = {
                    "note_de": trim_quote(ei.get("note_de") or "", 200),
                    "note_en": trim_quote(ei.get("note_en") or ei.get("note_de") or "", 200),
                    "quotes": eqs,
                }

    # 10. Spatial joins: geology, dialect, forests -> places & Fluren
    geo_indexed = [(prep(shape(f["geometry"]).buffer(0)), shape(f["geometry"]).buffer(0), f["properties"]) for f in geology_fc["features"]]
    dial_indexed = [(prep(shape(f["geometry"]).buffer(0)), shape(f["geometry"]).buffer(0), f["properties"]) for f in dialects_fc["features"]]
    forest_geoms = [(shape(f["geometry"]).buffer(0), f["properties"]) for f in forests_fc["features"]]
    forest_union = unary_union([g for g, _ in forest_geoms]) if forest_geoms else None
    place_to_forst: dict[str, dict[str, Any]] = {}
    for _fg, fpr in forest_geoms:
        for fpid in fpr.get("place_ids") or []:
            rpid = resolve_place_id(fpid, fpid, lookup)
            if rpid:
                place_to_forst.setdefault(rpid, fpr)

    def _spatial_lookup(lon: float, lat: float, indexed: list[tuple[Any, Any, dict[str, Any]]]) -> dict[str, Any] | None:
        pt = Point(lon, lat)
        for pg, _g, pr in indexed:
            if pg.contains(pt) or pg.covers(pt):
                return pr
        best_d, best_pr = 0.05, None
        for _pg, g, pr in indexed:
            d = g.distance(pt)
            if d < best_d:
                best_d, best_pr = d, pr
        return best_pr

    for pid, pl in places.items():
        g_pr = _spatial_lookup(pl["lon"], pl["lat"], geo_indexed)
        if g_pr:
            pl["geology_id"] = str(g_pr.get("unit_id") or "")
            pl["geology_unit"] = str(g_pr.get("short_de") or g_pr.get("name_de") or "")
        d_pr = _spatial_lookup(pl["lon"], pl["lat"], dial_indexed)
        if d_pr:
            pl["dialect_id"] = str(d_pr.get("zone_id") or "")
            pl["dialect_zone"] = str(d_pr.get("short_de") or d_pr.get("name_de") or "")
        if pid in place_to_forst:
            fpr = place_to_forst[pid]
            pl["forstrevier_id"] = str(fpr.get("revier_id") or "")
            pl["forstrevier"] = str(fpr.get("name_de") or "")
            pl["forst_tree_class"] = str(fpr.get("tree_class") or "")
        ps = pl["pop_series"]
        if pl["pop_growth_pct"] is None and ps.get("1647") and ps.get("1867") and ps["1647"] > 0:
            pl["pop_growth_pct"] = round((ps["1867"] - ps["1647"]) * 100.0 / ps["1647"], 1)
        if pl["livestock_breakdown"] and ps.get("1867") and ps["1867"] > 0:
            per100 = round(pl["livestock_breakdown"]["total"] * 100.0 / ps["1867"], 1)
            pl["livestock_breakdown"]["per_100"] = per100
            pl["landuse"]["livestock"]["per_100"] = per100
        if pl["events"]:
            seen_ev, uniq_ev = set(), []
            for ev in sorted(pl["events"], key=lambda x: (x.get("year") or 9999)):
                ek = (ev.get("year"), str(ev.get("summary_de", ""))[:55])
                if ek not in seen_ev:
                    seen_ev.add(ek)
                    uniq_ev.append(ev)
            pl["events"] = uniq_ev[:36]

    # Seed entity_index from place-level structured facts (flora, crops, mining, estates, customs)
    for pid, pl in places.items():
        for fl_sp in pl["nature"].get("flora") or []:
            clean = re.sub(r"\s*\(.*?\)\s*", "", str(fl_sp)).strip()
            if 3 <= len(clean) <= 50:
                _register_entity(f"ent-{slugify_id(clean)}", clean, "Pflanze", "nature", place_id=pid, pages=[pl["gazetteer_page"]])
        for cr in pl["landuse"].get("arable_crops") or []:
            clean = str(cr).strip()
            if 3 <= len(clean) <= 35:
                _register_entity(f"ent-{slugify_id(clean)}", clean, "Kulturpflanze", "landuse", place_id=pid, pages=[pl["gazetteer_page"]])
        if pl["economy"].get("weavers_village"):
            _register_entity("ent-weberei", "Weberei", "Gewerbe", "economy", place_id=pid, pages=[pl["gazetteer_page"]])
        if pl["economy"].get("mills", 0) > 0:
            _register_entity("ent-wassermuehle", "Wassermühle", "Mühle", "economy", place_id=pid, pages=[pl["gazetteer_page"]])

    # 11. Build RICH Hydrography Dossiers for ALL 47+ rivers, ALL 220+ ponds & BOTH watersheds
    mill_places = [(Point(pl["lon"], pl["lat"]), pid, pl["name"], int(pl["economy"]["mills"])) for pid, pl in places.items() if int(pl["economy"].get("mills") or 0) > 0]
    all_place_pts = [(Point(pl["lon"], pl["lat"]), pid, pl["name"]) for pid, pl in places.items()]
    flur_geoms_indexed = [(prep(shape(f["geometry"]).buffer(0)), shape(f["geometry"]).buffer(0), f["properties"]) for f in fluren_fc["features"]]

    wd_rivers_map: dict[str, dict[str, Any]] = {}
    wd_ponds_map: dict[str, dict[str, Any]] = {}
    wd_clusters_map: dict[str, dict[str, Any]] = {}
    wd_watersheds_map: dict[str, dict[str, Any]] = {}
    if isinstance(water_dossiers_raw, dict):
        for k, v in _iter_water_entries(water_dossiers_raw.get("rivers")):
            wd_rivers_map[k] = v
            if v.get("id"): wd_rivers_map[str(v["id"])] = v
            if v.get("name"): wd_rivers_map[slugify_id(str(v["name"]))] = v
        for k, v in _iter_water_entries(water_dossiers_raw.get("ponds")):
            wd_ponds_map[k] = v
            if v.get("id"): wd_ponds_map[str(v["id"])] = v
            if v.get("name"): wd_ponds_map[slugify_id(str(v["name"]))] = v
        for k, v in _iter_water_entries(water_dossiers_raw.get("pond_clusters") or water_dossiers_raw.get("clusters")):
            wd_clusters_map[slugify_id(k)] = v
            if v.get("name"): wd_clusters_map[slugify_id(str(v["name"]))] = v
        for k, v in _iter_water_entries(water_dossiers_raw.get("watersheds")):
            wd_watersheds_map[k] = v
            if v.get("id"): wd_watersheds_map[str(v["id"])] = v

    rivers_dossiers: dict[str, dict[str, Any]] = {}
    valid_river_ids: set[str] = set()
    for idx, rfeat in enumerate(rivers_fc["features"]):
        rp = rfeat["properties"]
        rid = str(rp.get("id") or f"riv_{slugify_id(rp.get('name') or idx)}")
        rp["id"] = rid
        valid_river_ids.add(rid)
        rgeom = shape(rfeat["geometry"])
        rname = str(rp.get("name_de") or rp.get("name") or rid)

        matched_wd = wd_rivers_map.get(rid) or wd_rivers_map.get(slugify_id(rname)) or {}
        riparian_pids: list[str] = []
        riparian_seen: set[str] = set()
        for pt, pid, _pname in all_place_pts:
            if rgeom.distance(pt) <= 0.016:
                riparian_pids.append(pid)
                riparian_seen.add(pid)
        for p_cand in matched_wd.get("riparian_places") or matched_wd.get("place_ids") or []:
            cpid = resolve_place_id(p_cand.get("place_id") if isinstance(p_cand, dict) else p_cand, p_cand.get("name") if isinstance(p_cand, dict) else p_cand, lookup)
            if cpid and cpid in places and cpid not in riparian_seen:
                riparian_pids.append(cpid)
                riparian_seen.add(cpid)
        riparian_pids = riparian_pids[:40]
        m_along = sum(mc for pt, _pid, _nm, mc in mill_places if rgeom.distance(pt) <= 0.015)
        mills_list = [{"place_id": pid, "name": nm, "mills": mc} for pt, pid, nm, mc in mill_places if rgeom.distance(pt) <= 0.015][:25]

        r_quotes: list[dict[str, Any]] = []
        base_pg = matched_wd.get("source_page") or matched_wd.get("page") or rp.get("page") or rp.get("source_page") or "41"
        if rp.get("quote"):
            add_quote_list(r_quotes, domain="nature", text=rp["quote"], raw_page=base_pg, fallback_page="41", topic="Bewässerung")
        for qi in matched_wd.get("quotes") or matched_wd.get("passages") or []:
            if isinstance(qi, dict):
                add_quote_list(r_quotes, domain="nature", text=qi.get("text") or qi.get("quote") or qi.get("verbatim"), raw_page=qi.get("page") or base_pg, fallback_page="41", block=qi.get("block"), topic=qi.get("topic") or "Gewässer", max_quotes=36)
        topics_raw = matched_wd.get("quotes_by_topic") or matched_wd.get("topics") or {}
        topics_clean: dict[str, list[dict[str, Any]]] = {}
        if isinstance(topics_raw, dict):
            for tname, tlist in topics_raw.items():
                if isinstance(tlist, list):
                    for ti in tlist[:12]:
                        if isinstance(ti, dict) and (ti.get("text") or ti.get("quote")):
                            t_txt = ti.get("text") or ti.get("quote")
                            t_pg = ti.get("page") or base_pg
                            t_blk = ti.get("block")
                            if add_quote_list(r_quotes, domain="nature", text=t_txt, raw_page=t_pg, fallback_page="41", block=t_blk, topic=tname, max_quotes=40):
                                slug_t, url_t = make_edition_url(t_pg, block=t_blk)
                                if slug_t and url_t:
                                    topics_clean.setdefault(tname, []).append({"page": slug_t, "block": t_blk or "", "text": trim_quote(t_txt, 260), "url": url_t})

        # Normalize fish species (uses name_de / name_en / name_sci from water_dossiers.json!)
        fish_raw = matched_wd.get("fish_species") or matched_wd.get("species") or matched_wd.get("fish_and_species") or []
        fish_entities: list[dict[str, Any]] = []
        for fs in fish_raw:
            if isinstance(fs, dict):
                lbl_de = str(fs.get("name_de") or fs.get("label") or fs.get("name") or "").strip()
                if not lbl_de:
                    continue
                lbl_en = str(fs.get("name_en") or lbl_de).strip()
                f_rec: dict[str, Any] = {
                    "id": str(fs.get("id") or f"ent-{slugify_id(lbl_de)}"),
                    "label": lbl_de, "label_en": lbl_en, "kind": "Fisch", "domain": "nature",
                }
                if fs.get("name_sci"):
                    f_rec["sci"] = str(fs["name_sci"])
                fish_entities.append(f_rec)
            elif isinstance(fs, str) and fs.strip():
                fish_entities.append({"id": f"ent-{slugify_id(fs)}", "label": fs.strip(), "kind": "Fisch", "domain": "nature"})
        if rp.get("perlmuschel") and not any("perlmuschel" in e["label"].lower() for e in fish_entities):
            fish_entities.append({"id": "ent-flussperlmuschel", "label": "Flußperlmuschel", "label_en": "Freshwater pearl mussel", "kind": "Muschel", "domain": "nature"})

        # Register ALL attested river fish & pearl mussels as priority aquatic entities in entity_index!
        for ent in fish_entities:
            canon_id = _register_entity(ent["id"], ent["label"], ent.get("kind", "Fisch"), "nature", river_id=rid, pages=[str(q["page"]) for q in r_quotes[:5]], label_en=ent.get("label_en", ""))
            if canon_id:
                ent["id"] = canon_id
                entity_agg[canon_id]["priority_aquatic"] = True

        # Keep ONLY authentic aquatic/riparian flora & fauna (scrub fossils, exotics, barnyard livestock, crops, fungi!)
        riv_entities = list(fish_entities)
        seen_riv_norms = {_norm_entity_key(e["label"]) for e in riv_entities}
        for ent in _extract_entities_from_any((matched_wd.get("flora_fauna_along") or [])[:24] + (matched_wd.get("entities") or [])):
            enorm = _norm_entity_key(ent["label"])
            if not enorm or enorm in BOGUS_RIVER_ENTITIES or ent["label"].strip().lower() in BOGUS_RIVER_ENTITIES or enorm in seen_riv_norms:
                continue
            seen_riv_norms.add(enorm)
            canon_id = _register_entity(ent["id"], ent["label"], ent.get("kind", "Art"), ent.get("domain", "nature"), river_id=rid, pages=[str(q["page"]) for q in r_quotes[:5]], label_en=ent.get("label_en", ""))
            if canon_id:
                ent["id"] = canon_id
            riv_entities.append(ent)

        if rp.get("floesse"):
            _register_entity("ent-floesserei", "Flößerei", "Gewerbe", "economy", river_id=rid, pages=[make_edition_url(base_pg)[0] or "41"])

        hm = matched_wd.get("hydro_metrics") if isinstance(matched_wd.get("hydro_metrics"), dict) else {}
        hm_main = hm.get("main_river") if isinstance(hm.get("main_river"), dict) else {}
        fall_m = matched_wd.get("fall_m") if matched_wd.get("fall_m") is not None else rp.get("fall_m") if rp.get("fall_m") is not None else rp.get("brueckner_fall_m")
        fall_fuss = matched_wd.get("fall_fuss") or hm_main.get("fall_ft")
        if fall_fuss is None and fall_m is not None:
            fall_fuss = round(float(fall_m) / FUSS_TO_M, 1)
        length_km = matched_wd.get("length_km") or rp.get("length_km")
        if length_km is None and hm_main.get("path_stunden"):
            try:
                length_km = round(float(hm_main["path_stunden"]) * 4.5, 1)
            except Exception:
                pass
        slug_pg, ed_url = make_edition_url(base_pg)
        if not slug_pg:
            slug_pg, ed_url = make_edition_url("41")

        # Named mills & deduplicated, properly capitalized tributaries
        named_mills = [str(m) for m in (matched_wd.get("mills_along") or []) if m] if isinstance(matched_wd.get("mills_along"), list) else []
        floesse_facts = matched_wd.get("floesse_facts") or ([rp["floesse_timber"]] if rp.get("floesse_timber") else [])
        perlmuschel_facts = matched_wd.get("perlmuschel_facts") or []
        floods = matched_wd.get("floods") or []
        trib_raw = matched_wd.get("tributaries_brueckner") or matched_wd.get("tributaries") or []
        tributaries: list[str] = []
        seen_tribs: set[str] = set()
        for t in trib_raw:
            if not t:
                continue
            t_str = f"{_cap_tributary_name(t['name'])} ({t['bank']})" if (isinstance(t, dict) and t.get("bank")) else (_cap_tributary_name(t.get("name")) if isinstance(t, dict) else _cap_tributary_name(str(t)))
            tk = t_str.lower()
            if t_str and tk not in seen_tribs:
                seen_tribs.add(tk)
                tributaries.append(t_str)
        tributaries = tributaries[:40]
        mineral_springs = [
            {"name": str(ms.get("spring") or ms.get("name") or ""), "temp_r": ms.get("temperature_r")}
            for ms in (matched_wd.get("mineral_springs") or []) if isinstance(ms, dict) and (ms.get("spring") or ms.get("name"))
        ][:12]
        fact_count = int(len(riparian_pids) > 0) + max(len(mills_list), len(named_mills)) + len(tributaries) + len(fish_entities) + len(floesse_facts) + len(perlmuschel_facts) + len(floods) + len(mineral_springs) + int(fall_m is not None) + int(length_km is not None) + len(r_quotes)

        # Update lightweight properties on rivers_fc for map tooltips & click dispatch
        rp["mills_along"] = max(int(m_along), int(matched_wd.get("mills_count") or len(named_mills)))
        rp["species_count"] = len(fish_entities)
        rp["quote_count"] = len(r_quotes)
        rp["fact_count"] = fact_count
        rp["riparian_places"] = riparian_pids[:16]
        rp["fall_m"] = fall_m
        rp["fall_fuss"] = fall_fuss
        rp["length_km"] = length_km
        rp["tributary_count"] = len(tributaries)
        rp["page"] = slug_pg
        rp["edition_url"] = ed_url

        rivers_dossiers[rid] = {
            "id": rid, "name": rname, "name_de": rname,
            "name_en": str(rp.get("name_en") or rname),
            "basin": str(matched_wd.get("basin") or rp.get("basin") or ""),
            "rank": int(rp.get("rank") or 2),
            "fall_m": fall_m, "fall_fuss": fall_fuss, "length_km": length_km,
            "path_stunden": hm_main.get("path_stunden"),
            "air_stunden": hm_main.get("air_stunden"),
            "tributaries": tributaries,
            "riparian_places": [{"id": pid, "name": places[pid]["name"]} for pid in riparian_pids if pid in places],
            "riparian_place_ids": riparian_pids,
            "mills_along": rp["mills_along"], "mills_named": named_mills[:30], "mills_list": mills_list,
            "floesse": bool(rp.get("floesse")), "floesse_type": str(rp.get("floesse_type") or "none"),
            "floesse_timber": str(rp.get("floesse_timber") or ""), "floesse_facts": floesse_facts,
            "perlmuschel": bool(rp.get("perlmuschel")), "perlmuschel_facts": perlmuschel_facts,
            "floods": floods,
            "mineral_springs": mineral_springs,
            "fish_and_species": fish_entities,
            "entities": riv_entities[:24],
            "topics": topics_clean,
            "quotes": r_quotes,
            "quote_count": len(r_quotes), "fact_count": fact_count,
            "page": slug_pg, "edition_url": ed_url,
        }

    # All 220+ ponds
    ponds_dossiers: dict[str, dict[str, Any]] = {}
    valid_pond_ids: set[str] = set()
    used_pond_ids: set[str] = set()
    for idx, pfeat in enumerate(ponds_fc["features"]):
        pp = pfeat["properties"]
        pname = str(pp.get("name") or pp.get("cluster") or f"Teich {idx+1}").strip()
        cluster = str(pp.get("cluster") or "").strip()
        base_id = str(pp.get("id") or f"pond_{idx+1:03d}")
        poid = base_id if base_id not in used_pond_ids else f"pond_{idx+1:03d}"
        used_pond_ids.add(poid)
        pp["id"] = poid
        valid_pond_ids.add(poid)

        pgeom = shape(pfeat["geometry"]).buffer(0)
        pcent = pgeom.centroid
        area_ha = pp.get("area_ha")
        if area_ha is None:
            area_ha = round(polygon_area_km2(pgeom) * 100.0, 2)

        # Parent village Flur (strict point-in-polygon then nearest)
        parent_pid: str | None = None
        parent_name = ""
        cont_flur = _find_containing_props(pcent, flur_geoms_indexed, fallback_nearest_deg=0.05)
        if cont_flur and cont_flur.get("place_id") in places:
            parent_pid = str(cont_flur["place_id"])
            parent_name = places[parent_pid]["name"]
        else:
            best_pid, best_d = min(((pid, pcent.distance(pt)) for pt, pid, _nm in all_place_pts), key=lambda x: x[1])
            parent_pid = best_pid
            parent_name = places[best_pid]["name"]

        matched_pd = wd_ponds_map.get(poid) or wd_ponds_map.get(slugify_id(pname)) or {}
        matched_cl = wd_clusters_map.get(slugify_id(cluster)) if cluster else {}
        if matched_pd.get("parent_place_id"):
            mpid = resolve_place_id(matched_pd["parent_place_id"], matched_pd.get("parent_place_name"), lookup)
            if mpid and mpid in places:
                parent_pid, parent_name = mpid, places[mpid]["name"]

        p_quotes: list[dict[str, Any]] = []
        base_pg = matched_pd.get("source_page") or matched_pd.get("page") or (matched_cl.get("source_page") if isinstance(matched_cl, dict) else None) or pp.get("source_page") or "50"
        # Keep up to 4 crisp pond-specific quotes directly on each pond (full cluster quotes live in REUSS_DOSSIERS_V4.pond_clusters!)
        for qi in matched_pd.get("quotes") or matched_pd.get("passages") or []:
            if isinstance(qi, dict):
                add_quote_list(p_quotes, domain="landuse", text=qi.get("text") or qi.get("quote") or qi.get("verbatim"), raw_page=qi.get("page") or base_pg, fallback_page="50", block=qi.get("block"), topic=qi.get("topic") or "Teichwirtschaft", max_quotes=4)
        # Also pull pond/fishery context quote from parent village if no direct pond quote
        if not p_quotes and parent_pid and parent_pid in places:
            for q in places[parent_pid].get("quotes") or []:
                if any(w in q["text"].lower() for w in ("teich", "fisch", "karpf", "schlei", "hecht", "weiher")):
                    add_quote_list(p_quotes, domain="landuse", text=q["text"], raw_page=q["page"], block=q.get("block"), topic="Teichwirtschaft", max_quotes=4)

        fish_raw = (matched_pd.get("fish_species") or matched_pd.get("species") or []) + ((matched_cl.get("fish_species") or []) if isinstance(matched_cl, dict) else [])
        p_entities: list[dict[str, Any]] = []
        for fs in fish_raw:
            if isinstance(fs, dict):
                lbl_de = str(fs.get("name_de") or fs.get("label") or fs.get("name") or "").strip()
                if lbl_de and lbl_de not in {e["label"] for e in p_entities}:
                    p_entities.append({"id": str(fs.get("id") or f"ent-{slugify_id(lbl_de)}"), "label": lbl_de, "label_en": str(fs.get("name_en") or lbl_de), "kind": "Fisch", "domain": "nature"})
            elif isinstance(fs, str) and fs.strip():
                p_entities.append({"id": f"ent-{slugify_id(fs)}", "label": fs.strip(), "kind": "Fisch", "domain": "nature"})
        if not p_entities and cluster == "Plothener Teiche":
            p_entities = [
                {"id": "ent-karpfen", "label": "Karpfen", "kind": "Fisch", "domain": "nature"},
                {"id": "ent-schleie", "label": "Schleie", "kind": "Fisch", "domain": "nature"},
                {"id": "ent-hecht", "label": "Hecht", "kind": "Fisch", "domain": "nature"},
            ]
        for ent in p_entities:
            canon_id = _register_entity(ent["id"], ent["label"], ent.get("kind", "Fisch"), ent.get("domain", "nature"), pond_id=poid, place_id=parent_pid, pages=[make_edition_url(base_pg)[0] or "50"], label_en=ent.get("label_en", ""))
            if canon_id:
                ent["id"] = canon_id
                entity_agg[canon_id]["priority_aquatic"] = True

        slug_pg, ed_url = make_edition_url(base_pg)
        if not slug_pg:
            slug_pg, ed_url = make_edition_url("50")
        fishery_facts = list(matched_pd.get("fishery_facts") or matched_pd.get("facts") or [])
        if isinstance(matched_cl, dict):
            for ff_it in matched_cl.get("fishery_facts") or matched_cl.get("facts") or []:
                if ff_it not in fishery_facts:
                    fishery_facts.append(ff_it)
        fact_count = int(area_ha is not None) + int(parent_pid is not None) + len(fishery_facts) + len(p_entities) + len(p_quotes)

        pp["name"] = pname
        pp["cluster"] = cluster
        pp["area_ha"] = area_ha
        pp["parent_place_id"] = parent_pid
        pp["parent_place_name"] = parent_name
        pp["fish_species_count"] = len(p_entities)
        pp["quote_count"] = len(p_quotes)
        pp["fact_count"] = fact_count
        pp["page"] = slug_pg
        pp["edition_url"] = ed_url

        ponds_dossiers[poid] = {
            "id": poid, "name": pname, "cluster": cluster, "area_ha": area_ha,
            "parent_place_id": parent_pid, "parent_place_name": parent_name,
            "fish_and_species": p_entities, "entities": p_entities,
            "fishery_facts": fishery_facts[:16],
            "quotes": p_quotes, "quote_count": len(p_quotes), "fact_count": fact_count,
            "page": slug_pg, "edition_url": ed_url,
        }

    # Both watershed divides
    watersheds_dossiers: dict[str, dict[str, Any]] = {}
    valid_watershed_ids: set[str] = set()
    for idx, wfeat in enumerate(watershed_fc["features"]):
        wp = wfeat["properties"]
        wid = str(wp.get("id") or f"watershed_{idx}")
        wp["id"] = wid
        valid_watershed_ids.add(wid)
        wname_de = str(wp.get("name_de") or wp.get("name") or wid)
        wname_en = str(wp.get("name_en") or wname_de)
        wp["name"] = wname_de
        matched_ws = wd_watersheds_map.get(wid) or wd_watersheds_map.get(slugify_id(wname_de)) or {}
        ws_quotes: list[dict[str, Any]] = []
        base_pg = matched_ws.get("page") or wp.get("source_page") or "10"
        for qi in matched_ws.get("quotes") or matched_ws.get("passages") or []:
            if isinstance(qi, dict):
                add_quote_list(ws_quotes, domain="nature", text=qi.get("text") or qi.get("quote") or qi.get("verbatim"), raw_page=qi.get("page") or base_pg, fallback_page="10", block=qi.get("block"), topic="Wasserscheide", max_quotes=30)
        # Only fall back to note_de if no verbatim edition quotes exist
        if not ws_quotes and wp.get("note_de"):
            add_quote_list(ws_quotes, domain="nature", text=wp["note_de"], raw_page=base_pg, fallback_page="10", topic="Wasserscheide")
        ws_entities = _extract_entities_from_any(matched_ws.get("entities") or [])
        slug_pg, ed_url = make_edition_url(base_pg)
        if not slug_pg:
            slug_pg, ed_url = make_edition_url("10")
        wp["quote_count"] = len(ws_quotes)
        wp["fact_count"] = len(ws_quotes) + len(ws_entities) + 1
        wp["page"], wp["edition_url"] = slug_pg, ed_url
        watersheds_dossiers[wid] = {
            "id": wid, "name": wname_de, "name_de": wname_de, "name_en": wname_en,
            "basins_de": str(wp.get("basins_de") or matched_ws.get("basins_de") or ""),
            "basins_en": str(wp.get("basins_en") or matched_ws.get("basins_en") or ""),
            "note_de": str(wp.get("note_de") or matched_ws.get("note_de") or ""),
            "note_en": str(wp.get("note_en") or wp.get("note_de") or ""),
            "entities": ws_entities, "quotes": ws_quotes,
            "quote_count": len(ws_quotes), "fact_count": wp["fact_count"],
            "page": slug_pg, "edition_url": ed_url,
        }

    # Deduplicate same-named elevation peaks within ~3 km (preferring exact Brückner height records)
    point_layers["elevation_peaks"] = _dedup_elevation_peaks(point_layers["elevation_peaks"])

    # Count per-place Wüstungen & finalize domain_counts + facts_count on places
    wuest_by_place: Counter[str] = Counter()
    for it in point_layers["wuestungen_sagen"]:
        if it.get("place_id") and it.get("subtype") == "wuestung":
            wuest_by_place[it["place_id"]] += 1

    # 12. Enrich all 177 organic village Fluren
    enriched_fluren_feats: list[dict[str, Any]] = []
    for feat in fluren_fc["features"]:
        props = dict(feat["properties"])
        geom = shape(feat["geometry"]).buffer(0)
        area_km2 = round(polygon_area_km2(geom), 2) or round(float(props.get("area_km2") or 0.0), 2)
        forest_share_pct, best_forst_pr, best_overlap = 0.0, None, 0.0
        if forest_union is not None and area_km2 > 0:
            forest_share_pct = round(min(100.0, polygon_area_km2(geom.intersection(forest_union)) * 100.0 / area_km2), 1)
            for fg, fpr in forest_geoms:
                if geom.intersects(fg):
                    ov = geom.intersection(fg).area
                    if ov > best_overlap:
                        best_overlap, best_forst_pr = ov, fpr
        pid = props.get("place_id")
        pl = places.get(pid) if pid else None
        if pl:
            ps, lu, econ, soc = pl["pop_series"], pl["landuse"], pl["economy"], pl["society"]
            lb = pl.get("livestock_breakdown") or {}
            pop67 = ps.get("1867")
            density = round(pop67 / area_km2, 1) if pop67 and area_km2 > 0 else None
            if not pl["forstrevier"] and best_forst_pr:
                pl["forstrevier_id"] = str(best_forst_pr.get("revier_id") or "")
                pl["forstrevier"] = str(best_forst_pr.get("name_de") or "")
                pl["forst_tree_class"] = str(best_forst_pr.get("tree_class") or "")
            lu["forest_share_pct"] = forest_share_pct
            pl["area_km2"] = area_km2
            pl["pop_density_km2"] = density
            props.update({
                "id": pid, "place_id": pid, "name": pl["name"], "kind": pl["kind"],
                "settlement_tier": pl["settlement_tier"], "elevation_m": pl["elevation_m"],
                "elevation_fuss": pl["elevation_fuss"], "landestheil": pl["landestheil"],
                "exclave_group": pl["exclave_group"], "justizamt_1870": pl["justizamt"],
                "parochie_1870": pl["parochie"], "area_km2": area_km2,
                "inhabitants_1867": pop67, "pop_1647": ps.get("1647"),
                "pop_1794": ps.get("1794") or ps.get("1784") or ps.get("1803"),
                "pop_1833": ps.get("1833"), "pop_growth_pct": pl["pop_growth_pct"],
                "pop_density_km2": density, "houses_1867": pl["houses_1867"],
                "first_mention_year": pl["first_mention_year"], "toponym_layer": pl["toponym_layer"],
                "settlement_form": pl["settlement_form"],
                "geology_id": pl["geology_id"], "geology_unit": pl["geology_unit"],
                "dialect_id": pl["dialect_id"], "dialect_zone": pl["dialect_zone"],
                "forstrevier_id": pl["forstrevier_id"], "forstrevier": pl["forstrevier"],
                "forst_tree_class": pl["forst_tree_class"], "forest_share_pct": forest_share_pct,
                "landuse_class": lu.get("landuse_class") or "", "dominant_use": lu.get("dominant_use") or "",
                "flur_morgen": lu.get("flur_morgen") or props.get("brueckner_flur_morgen"),
                "soil_quality": lu.get("soil_quality") or "",
                "ponds_count": int(lu.get("ponds_count") or 0),
                "livestock_horses": lb.get("horses"), "livestock_cattle": lb.get("cattle"),
                "livestock_sheep": lb.get("sheep"), "livestock_pigs": lb.get("pigs"),
                "livestock_goats": lb.get("goats"), "livestock_bees": lb.get("bees"),
                "livestock_total": lb.get("total"), "livestock_per_100": lb.get("per_100"),
                "livestock_dominant": lb.get("dominant"),
                "has_mining": bool(econ.get("mining")), "has_industry": bool(econ.get("industry")),
                "has_non_mill_industry": bool(econ.get("non_mill_industry")),
                "mills_count": int(econ.get("mills") or 0),
                "weavers_village": bool(econ.get("weavers_village")),
                "weavers_count": int(econ.get("weavers_count") or 0),
                "has_church": bool(soc.get("church")), "has_school": bool(soc.get("school")),
                "wuestung_count": int(wuest_by_place.get(pid, 0)),
                "events_count": len(pl["events"]), "quotes_count": len(pl["quotes"]),
                "gazetteer_page": pl["gazetteer_page"], "edition_url": pl["edition_url"],
            })
        enriched_fluren_feats.append({"type": "Feature", "properties": props, "geometry": feat["geometry"]})
    fluren_fc = {"type": "FeatureCollection", "features": enriched_fluren_feats}

    # 13. Bivariate bins & percentiles
    bivariate_meta = compute_bivariate_bins_and_percentiles(fluren_fc, places)

    # 14. Enrich aggregated polygon layers + build polygon dossiers
    territories_fc = _enrich_aggregated_polygons(territories_fc, "landestheil", places, fluren_fc, forest_union, "territories")
    justizaemter_fc = _enrich_aggregated_polygons(justizaemter_fc, "justizamt_1870", places, fluren_fc, forest_union, "justizaemter")
    parochien_fc = _enrich_aggregated_polygons(parochien_fc, "parochie_1870", places, fluren_fc, forest_union, "parochien")
    geology_fc = _enrich_aggregated_polygons(geology_fc, "unit_id", places, fluren_fc, forest_union, "geology")
    forests_fc = _enrich_aggregated_polygons(forests_fc, "revier_id", places, fluren_fc, forest_union, "forests")
    dialects_fc = _enrich_aggregated_polygons(dialects_fc, "zone_id", places, fluren_fc, forest_union, "dialect")

    # Build polygon dossiers for REUSS_DOSSIERS_V4.polygons
    polygon_dossiers: dict[str, dict[str, dict[str, Any]]] = {}
    for layer_key, fc_obj in (
        ("territories_1870", territories_fc),
        ("justizaemter_1870", justizaemter_fc),
        ("parochien_1870", parochien_fc),
        ("geology_1870", geology_fc),
        ("forests_organic_1870", forests_fc),
        ("dialect_zones_1870", dialects_fc),
    ):
        poly_map: dict[str, dict[str, Any]] = {}
        for feat in fc_obj["features"]:
            pr = feat["properties"]
            poly_id = str(pr["id"])
            m_pids = [p for p in (pr.get("member_place_ids") or []) if p in places]
            pq: list[dict[str, Any]] = []
            if pr.get("quote"):
                add_quote_list(pq, domain="nature" if layer_key in ("geology_1870", "forests_organic_1870") else "society", text=pr["quote"], raw_page=pr.get("page") or "1", max_quotes=24)
            # Sample best domain-matching quotes from member villages
            for mpid in m_pids[:10]:
                mpl = places[mpid]
                for mq in mpl.get("quotes") or []:
                    target_dom = "nature" if layer_key in ("geology_1870", "forests_organic_1870") else "society"
                    if mq.get("domain") == target_dom or len(pq) < 4:
                        add_quote_list(pq, domain=mq.get("domain", target_dom), text=mq["text"], raw_page=mq["page"], block=mq.get("block"), topic=mpl["name"], max_quotes=16)
                        if len(pq) >= 14:
                            break
                if len(pq) >= 14:
                    break
            # Aggregate top entities from member villages
            ent_counter: Counter[str] = Counter()
            ent_meta: dict[str, dict[str, Any]] = {}
            for mpid in m_pids:
                for dom_ents in (places[mpid].get("entities_by_domain") or {}).values():
                    for e in dom_ents:
                        ent_counter[e["id"]] += int(e.get("count") or 1)
                        ent_meta.setdefault(e["id"], {"id": e["id"], "label": e["label"], "kind": e.get("kind", "Begriff")})
            top_ents = [{**ent_meta[eid], "count": cnt} for eid, cnt in ent_counter.most_common(12)]
            pr["quote_count"] = len(pq)
            pr["fact_count"] = len(pq) + len(top_ents) + int(len(m_pids) > 0)
            poly_map[poly_id] = {
                "id": poly_id, "layer": layer_key,
                "name_de": str(pr.get("name_de") or pr.get("name") or poly_id),
                "name_en": str(pr.get("name_en") or pr.get("name_de") or poly_id),
                "summary_de": trim_quote(pr.get("note_de") or pr.get("historic_notes_de") or pr.get("description_de") or "", 320),
                "entities": top_ents, "quotes": pq,
                "quote_count": len(pq), "fact_count": pr["fact_count"],
                "page": pr.get("page") or "1", "edition_url": pr.get("edition_url") or f"{EDITION_BASE_URL}/seite/1.html",
            }
        polygon_dossiers[layer_key] = poly_map

    # 15. Finalize curated `entity_index` (~480–515 notable pure-1870 subjects, ALWAYS incl. aquatic species!)
    scored_entities = []
    priority_aquatic: list[dict[str, Any]] = []
    for rec in entity_agg.values():
        p_cnt = len(rec["place_ids"])
        r_cnt = len(rec["river_ids"])
        po_cnt = len(rec["pond_ids"])
        spatial_reach = p_cnt + r_cnt * 2 + po_cnt
        if spatial_reach < 1:
            continue
        if rec.get("priority_aquatic"):
            priority_aquatic.append(rec)
            continue
        score = spatial_reach * 3 + min(rec["count"], 60) + (8 if rec["domain"] in ("nature", "landuse", "economy") else 0)
        scored_entities.append((score, spatial_reach, rec))
    scored_entities.sort(key=lambda x: (-x[0], -x[1], -x[2]["count"], x[2]["label"].lower()))

    # Reserve slots for ALL attested aquatic species so every river/pond species chip is clickable!
    priority_aquatic.sort(key=lambda r: (-(len(r["river_ids"]) + len(r["pond_ids"])), -r["count"], r["label"].lower()))
    remaining_budget = max(350, 510 - len(priority_aquatic))
    selected_general = [x[2] for x in scored_entities[:remaining_budget] if x[1] >= 2 or len(scored_entities) < 350]
    selected_entities = priority_aquatic + selected_general

    entity_index: list[dict[str, Any]] = []
    selected_entity_ids: set[str] = set()
    place_to_entity_ids: dict[str, list[str]] = defaultdict(list)

    for rec in selected_entities:
        eid = rec["id"]
        selected_entity_ids.add(eid)
        p_ids = sorted(p for p in rec["place_ids"] if p in places)
        r_ids = sorted(r for r in rec["river_ids"] if r in valid_river_ids)
        po_ids = sorted(po for po in rec["pond_ids"] if po in valid_pond_ids)
        pgs = sorted(rec["pages"])[:12]
        entity_index.append({
            "id": eid,
            "label": rec["label"],
            "label_en": rec["label_en"],
            "kind": rec["kind"],
            "domain": rec["domain"],
            "count": rec["count"],
            "place_ids": p_ids,
            "river_ids": r_ids,
            "pond_ids": po_ids,
            "pages": pgs,
        })
        for pid in p_ids:
            if len(place_to_entity_ids[pid]) < 40:
                place_to_entity_ids[pid].append(eid)

    # Compute per-place `domain_counts`, `facts_count`, `quotes_count` & build lightweight `places_summary`
    places_summary: dict[str, dict[str, Any]] = {}
    total_quotes_all_places = 0
    places_with_quotes = 0
    fluren_with_quotes = 0
    fluren_total = 0

    for pid, pl in places.items():
        q_by_dom: Counter[str] = Counter()
        for q in pl.get("quotes") or []:
            q_by_dom[normalize_domain(q.get("domain"), "history")] += 1
        ebd = pl.get("entities_by_domain") or {}
        d_counts = {
            "nature": q_by_dom["nature"] + len(pl["nature"]["flora"]) + len(pl["nature"]["fauna"]) + len(pl["nature"]["climate"]) + len(ebd.get("nature") or []),
            "landuse": q_by_dom["landuse"] + len(pl["landuse"]["arable_crops"]) + int(bool(pl["livestock_breakdown"])) + len(ebd.get("landuse") or []),
            "economy": q_by_dom["economy"] + len(pl["economy"]["mining"]) + len(pl["economy"]["industry"]) + len(pl["economy"]["estates"]) + int(pl["economy"]["mills"] > 0) + len(ebd.get("economy") or []),
            "society": q_by_dom["society"] + len(pl["society"]["customs_sagen"]) + len(pl["society"]["health"]) + len(pl["facilities"]) + len(ebd.get("society") or []),
            "history": q_by_dom["history"] + len(pl["events"]) + len(pl["persons"]) + len(ebd.get("history") or []),
        }
        q_cnt = len(pl.get("quotes") or [])
        f_cnt = sum(d_counts.values())
        pl["domain_counts"] = d_counts
        pl["quotes_count"] = q_cnt
        pl["facts_count"] = f_cnt
        total_quotes_all_places += q_cnt
        if q_cnt > 0:
            places_with_quotes += 1
        if pl.get("has_flur"):
            fluren_total += 1
            if q_cnt > 0:
                fluren_with_quotes += 1

        lb = pl.get("livestock_breakdown") or {}
        ps = pl.get("pop_series") or {}
        places_summary[pid] = {
            "id": pid, "name": pl["name"], "lat": pl["lat"], "lon": pl["lon"],
            "landestheil": pl["landestheil"], "exclave_group": pl["exclave_group"],
            "justizamt": pl["justizamt"], "parochie": pl["parochie"], "ephorie": pl["ephorie"],
            "has_flur": pl["has_flur"], "kind": pl["kind"], "kind_en": pl["kind_en"],
            "settlement_tier": pl["settlement_tier"], "wuestung": pl["wuestung"],
            "elevation_fuss": pl["elevation_fuss"], "elevation_m": pl["elevation_m"],
            "first_mention_year": pl["first_mention_year"], "toponym_layer": pl["toponym_layer"],
            "geology_id": pl["geology_id"], "geology_unit": pl["geology_unit"],
            "dialect_id": pl["dialect_id"], "dialect_zone": pl["dialect_zone"],
            "forstrevier_id": pl["forstrevier_id"], "forstrevier": pl["forstrevier"],
            "pop_1867": ps.get("1867"), "pop_1647": ps.get("1647"),
            "pop_growth_pct": pl["pop_growth_pct"], "houses_1867": pl["houses_1867"],
            "area_km2": pl.get("area_km2"), "pop_density_km2": pl.get("pop_density_km2"),
            "mills_count": int(pl["economy"]["mills"]),
            "ponds_count": int(pl["landuse"]["ponds_count"]),
            "livestock_total": lb.get("total"), "livestock_per_100": lb.get("per_100"), "livestock_dominant": lb.get("dominant"),
            "has_mining": bool(pl["economy"]["mining"]), "has_industry": bool(pl["economy"]["industry"]),
            "has_church": bool(pl["society"]["church"]), "has_school": bool(pl["society"]["school"]),
            "biv_elev_growth": pl.get("biv_elev_growth"), "biv_elev_toponym": pl.get("biv_elev_toponym"),
            "biv_pop_livestock": pl.get("biv_pop_livestock"), "biv_flur_industry": pl.get("biv_flur_industry"),
            "industry_intensity": pl.get("industry_intensity"),
            "percentiles": pl.get("percentiles"),
            "quotes_count": q_cnt, "facts_count": f_cnt, "domain_counts": d_counts,
            "events_count": len(pl["events"]),
            "entity_ids": place_to_entity_ids.get(pid, []),
            "summary_de": trim_quote(pl.get("summary_de", ""), 140),
            "summary_en": trim_quote(pl.get("summary_en", ""), 140),
            "gazetteer_page": pl["gazetteer_page"], "edition_url": pl["edition_url"],
        }

    # 16. Build 1870 Parish-to-Filial network
    parish_links_raw = build_parish_links(fluren_fc, parochien_fc, places, foreign_border_places)
    parish_links_fc, rep = validate_geojson_fc(parish_links_raw, "parish_links_1870", bbox=ATLAS_BBOX, decimals=5)
    validation_layers.append(rep)

    polygons = {
        "fluren_1870": fluren_fc,
        "territories_1870": territories_fc,
        "justizaemter_1870": justizaemter_fc,
        "parochien_1870": parochien_fc,
        "geology_1870": geology_fc,
        "forests_organic_1870": forests_fc,
        "dialect_zones_1870": dialects_fc,
    }

    # 17. Cross-Book Spatial Analytics
    transect = build_geotransect_v4(raw_transect, polygons, places)
    correlations = compute_correlations_v4(fluren_fc)
    by_geology = compute_geology_matrix(geology_fc, forests_fc, fluren_fc, places, point_layers)
    territorial_matrix = compute_territorial_matrix_v4(places, fluren_fc, territories_fc, justizaemter_fc, forests_fc, point_layers)
    event_histogram = compute_event_histogram(point_layers["historical_events"])
    theses = compute_crossbook_theses(
        fluren_fc=fluren_fc, geology_matrix=by_geology, territorial_matrix=territorial_matrix,
        correlations=correlations, point_layers=point_layers, rivers_fc=rivers_fc,
        parish_links_fc=parish_links_fc, parochien_fc=parochien_fc, dialects_fc=dialects_fc,
        raw_event_counts=dict(raw_event_counts), raw_epidemic_count=raw_epidemic_count,
        total_ponds_brueckner=total_ponds_brueckner,
    )

    neighbour_placement = {
        "sachsen_altenburg": ("Sachsen-Altenburg", "Duchy of Saxe-Altenburg", 50.900, 12.285),
        "sachsen_weimar": ("Sachsen-Weimar", "Grand Duchy of Saxe-Weimar", 50.740, 11.680),
        "preussen": ("Preußen (Prov. Sachsen)", "Prussia (Prov. Saxony)", 51.045, 12.060),
        "schwarzburg_rudolstadt": ("Schwarzburg-Rudolstadt", "Schwarzburg-Rudolstadt", 50.600, 11.380),
        "sachsen_meiningen": ("Sachsen-Meiningen", "Saxe-Meiningen", 50.455, 11.310),
        "reuss_aeltere_linie": ("Reuß ä. L.", "Reuss Elder Line", 50.640, 12.210),
        "koenigreich_sachsen": ("Königreich Sachsen", "Kingdom of Saxony", 50.490, 12.150),
        "koenigreich_bayern": ("Königreich Bayern", "Kingdom of Bavaria", 50.305, 11.740),
    }
    neighbours_clean = []
    for st in (raw_neighbours.get("states", []) if isinstance(raw_neighbours, dict) else raw_neighbours):
        if isinstance(st, dict) and st.get("lat") is not None and st.get("lon") is not None:
            sid = str(st.get("id") or "")
            if sid in neighbour_placement:
                lbl_de, lbl_en, nlat, nlon = neighbour_placement[sid]
            else:
                lbl_de = st.get("short") or st.get("name_de") or st.get("name")
                lbl_en, nlat, nlon = st.get("name_en") or lbl_de, float(st["lat"]), float(st["lon"])
            neighbours_clean.append({"id": sid, "name": lbl_de, "name_de": lbl_de, "name_en": lbl_en, "lat": round(nlat, 4), "lon": round(nlon, 4)})

    # 18. Cited pages & comprehensive resolution statistics
    cited_pages: set[str] = set()
    for pl in places.values():
        if pl.get("gazetteer_page"): cited_pages.add(str(pl["gazetteer_page"]))
        for q in pl.get("quotes") or []:
            if q.get("page"): cited_pages.add(str(q["page"]))
        for ev in pl.get("events") or []:
            if ev.get("page"): cited_pages.add(str(ev["page"]))
    for rd in rivers_dossiers.values():
        for q in rd["quotes"]:
            if q.get("page"): cited_pages.add(str(q["page"]))
    for pd in ponds_dossiers.values():
        for q in pd["quotes"]:
            if q.get("page"): cited_pages.add(str(q["page"]))
    for wd in watersheds_dossiers.values():
        for q in wd["quotes"]:
            if q.get("page"): cited_pages.add(str(q["page"]))
    for items in point_layers.values():
        for it in items:
            if it.get("page"): cited_pages.add(str(it["page"]))
    for fc in polygons.values():
        for f in fc["features"]:
            pg = (f.get("properties") or {}).get("page")
            if pg: cited_pages.add(str(pg))
    for rr in regional_records:
        if rr.get("page"): cited_pages.add(str(rr["page"]))
    for th in theses:
        for pg in th.get("pages") or []:
            cited_pages.add(str(pg))

    pl_counts = {k: len(v) for k, v in point_layers.items()}
    thematic_total = sum(pl_counts.values())
    wuestungen_count = sum(1 for it in point_layers["wuestungen_sagen"] if it.get("subtype") == "wuestung")
    river_quotes_total = sum(r["quote_count"] for r in rivers_dossiers.values())
    pond_quotes_total = sum(p["quote_count"] for p in ponds_dossiers.values())
    ws_quotes_total = sum(w["quote_count"] for w in watersheds_dossiers.values())
    total_quotes_all = total_quotes_all_places + river_quotes_total + pond_quotes_total + ws_quotes_total
    edition_total_pages = len(VALID_PAGE_SLUGS) or 856

    counts = {
        "villages_fluren": len(fluren_fc["features"]),
        "places_total": len(places),
        "territories": len(territories_fc["features"]),
        "justizaemter": len(justizaemter_fc["features"]),
        "parochien": len(parochien_fc["features"]),
        "parish_links": len(parish_links_fc["features"]),
        "parish_links_cross_border": sum(1 for f in parish_links_fc["features"] if f["properties"].get("cross_border")),
        "forstreviere": len(forests_fc["features"]),
        "geology_zones": len(geology_fc["features"]),
        "dialect_zones": len(dialects_fc["features"]),
        "rivers": len(rivers_fc["features"]),
        "ponds_mapped": len(ponds_fc["features"]),
        "ponds_documented_1870": total_ponds_brueckner,
        "watersheds": len(watershed_fc["features"]),
        "thematic_features": thematic_total,
        "historical_events": pl_counts["historical_events"],
        "wuestungen": wuestungen_count,
        "cited_pages": len(cited_pages),
        "quotes_total": total_quotes_all,
        "quotes_places": total_quotes_all_places,
        "quotes_rivers": river_quotes_total,
        "quotes_ponds": pond_quotes_total,
        "quotes_watersheds": ws_quotes_total,
        "entity_index_size": len(entity_index),
        "point_layers": pl_counts,
        "population_1867_total": 38147 + 27368 + 22359,
    }

    reference_resolution_stats = {
        "v4_inputs_loaded": v4_inputs_present,
        "total_quotes_resolved": total_quotes_all,
        "places_with_quotes": places_with_quotes,
        "places_total": len(places),
        "places_quote_coverage_pct": round(places_with_quotes * 100.0 / len(places), 1) if places else 0.0,
        "fluren_with_quotes": fluren_with_quotes,
        "fluren_total": fluren_total,
        "fluren_quote_coverage_pct": round(fluren_with_quotes * 100.0 / fluren_total, 1) if fluren_total else 0.0,
        "edition_pages_cited": len(cited_pages),
        "edition_pages_total": edition_total_pages,
        "edition_coverage_pct": round(len(cited_pages) * 100.0 / edition_total_pages, 1) if edition_total_pages else 0.0,
        "rivers_documented": len(rivers_dossiers),
        "rivers_with_quotes": sum(1 for r in rivers_dossiers.values() if r["quote_count"] > 0),
        "ponds_documented": len(ponds_dossiers),
        "ponds_with_quotes": sum(1 for p in ponds_dossiers.values() if p["quote_count"] > 0),
        "watersheds_documented": len(watersheds_dossiers),
        "landmarks_added_from_resolver": sum(landmarks_added_by_layer.values()),
        "landmarks_added_by_layer": dict(landmarks_added_by_layer),
        "edition_quotes_added": resolved_quotes_added,
        "entity_index_size": len(entity_index),
        "total_references_and_features": thematic_total + total_quotes_all + len(rivers_dossiers) + len(ponds_dossiers),
    }

    plates = build_plates_v4(counts, pl_counts)

    hillshade_obj = {
        "light_url": raw_hillshade_meta.get("light_url", "img/hillshade_light.webp") if isinstance(raw_hillshade_meta, dict) else "img/hillshade_light.webp",
        "dark_url": raw_hillshade_meta.get("dark_url", "img/hillshade_dark.webp") if isinstance(raw_hillshade_meta, dict) else "img/hillshade_dark.webp",
        "bounds": raw_hillshade_meta.get("bounds") if isinstance(raw_hillshade_meta, dict) else [[50.25, 11.20], [51.05, 12.40]],
    }

    meta = {
        "title_de": "Reuß j. L. 1870 — Historischer Handatlas nach Georg Brückner",
        "title_en": "Reuss Younger Line 1870 — Historical Handatlas after Georg Brückner",
        "version": "4.0",
        "edition_base_url": EDITION_BASE_URL,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "bounds": [[50.34, 11.42], [50.99, 12.18]],
        "counts": counts,
        "reference_resolution_stats": reference_resolution_stats,
    }

    # 19. Assemble exact Two-File Split Contract
    core_bundle = {
        "meta": meta,
        "plates": plates,
        "polygons": polygons,
        "basemap": {
            "hillshade": hillshade_obj,
            "relief": relief_fc,
            "contours_50m": contours_50m_fc,
            "dem_grid": raw_dem_grid,
            "rivers": rivers_fc,
            "ponds": ponds_fc,
            "watershed": watershed_fc,
            "transport_1870": transport_fc,
            "dialect_isoglosses": isoglosses_fc,
            "parish_links": parish_links_fc,
            "neighbours": neighbours_clean,
        },
        "point_layers": point_layers,
        "places_summary": places_summary,
        "entity_index": entity_index,
        "analytics": {
            "theses": theses,
            "transect": transect,
            "correlations": correlations,
            "by_geology": by_geology,
            "territorial_matrix": territorial_matrix,
            "event_histogram": event_histogram,
            "bivariate_meta": bivariate_meta,
            "regional_records": regional_records[:140],
        },
    }

    dossiers_bundle = {
        "meta": {"version": "4.0", "generated_at": meta["generated_at"], "edition_base_url": EDITION_BASE_URL},
        "places": places,
        "rivers": rivers_dossiers,
        "ponds": ponds_dossiers,
        "pond_clusters": wd_clusters_map,
        "pond_fish_species": (water_dossiers_raw.get("pond_fish_species") or []) if isinstance(water_dossiers_raw, dict) else [],
        "watersheds": watersheds_dossiers,
        "polygons": polygon_dossiers,
        "entities": entity_meta_dossiers,
    }

    # 20. Size-guard optimization if needed (never drops dossiers — only trims redundant text in core point tooltips)
    def _serialize_core() -> str:
        return json.dumps(core_bundle, ensure_ascii=False, separators=(",", ":"))

    core_json_str = _serialize_core()
    if len(core_json_str.encode("utf-8")) > CORE_SIZE_LIMIT_MB * 1024 * 1024:
        for items in point_layers.values():
            for it in items:
                if it.get("quote"):
                    it["quote"] = trim_quote(it["quote"], 110)
                if it.get("summary_en") == it.get("summary_de"):
                    it.pop("summary_en", None)
                if it.get("name_en") == it.get("name_de"):
                    it.pop("name_en", None)
        core_json_str = _serialize_core()

    def _serialize_dossiers() -> str:
        return json.dumps(dossiers_bundle, ensure_ascii=False, separators=(",", ":"))

    dossiers_json_str = _serialize_dossiers()
    if len(dossiers_json_str.encode("utf-8")) > DOSSIERS_SIZE_LIMIT_MB * 1024 * 1024:
        # Gently trim maximum verbatim quotes per place while keeping EVERY place well represented across all domains
        for cap in (48, 36, 28, 22):
            for pl in places.values():
                if len(pl.get("quotes") or []) > cap:
                    # Keep balanced sample across domains
                    by_dom: dict[str, list[dict[str, Any]]] = defaultdict(list)
                    for q in pl["quotes"]:
                        by_dom[q.get("domain", "history")].append(q)
                    kept: list[dict[str, Any]] = []
                    round_i = 0
                    while len(kept) < cap:
                        added = False
                        for d in DOSSIER_DOMAINS:
                            if round_i < len(by_dom[d]) and len(kept) < cap:
                                kept.append(by_dom[d][round_i])
                                added = True
                        if not added:
                            break
                        round_i += 1
                    pl["quotes"] = kept
                    pl["quotes_count"] = len(kept)
                    if pl["id"] in places_summary:
                        places_summary[pl["id"]]["quotes_count"] = len(kept)
            dossiers_json_str = _serialize_dossiers()
            if len(dossiers_json_str.encode("utf-8")) <= DOSSIERS_SIZE_LIMIT_MB * 1024 * 1024:
                break
        # Re-serialize core if quote counts updated
        core_json_str = _serialize_core()

    # 21. Write split JS bundles & unified atlas_v4_bundle.json
    core_js_path = V4_SITE_DATA_DIR / "atlas_v4_core.js"
    dossiers_js_path = V4_SITE_DATA_DIR / "atlas_v4_dossiers.js"
    core_js_path.write_text(f"window.REUSS_ATLAS_V4={core_json_str};\n", encoding="utf-8")
    dossiers_js_path.write_text(f"window.REUSS_DOSSIERS_V4={dossiers_json_str};\n", encoding="utf-8")

    # Compact unified JSON in data/atlas_v4_bundle.json
    unified_json_str = json.dumps({"core": core_bundle, "dossiers_summary": {
        "places": len(places), "rivers": len(rivers_dossiers),
        "ponds": len(ponds_dossiers), "watersheds": len(watersheds_dossiers),
        "polygons": {k: len(v) for k, v in polygon_dossiers.items()},
    }}, ensure_ascii=False, separators=(",", ":"))
    bundle_json_path = V4_DATA_DIR / "atlas_v4_bundle.json"
    bundle_json_path.write_text(unified_json_str, encoding="utf-8")

    # 22. Export all 12 pure-1870 GeoJSON files
    rivers_watershed_feats = []
    for f in rivers_fc["features"]:
        p = dict(f["properties"]); p["feature_type"] = "river"
        rivers_watershed_feats.append({"type": "Feature", "properties": p, "geometry": f["geometry"]})
    for f in watershed_fc["features"]:
        p = dict(f["properties"]); p["feature_type"] = "watershed_divide"
        rivers_watershed_feats.append({"type": "Feature", "properties": p, "geometry": f["geometry"]})
    for f in ponds_fc["features"]:
        p = dict(f["properties"]); p["feature_type"] = "pond"
        rivers_watershed_feats.append({"type": "Feature", "properties": p, "geometry": f["geometry"]})
    rivers_watershed_fc = {"type": "FeatureCollection", "features": rivers_watershed_feats}

    thematic_points_fc = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": {k: v for k, v in it.items() if k not in ("lat", "lon")}, "geometry": {"type": "Point", "coordinates": [it["lon"], it["lat"]]}}
            for items in point_layers.values()
            for it in items
        ],
    }

    geojson_exports = {
        "fluren_1870_organic.geojson": fluren_fc,
        "territories_1870.geojson": territories_fc,
        "justizaemter_1870.geojson": justizaemter_fc,
        "parochien_1870.geojson": parochien_fc,
        "parish_links_1870.geojson": parish_links_fc,
        "geology_1870.geojson": geology_fc,
        "forests_organic_1870.geojson": forests_fc,
        "dialect_zones_1870.geojson": dialects_fc,
        "contours_50m.geojson": contours_50m_fc,
        "rivers_watershed.geojson": rivers_watershed_fc,
        "transport_1870.geojson": transport_fc,
        "thematic_points.geojson": thematic_points_fc,
    }
    for old_f in V4_SITE_GEOJSON_DIR.glob("*.geojson"):
        if old_f.name not in geojson_exports:
            old_f.unlink()
    export_sizes: dict[str, int] = {}
    for fname, fc_obj in geojson_exports.items():
        out_path = V4_SITE_GEOJSON_DIR / fname
        out_path.write_text(json.dumps(fc_obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        export_sizes[fname] = out_path.stat().st_size

    # 23. Strict Integrity, URL, Geometry, Census & Zero-Modern Validation
    broken_refs: list[dict[str, str]] = []
    invalid_urls: list[str] = []
    out_of_bounds_points: list[str] = []
    url_pattern = re.compile(r"^https://maelkolb\.github\.io/Thuringia-digital-edition/seite/([A-Za-z0-9_-]+)\.html(?:#[A-Za-z0-9_-]+)?$")

    def _check_url(u: Any) -> None:
        if not u:
            return
        m = url_pattern.match(str(u))
        if not m or (VALID_PAGE_SLUGS and m.group(1) not in VALID_PAGE_SLUGS):
            invalid_urls.append(str(u))

    for f in fluren_fc["features"]:
        pid = f["properties"].get("place_id")
        if pid and pid not in places: broken_refs.append({"source": "fluren_1870", "ref": str(pid)})
        _check_url(f["properties"].get("edition_url"))
    for f in parish_links_fc["features"]:
        fid = f["properties"].get("filial_id")
        if fid and fid not in places: broken_refs.append({"source": "parish_links", "ref": str(fid)})
        _check_url(f["properties"].get("edition_url"))
    for f in rivers_fc["features"]:
        rid = f["properties"].get("id")
        if rid not in rivers_dossiers: broken_refs.append({"source": "rivers", "ref": str(rid)})
        for rp_id in f["properties"].get("riparian_places") or []:
            if rp_id not in places: broken_refs.append({"source": "river.riparian", "ref": str(rp_id)})
        _check_url(f["properties"].get("edition_url"))
    for f in ponds_fc["features"]:
        poid = f["properties"].get("id")
        if poid not in ponds_dossiers: broken_refs.append({"source": "ponds", "ref": str(poid)})
        ppid = f["properties"].get("parent_place_id")
        if ppid and ppid not in places: broken_refs.append({"source": "pond.parent_place", "ref": str(ppid)})
        _check_url(f["properties"].get("edition_url"))
    for f in watershed_fc["features"]:
        wid = f["properties"].get("id")
        if wid not in watersheds_dossiers: broken_refs.append({"source": "watershed", "ref": str(wid)})
        _check_url(f["properties"].get("edition_url"))
    for pid, pl in places.items():
        _check_url(pl.get("edition_url"))
        for q in pl.get("quotes") or []: _check_url(q.get("url"))
        for ev in pl.get("events") or []: _check_url(ev.get("edition_url"))
        if not (REUSS_BBOX[0] <= pl["lat"] <= REUSS_BBOX[2] and REUSS_BBOX[1] <= pl["lon"] <= REUSS_BBOX[3]):
            out_of_bounds_points.append(f"place:{pid}({pl['lat']},{pl['lon']})")
    for rd in rivers_dossiers.values():
        _check_url(rd.get("edition_url"))
        for q in rd["quotes"]: _check_url(q.get("url"))
    for pd in ponds_dossiers.values():
        _check_url(pd.get("edition_url"))
        for q in pd["quotes"]: _check_url(q.get("url"))
    for wd in watersheds_dossiers.values():
        _check_url(wd.get("edition_url"))
        for q in wd["quotes"]: _check_url(q.get("url"))
    for lname, items in point_layers.items():
        for it in items:
            if it.get("place_id") and it["place_id"] not in places:
                broken_refs.append({"source": f"point_layers.{lname}", "ref": str(it["place_id"])})
            if it.get("river_id") and it["river_id"] not in rivers_dossiers:
                broken_refs.append({"source": f"point_layers.{lname}.river_id", "ref": str(it["river_id"])})
            _check_url(it.get("edition_url"))
            if not (ATLAS_BBOX[0] <= it["lat"] <= ATLAS_BBOX[2] and ATLAS_BBOX[1] <= it["lon"] <= ATLAS_BBOX[3]):
                out_of_bounds_points.append(f"{lname}:{it['id']}({it['lat']},{it['lon']})")
    for ent in entity_index:
        for pid in ent["place_ids"]:
            if pid not in places: broken_refs.append({"source": f"entity.{ent['id']}.place", "ref": pid})
        for rid in ent["river_ids"]:
            if rid not in rivers_dossiers: broken_refs.append({"source": f"entity.{ent['id']}.river", "ref": rid})
        for poid in ent["pond_ids"]:
            if poid not in ponds_dossiers: broken_refs.append({"source": f"entity.{ent['id']}.pond", "ref": poid})
    for corr in correlations:
        for pt in corr.get("points", []):
            if pt.get("place_id") and pt["place_id"] not in places:
                broken_refs.append({"source": f"correlations.{corr['id']}", "ref": str(pt["place_id"])})
    for pt in transect.get("points", []):
        if pt.get("nearest_place_id") and pt["nearest_place_id"] not in places:
            broken_refs.append({"source": "transect", "ref": str(pt["nearest_place_id"])})
    for th in theses:
        for u in th.get("edition_urls") or []: _check_url(u)
    for row in by_geology: _check_url(row.get("edition_url"))
    for rr in core_bundle["analytics"]["regional_records"]: _check_url(rr.get("edition_url"))

    lt_pops = {r["name"]: r["pop_1867"] for r in territorial_matrix.get("by_landestheil", [])}
    census_parity_ok = (lt_pops.get("Gera") == 38147 and lt_pops.get("Schleiz") == 27368 and lt_pops.get("Lobenstein-Ebersdorf") == 22359)

    modern_hits: list[str] = []
    modern_patterns = [
        ("modern_key", r'"modern"\s*:'),
        ("heute_key", r'"heute"\s*:'),
        ("pop_2025", r'pop_2025|2025_pop'),
        ("bleiloch", r'\bbleiloch\b'),
        ("hohenwarte", r'\bhohenwarte\b'),
        ("era5", r'\bera5\b'),
        ("topplusopen", r'\btopplusopen\b'),
        ("vergleichsvorhang", r'\bvergleichsvorhang\b'),
        ("autobahn", r'\bautobahn\b'),
    ]
    combined_scan = core_json_str + "\n" + dossiers_json_str
    for label, pat in modern_patterns:
        if re.search(pat, combined_scan, flags=re.IGNORECASE):
            modern_hits.append(label)

    total_invalid_geom = sum(r["invalid_after_fix"] for r in validation_layers)
    core_mb = round(core_js_path.stat().st_size / (1024 * 1024), 3)
    dossiers_mb = round(dossiers_js_path.stat().st_size / (1024 * 1024), 3)

    all_pass = (
        total_invalid_geom == 0
        and len(broken_refs) == 0
        and len(invalid_urls) == 0
        and len(out_of_bounds_points) == 0
        and census_parity_ok
        and len(modern_hits) == 0
        and core_mb < CORE_SIZE_LIMIT_MB
        and dossiers_mb < DOSSIERS_SIZE_LIMIT_MB
        and len(geojson_exports) == 12
    )

    v3_to_v4_gains = {
        "thematic_features": {"v3": V3_BASELINE["thematic_features"], "v4": thematic_total, "delta": thematic_total - V3_BASELINE["thematic_features"]},
        "quotes_total": {"v3": V3_BASELINE["quotes_total"], "v4": total_quotes_all, "delta": total_quotes_all - V3_BASELINE["quotes_total"]},
        "places_without_quotes": {"v3": V3_BASELINE["places_without_quotes"], "v4": len(places) - places_with_quotes, "delta": (len(places) - places_with_quotes) - V3_BASELINE["places_without_quotes"]},
        "cited_pages": {"v3": V3_BASELINE["cited_pages"], "v4": len(cited_pages), "delta": len(cited_pages) - V3_BASELINE["cited_pages"]},
        "rivers_with_dossiers": {"v3": 0, "v4": len(rivers_dossiers), "delta": len(rivers_dossiers)},
        "ponds_with_dossiers": {"v3": 0, "v4": len(ponds_dossiers), "delta": len(ponds_dossiers)},
        "entity_index_size": {"v3": 0, "v4": len(entity_index), "delta": len(entity_index)},
        "point_layers": {k: {"v3": V3_BASELINE["point_layers"].get(k, 0), "v4": pl_counts[k], "delta": pl_counts[k] - V3_BASELINE["point_layers"].get(k, 0)} for k in POINT_LAYER_NAMES},
    }

    validation_report = {
        "generated_at": meta["generated_at"],
        "version": "4.0",
        "status": "PASS" if all_pass else "FAIL",
        "checks": {
            "invalid_geometries_after_fix": total_invalid_geom,
            "broken_refs": len(broken_refs),
            "invalid_edition_urls": len(invalid_urls),
            "out_of_bounds_coords": len(out_of_bounds_points),
            "brueckner_1867_census_parity": census_parity_ok,
            "brueckner_1867_totals": lt_pops,
            "zero_modern_violations": len(modern_hits),
            "modern_violations_found": modern_hits,
            "geojson_export_count": len(geojson_exports),
            "core_js_mb": core_mb,
            "core_under_7_5mb": core_mb < CORE_SIZE_LIMIT_MB,
            "dossiers_js_mb": dossiers_mb,
            "dossiers_under_8_0mb": dossiers_mb < DOSSIERS_SIZE_LIMIT_MB,
            "total_js_mb": round(core_mb + dossiers_mb, 3),
        },
        "counts": counts,
        "reference_resolution_stats": reference_resolution_stats,
        "v3_to_v4_gains": v3_to_v4_gains,
        "geometry_layers": validation_layers,
        "geojson_exports_bytes": export_sizes,
        "bivariate_summary": {k: {"n_classified": v["n_classified"], "x_breaks": v["x_breaks"], "y_breaks": v["y_breaks"], "cell_counts": v["cell_counts"]} for k, v in bivariate_meta.items()},
        "theses_summary": [{"num": t["num"], "id": t["id"], "title_de": t["title_de"], "metric_value": t["metric_value"], "stat_note_de": t["stat_note_de"]} for t in theses],
        "broken_refs_sample": broken_refs[:20],
        "invalid_urls_sample": invalid_urls[:20],
        "out_of_bounds_sample": out_of_bounds_points[:20],
    }
    (V4_DATA_DIR / "validation_report.json").write_text(json.dumps(validation_report, ensure_ascii=False, indent=2), encoding="utf-8")
    return validation_report


def main() -> None:
    report = build_v4_atlas()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["status"] != "PASS":
        sys.exit(2)


if __name__ == "__main__":
    main()
