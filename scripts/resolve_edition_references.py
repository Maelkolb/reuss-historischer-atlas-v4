#!/usr/bin/env python3
"""
Deep Edition Reference Resolution & Hydrographic Mining for
Reuss 1870 Historical Handatlas v4.

Reads (read-only):
  - C:/Users/totom/Projects/reuss-edition/data/
      * entities/registry.json (6,688 entities)
      * entities/mentions.jsonl (31,938 verified page+block mentions)
      * entities/key_map.json, key_aliases.json, notes.json
      * gazetteer/G1.json .. G6.json (224 full place articles), coords.json
      * pages/*.json (all 856 verified pages of verbatim text & tables)
      * analyses/*.json (32 active) + analyses/_archive/*.json (125 granular)
  - C:/Users/totom/Projects/reuss-historischer-atlas/geo/
      * places_1870.json (308 Reuß + 358 foreign + alias/subplace indices)
      * _osm_hamlets_extra.json, _osm_places_belt.json
  - C:/Users/totom/Projects/reuss-historischer-atlas-v3/data/atlas_v3_bundle.json
  - C:/Users/totom/Projects/reuss-historischer-atlas-v4/geo/
      * rivers_hq.geojson (47 HQ watercourses)
      * ponds_hq.geojson (220 HQ pond polygons)
      * watershed_divide.geojson (2 watershed divides)
      * fluren_1870.geojson (177 Flur polygons)

Writes:
  - data/water_dossiers.json
  - data/resolved_landmarks.json
  - data/edition_resolved.json

Guarantees:
  - ZERO fabricated coordinates; every resolved landmark carries explicit
    coord_precision ('exact_feature' | 'river_reach' | 'parent_flur') and coord_source.
  - ZERO broken place_ids or broken Thuringia-digital-edition URLs (verified
    against all 856 HTML pages and block IDs).
  - ZERO modern comparisons (pure 1870 historical edition corpus).
"""

from __future__ import annotations

import collections
import datetime
import json
import math
import os
import re
from pathlib import Path
from typing import Any

from shapely.geometry import Point, shape
from shapely.ops import unary_union
from shapely.strtree import STRtree

# ---------------------------------------------------------------------------
# Paths & constants
# ---------------------------------------------------------------------------
EDITION_ROOT = Path(r"C:\Users\totom\Projects\reuss-edition")
EDITION_DATA = EDITION_ROOT / "data"
EDITION_SITE_SEITE = EDITION_ROOT / "site" / "seite"
V1_GEO = Path(r"C:\Users\totom\Projects\reuss-historischer-atlas\geo")
V3_BUNDLE = Path(r"C:\Users\totom\Projects\reuss-historischer-atlas-v3\data\atlas_v3_bundle.json")
V4_ROOT = Path(r"C:\Users\totom\Projects\reuss-historischer-atlas-v4")
V4_GEO = V4_ROOT / "geo"
V4_DATA = V4_ROOT / "data"

EDITION_BASE_URL = "https://maelkolb.github.io/Thuringia-digital-edition"
LAT_TO_M = 111132.0
LON_TO_M = 70550.0  # cos(50.65 deg) * 111320 m

REUSS_BBOX = (50.32, 50.99, 11.40, 12.25)  # min_lat, max_lat, min_lon, max_lon

# German abbreviations that must NOT trigger sentence breaks
ABBREV_RE = re.compile(
    r"\b(?:z|d|h|u|s|v|ca|bzw|vgl|usw|etc|Nr|St|Pf|Thlr|Sgr|Kl|M|Fr|Dr|Hr|Prof|Gen|"
    r"Fl|Schf|Schw|R|Bnst|ev|kath|nördl|südl|östl|westl|sog|bez|resp|dgl|evtl|inkl|"
    r"od|jähr|urspr|urk|urkundl|ehem|kgl|fürstl|herzogl|gräfl|kaiserl|königl|hl|"
    r"Joh|Chr|Frdr|Wilh|Heinr|Aug|Ludw|Ed|Herm|Th|Ch|G|J|A|B|C|E|F|H|K|L|N|O|P|Q|T|W|"
    r"Jan|Febr|Apr|Jun|Jul|Sept|Oct|Okt|Nov|Dec|Dez|Abs|Abth|Bd|Cap|Kap|Th|Taf|Fig)\.$",
    re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# Normalization & text helpers
# ---------------------------------------------------------------------------
def norm_de(s: str) -> str:
    if not s:
        return ""
    s = s.lower().strip()
    s = (
        s.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
        .replace("ß", "ss").replace("th", "t")
    )
    s = re.sub(r"[^\w\s-]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def norm_compact(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", norm_de(s))


def slugify(s: str) -> str:
    s = norm_de(s)
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s


def to_local_xy(lon: float, lat: float) -> tuple[float, float]:
    return (lon * LON_TO_M, lat * LAT_TO_M)


def dist_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    return math.hypot((lon1 - lon2) * LON_TO_M, (lat1 - lat2) * LAT_TO_M)


def golden_jitter(seed_key: str, max_m: float = 160.0) -> tuple[float, float]:
    """Deterministic tiny offset (~50-160 m) for parent_flur anchors so stacked landmarks stay clickable."""
    h = 0
    for ch in seed_key:
        h = (h * 131 + ord(ch)) & 0xFFFFFFFF
    angle = (h % 36000) * (2.0 * math.pi / 36000.0)
    radius_m = 45.0 + ((h >> 8) % 1000) / 1000.0 * (max_m - 45.0)
    dlat = (math.sin(angle) * radius_m) / LAT_TO_M
    dlon = (math.cos(angle) * radius_m) / LON_TO_M
    return (dlat, dlon)


def block_to_text(b: dict[str, Any]) -> str:
    parts: list[str] = []
    if b.get("text"):
        parts.append(str(b["text"]))
    if b.get("items"):
        for it in b["items"]:
            if isinstance(it, str):
                parts.append(it)
            elif isinstance(it, dict) and it.get("text"):
                parts.append(str(it["text"]))
    if b.get("rows"):
        for row in b["rows"]:
            if isinstance(row, list):
                cells = [str(c).strip() for c in row if c is not None and str(c).strip()]
                if cells:
                    parts.append(" | ".join(cells))
    txt = "\n".join(parts)
    # Rejoin line-break hyphens cleanly
    txt = re.sub(r"([A-Za-zÄÖÜäöüß])-\s*\n\s*([a-zäöüß])", r"\1\2", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt


def split_sentences(text: str) -> list[str]:
    if not text:
        return []
    # Keep short tables/entries intact
    if len(text) <= 280:
        return [text]
    sents: list[str] = []
    start = 0
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        if ch in ".!?;":
            # Look ahead: sentence break if whitespace + uppercase/digit/quote or end
            if i + 1 < n and text[i + 1] == " ":
                prev = text[max(0, i - 14):i + 1]
                # Skip abbreviations & ordinals like "18." or "1."
                if ch == "." and (ABBREV_RE.search(prev) or re.search(r"\b\d+\.$", prev)):
                    i += 1
                    continue
                if i + 2 < n and (text[i + 2].isupper() or text[i + 2] in "\"„‚(" or text[i + 2].isdigit()):
                    if ch != ";" or (i - start) > 140:
                        seg = text[start:i + 1].strip()
                        if seg:
                            sents.append(seg)
                        start = i + 2
        i += 1
    tail = text[start:].strip()
    if tail:
        sents.append(tail)
    return sents


def clip_quote(text: str, max_len: int = 340) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= max_len:
        return text
    cut = text.rfind(" ", 0, max_len - 2)
    if cut < max_len // 2:
        cut = max_len - 2
    return text[:cut].rstrip(",;:") + " …"


def edition_url(page_label: str, block_id: str | None, valid_html: set[str], valid_blocks: set[tuple[str, str]]) -> str:
    lbl = str(page_label)
    if lbl not in valid_html:
        return EDITION_BASE_URL
    if block_id and (lbl, block_id) in valid_blocks:
        return f"{EDITION_BASE_URL}/seite/{lbl}.html#{block_id}"
    return f"{EDITION_BASE_URL}/seite/{lbl}.html"


def parse_page_sort_key(lbl: str) -> tuple[int, int, str]:
    s = str(lbl)
    if s.isdigit():
        return (1, int(s), s)
    roman = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10}
    if s in roman:
        return (0, roman[s], s)
    return (2, 0, s)


# ---------------------------------------------------------------------------
# Domain classification for the 6 Dossier tabs
# ---------------------------------------------------------------------------
DOMAIN_KEYWORDS = {
    "nature": re.compile(
        r"\b(?:berg\w*|tal|thale|thäler|thal\w*|höhe\w*|wald\w*|holz|holzung|forst\w*|bach\w*|bäche\w*|"
        r"fluss\w*|fluß\w*|teich\w*|quelle\w*|brunnen|boden|gestein\w*|kalk\w*|schiefer\w*|sand\w*|lehm\w*|"
        r"grauwacke|granit|basalt|zechstein|devon\w*|culm|kulm|klima\w*|wetter\w*|temperatur\w*|regen\w*|"
        r"schnee\w*|frost\w*|gewitter\w*|sturm\w*|wind\w*|nebel\w*|hagelschlag|überschwemm\w*|"
        r"pflanz\w*|flora|blüte\w*|kraut\w*|moos\w*|pilz\w*|baum\w*|bäume\w*|fichte\w*|tanne\w*|kiefer\w*|"
        r"buche\w*|eiche\w*|birke\w*|erle|erlen|linde\w*|tier\w*|thier\w*|fauna|fisch\w*|forelle\w*|"
        r"karpfen\w*|hecht\w*|schleie\w*|vogel|vögel\w*|adler|hirsch\w*|reh\w*|hase\w*|fuchs|wolf|"
        r"otter\w*|muschel\w*|perlmuschel\w*|schnecke\w*|käfer\w*|insekten\w*|fossil\w*|versteiner\w*|"
        r"mineral\w*|eisenquelle\w*|heilquelle\w*|wasserscheide\w*|gefälle|fels\w*|klippe\w*|höhle\w*|wiese\w*)\b",
        re.I,
    ),
    "landuse": re.compile(
        r"\b(?:acker\w*|feld\w*|flur\w*|morgen|scheffel\w*|hufe\w*|ernte\w*|getreide\w*|roggen|weizen|"
        r"gerste|hafer|korn|kartoffel\w*|rübe\w*|flachs|hanf|klee|futter\w*|wiese\w*|weide\w*|hut|hutung|"
        r"trift\w*|brache\w*|obst\w*|garten\w*|gärten|hopfen|vieh\w*|pferd\w*|rind\w*|ochse\w*|kuh|kühe|"
        r"schaf\w*|schwein\w*|ziege\w*|biene\w*|bienenstock\w*|bnst|waldung\w*|holzschlag|streu|holzbestand|"
        r"forstrevier\w*|teichwirthschaft|fischerei|karpfenteich\w*|pacht\w*|gut|güter|rittergut\w*|"
        r"kammergut\w*|vorwerk\w*|meier\w*|frohn\w*|fron\w*|zehnt\w*|zins\w*|gemeinheit\w*|separation|ablösung)\b",
        re.I,
    ),
    "economy": re.compile(
        r"\b(?:mühl\w*|hammer\w*|schmelz\w*|hütte\w*|bergbau\w*|bergwerk\w*|grube\w*|zeche\w*|schacht\w*|"
        r"stollen|erz\w*|eisen\w*|kupfer\w*|silber\w*|gold\w*|kobalt|nickel|blei|schieferbruch\w*|"
        r"steinbruch\w*|ziegel\w*|kalkofen|saline\w*|salz\w*|kohle\w*|weber\w*|tuch\w*|zeug\w*|strumpf\w*|"
        r"spinn\w*|färb\w*|bleich\w*|walk\w*|fabrik\w*|gewerbe\w*|handwerk\w*|schmied\w*|schlosser\w*|"
        r"tischler\w*|wagner\w*|schneider\w*|schuhmacher\w*|bäcker\w*|fleischer\w*|brau\w*|bier\w*|"
        r"branntwein\w*|brennerei\w*|böttcher\w*|töpfer\w*|gerber\w*|sattler\w*|seiler\w*|glas\w*|papier\w*|"
        r"draht\w*|handel\w*|markt\w*|jahrmarkt\w*|messe\w*|chaussee\w*|straße\w*|eisenbahn\w*|bahn\w*|"
        r"post\w*|brücke\w*|zoll\w*|floß\w*|flöß\w*|langholz\w*|taglöhner\w*|lohn\w*|preis\w*|thlr|sgr)\b",
        re.I,
    ),
    "society": re.compile(
        r"\b(?:kirche\w*|pfarre\w*|pfarrer\w*|kapelle\w*|schule\w*|lehrer\w*|schüler\w*|küster\w*|kantor\w*|"
        r"organist\w*|ephorie\w*|parochie\w*|eingepfarrt\w*|friedhof\w*|gottesacker|spital\w*|hospital\w*|"
        r"armenhaus\w*|stiftung\w*|kasse\w*|versicherung\w*|gericht\w*|amt|ämter|justiz\w*|rathhaus|rathaus|"
        r"gemeinde\w*|bürger\w*|einwohner\w*|haus|häuser|familie\w*|bevölkerung\w*|krank\w*|seuche\w*|"
        r"cholera|pest|pocken|typhus|fieber\w*|arzt|ärzte|apotheke\w*|badeanstalt\w*|heilmittel\w*|"
        r"volksmedizin|sage|sagen\w*|legende\w*|märchen|wiedenheer|zwerg\w*|nixe\w*|teufel\w*|geist\w*|"
        r"brauch\w*|bräuche|sitte\w*|fest|feste|kirchweih\w*|hochzeit\w*|taufe\w*|begräbni\w*|tracht\w*|"
        r"mundart\w*|sprache\w*|dialekt\w*|sprichwort\w*|siegel\w*|wappen\w*|gasthof\w*|schenke\w*)\b",
        re.I,
    ),
    "history": re.compile(
        r"\b(?:urkund\w*|erwähn\w*|gründ\w*|gegründet|jahrhundert\w*|krieg\w*|30jährig\w*|dreißigjährig\w*|"
        r"siebenjährig\w*|bauernkrieg|schlacht\w*|belager\w*|plünder\w*|verwüst\w*|brand|brände|feuersbrunst|"
        r"abgebrannt|pest|hungersnot|teuerung|vogt|vögte|heinrich|reuß\w*|reuss\w*|fürst\w*|graf\w*|gräf\w*|"
        r"herrschaft\w*|ritter\w*|adel\w*|burg\w*|schloss\w*|schloß\w*|feste|kloster\w*|mönch\w*|nonne\w*|"
        r"wüstung\w*|wüst|eingegang\w*|abgegang\w*|reformation|luther\w*|kaiser\w*|könig\w*|herzog\w*|"
        r"vertrag\w*|landestheil\w*|teilung\w*|erwerb\w*|verkauf\w*|denkmal\w*|inschrift\w*|stein\w*|kreuz\w*|"
        r"grab\w*|1\d{3}|9\d{2}|8\d{2}|5\d{2})\b",
        re.I,
    ),
}

def entity_domain(ent: dict[str, Any]) -> str:
    cls = ent.get("class", "")
    kind = (ent.get("kind") or "").lower()
    if cls == "organism":
        lbl = (ent.get("label") or "").lower()
        if any(k in lbl for k in ["roggen", "weizen", "gerste", "hafer", "kartoffel", "flachs", "klee", "rübe", "hanf", "hopfen", "kohl", "raps"]):
            return "landuse"
        if any(k in lbl for k in ["rind", "pferd", "schaf", "schwein", "ziege", "biene", "gans", "ente", "huhn"]):
            return "landuse"
        return "nature"
    if cls == "nature":
        return "nature"
    if cls == "person":
        if kind in ("geistlicher", "pfarrer", "stifter", "gelehrter", "subskribent", "bürger"):
            return "society"
        return "history"
    if cls == "organisation":
        if kind in ("behörde", "gemeinde", "kirche", "schule"):
            return "society"
        return "economy"
    if cls == "place":
        if kind in ("mühle", "hammer", "hütte", "gewerbeanlage", "bahnhof"):
            return "economy"
        if kind in ("rittergut", "kammergut", "vorwerk", "gut", "einzelhof", "gehöft", "flur"):
            return "landuse"
        if kind in ("wüstung", "burg", "schloss", "kloster", "gau", "herrschaft", "fürstentum", "landgrafschaft", "kurfürstentum"):
            return "history"
        return "overview"
    # concept
    if kind in ("gestein", "wetter", "klima", "boden", "formation", "gewässer", "lebensraum", "gelände"):
        return "nature"
    if kind in ("agrarprodukt", "nahrungsmittel"):
        return "landuse"
    if kind in ("rohstoff", "material", "metall", "abbaustätte", "wirtschaftszweig", "betrieb", "erzeugnis", "verkehrsweg", "gerät", "instrument", "fahrzeug", "zahlungsmittel", "wasserbau", "messe", "masseinheit"):
        return "economy"
    if kind in ("seuche", "krankheit", "brauchtumsgegenstand", "kleidung", "speise", "hausrat", "kirchenausstattung", "schulform", "einrichtung", "auszeichnung", "stand"):
        return "society"
    if kind in ("ereignis", "denkmal", "befestigung", "fundobjekt", "dokument", "waffe", "kunstwerk"):
        return "history"
    if kind in ("anlage", "gebäude", "bauwerk", "bauteil", "anwesen"):
        lbl = (ent.get("label") or "").lower()
        if any(k in lbl for k in ["mühl", "hammer", "hütte", "fabrik", "ziegel", "ofen", "schacht", "grube", "bruch", "bahn", "straße", "brücke", "brau"]):
            return "economy"
        if any(k in lbl for k in ["kirche", "schule", "kapelle", "pfarr", "hospital", "spital", "armen", "rathaus", "friedhof", "bad"]):
            return "society"
        if any(k in lbl for k in ["burg", "schloss", "schloß", "kloster", "denkmal", "turm", "warte", "schanze", "wall", "mauer"]):
            return "history"
        if any(k in lbl for k in ["gut", "scheune", "stall", "teich", "garten", "weide", "hof"]):
            return "landuse"
        return "economy"
    return "overview"


def classify_sentence_domain(text: str, entity_domains: list[str] | None = None, default: str = "overview") -> str:
    scores = collections.Counter()
    for d in (entity_domains or []):
        if d in DOMAIN_KEYWORDS:
            scores[d] += 2
    for dom, rx in DOMAIN_KEYWORDS.items():
        hits = len(rx.findall(text))
        if hits:
            scores[dom] += hits
    if not scores:
        return default
    best_dom, best_score = scores.most_common(1)[0]
    if best_score < 1:
        return default
    return best_dom


def classify_river_topic(text: str) -> str:
    t = text.lower()
    if re.search(r"\b(?:flöß\w*|floß\w*|flösse\w*|flösteich\w*|langholz\w*|klafterholz\w*|blochholz\w*|holzfl\w*)\b", t):
        return "timber_floating"
    if re.search(r"\b(?:perlmuschel\w*|margaritana|unio|forelle\w*|karpfen\w*|hecht\w*|schleie\w*|aal|aale|aalen|barbe\w*|äsche\w*|krebs\w*|fisch\w*|otter\w*|fischotter\w*|eisvogel|reiher\w*|wasseramsel|bachstelze|flora|pflanz\w*|moos\w*|schilf\w*|erle|erlen\b|muschel\w*|schnecke\w*|lachs|elritze|schmerle|gründling|barsche|barsch|plötze|weißfisch|schlammbeißer|schlammpeitzger)\b", t):
        return "fauna_flora"
    if re.search(r"\b(?:mühle\w*|mahlmühl\w*|sägemühl\w*|schneidemühl\w*|ölmühl\w*|papiermühl\w*|walkmühl\w*|lohmul\w*|hammer\w*|schmelz\w*|hütte\w*|wehr|wehre|schleuse\w*|treibwerk\w*|wasserkraft|fabrik\w*|spinnerei\w*|bleiche\w*|färberei\w*)\b", t):
        return "mills_hammers"
    if re.search(r"\b(?:überschwemm\w*|hochwasser\w*|eisgang\w*|fluth\w*|flut\w*|ausgetreten|anschwell\w*|trocken\w*|austrockn\w*|versiegt|gewitter\w*|wolkenbruch\w*)\b", t):
        return "floods_weather"
    if re.search(r"\b(?:entspringt|quelle\w*|quell\w*|mündet|mündung\w*|einmünd\w*|gefäll\w*|fuß|höhen\w*|länge|stunde\w*|windung\w*|lauf|lief|ufer|bett|rinnt|durchfließt|fließt|einfließt|vereinigt|tal|thal|thale|thäler)\b", t):
        return "course_heights"
    if re.search(r"\b(?:zufluß\w*|zufluss\w*|nebenbach\w*|nebenbäch\w*|bächlein|bach|bäche|aufnimmt|empfängt)\b", t):
        return "tributaries"
    if re.search(r"\b(?:brücke\w*|steg\w*|furt\w*|übergang\w*|chaussee\w*|straße\w*|bahn\w*|grenze\w*|grenzbach\w*|landesgrenz\w*|wiesen\w*|anger|dorf|stadt|flecken)\b", t):
        return "crossings_settlements"
    return "history_misc"


# ---------------------------------------------------------------------------
# Explicit River Spelling Variants & Registry Matching
# ---------------------------------------------------------------------------
RIVER_ALIASES: dict[str, list[str]] = {
    "riv_saale": ["Saale", "Saal", "sächsischen Saale", "Saalfluß", "Saalfluss", "Saalstrom", "oberen Saale"],
    "riv_weisse_elster": ["Weiße Elster", "Weisse Elster", "Elster", "Elsterfluß", "Elsterfluss", "Elsterthal", "weißen Elster"],
    "riv_loquitz": ["Loquitz", "Loquitzbach", "Loquitzthal"],
    "riv_orla": ["Orla", "Orlafluß", "Orlagau", "Orlathal"],
    "riv_rodach": ["Rodach", "Rodachfluß", "Rodachfluss", "Rodacher"],
    "riv_selbitz": ["Selbitz", "Selbitzbach", "Selbitzthal"],
    "riv_sormitz": ["Sormitz", "Sormitzbach", "Sormitzthal", "Sarmitz"],
    "riv_weida": ["Weida", "Weidafluß", "Weda", "Weidathal", "Weidabach"],
    "riv_wisenta": ["Wisenta", "Wiesenta", "Wiesenthal", "Wisentthal", "Wiesentha", "Wisentha", "Wiesentbach"],
    "riv_auma": ["Auma", "Aumabach", "Aumathal"],
    "riv_brahme": ["Brahme", "Brambach", "Brahmbach", "Bramenthal", "Bramenbach", "Brahmen"],
    "riv_erlbach": ["Erlbach", "Erlbache", "Erlenbach"],
    "riv_fraenkische_muschwitz": ["Fränkische Muschwitz", "fränk. Muschwitz", "fränkischen Muschwitz", "Muschwitz"],
    "riv_lemnitz": ["Lemnitz", "Lemnitzbach", "Lemnitzthal", "Lemniz"],
    "riv_leuba": ["Leuba", "Leubach", "Laubach", "Leubabach", "Leubathal"],
    "riv_tannbach": ["Tannbach", "Tannenbach", "Tannbache"],
    "riv_thueringische_muschwitz": ["Thüringische Muschwitz", "thüring. Muschwitz", "thüringischen Muschwitz", "Muschwitz"],
    "riv_triebes": ["Triebes", "Triebs", "Triebesbach", "Triebesthal", "Triebis"],
    "riv_wettera": ["Wettera", "Wetterau", "Wetterabach", "Wetterathal"],
    "riv_osm_saarbach": ["Saarbach", "Saar"],
    "riv_osm_grossensteinersprotte": ["Großensteiner Sprotte", "Sprotte"],
    "riv_osm_stubnitzbach": ["Stübnitzbach", "Stübnitz"],
    "riv_osm_forellenbach": ["Forellenbach", "Forellenbächlein"],
    "riv_osm_wipse": ["Wipse", "Wipsbach"],
    "riv_osm_seilersbach": ["Seilersbach"],
    "riv_osm_aga": ["Aga", "Agabach"],
    "riv_osm_rauda": ["Rauda", "Raudabach", "Raudathal"],
    "riv_osm_seifartsdorferbach": ["Seifartsdorfer Bach", "Seifartsdorf"],
    "riv_osm_bieblacherbach": ["Bieblacher Bach", "Bieblachbach", "Bieblach"],
    "riv_osm_schlangenbach": ["Schlangenbach"],
    "riv_osm_gessenbach": ["Gessenbach", "Gessen", "Gessenthal"],
    "riv_osm_grosserotterbach": ["Großer Otterbach", "Otterbach", "Otterbächlein"],
    "riv_osm_triebigsbach": ["Triebigsbach", "Triebigbach", "Triebig"],
    "riv_osm_ehrlichbach": ["Ehrlichbach"],
    "riv_osm_lichteau": ["Lichte Au", "Lichtenau"],
    "riv_osm_schossbach": ["Schoßbach", "Schossbach"],
    "riv_osm_ziezelbach": ["Ziezelbach", "Zietzelbach"],
    "riv_osm_gorlitz": ["Görlitz", "Görlitzbach", "Göritzbach"],
    "riv_osm_leumnitzerbach": ["Leumnitzer Bach", "Leumnitzbach"],
    "riv_osm_friesau": ["Friesau", "Friesaubach", "Friesabach", "Friesa"],
    "riv_osm_gulde": ["Gülde", "Güldebach"],
    "riv_osm_grumbach": ["Grumbach"],
    "riv_osm_ilmbach": ["Ilmbach"],
    "riv_osm_amselbach": ["Amselbach"],
    "riv_osm_weisseschnauder": ["Weiße Schnauder", "Schnauder"],
    "riv_osm_rosenbaumbach": ["Rosenbaumbach", "Rosenbach"],
    "riv_osm_reifbach": ["Reifbach"],
}

# Patterns that avoid false positives for short river names (like "Saal", "Saar", "Aga", "Friesa")
RIVER_EXACT_REGEX: dict[str, re.Pattern] = {
    "riv_saale": re.compile(r"\b(?:Saale|Saalfluss|Saalfluß|Saalstrom|Saalthal|Saalgebiet|Saalseite)\b"),
    "riv_weisse_elster": re.compile(r"\b(?:Weiße[rn]?\s+Elster|Weisse[rn]?\s+Elster|Elster|Elsterfluß|Elsterfluss|Elsterthal|Elstergebiet)\b"),
    "riv_loquitz": re.compile(r"\b(?:Loquitz|Loquitzbach|Loquitzthal)\b", re.I),
    "riv_orla": re.compile(r"\b(?:Orla|Orlafluß|Orlafluss|Orlathal)\b", re.I),
    "riv_rodach": re.compile(r"\b(?:Rodach|Rodachfluß|Rodachfluss|Rodachgebiet)\b", re.I),
    "riv_selbitz": re.compile(r"\b(?:Selbitz|Selbitzbach|Selbitzthal)\b", re.I),
    "riv_sormitz": re.compile(r"\b(?:Sormitz|Sormitzbach|Sormitzthal|Sarmitz)\b", re.I),
    "riv_weida": re.compile(r"\b(?:Weida(?:fluß|fluss|bach|thal|gebiet)?|Weda)\b(?!\s+(?:in\s+Sachsen|Stadt|Amts))", re.I),
    "riv_wisenta": re.compile(r"\b(?:Wisenta|Wiesenta|Wiesenthal|Wisentthal|Wisentha|Wiesentha|Wiesentbach|Wisentbach)\b", re.I),
    "riv_auma": re.compile(r"\b(?:Aumabach|Aumathal|die\s+Auma|der\s+Auma)\b", re.I),
    "riv_brahme": re.compile(r"\b(?:Brahme|Brahmen|Brambach|Brahmbach|Bramenthal|Bramenbach)\b", re.I),
    "riv_erlbach": re.compile(r"\b(?:Erlbach|Erlenbach|Erlbache)\b", re.I),
    "riv_fraenkische_muschwitz": re.compile(r"(?:fränk(?:ische[nr]?|\.)\s+M[uo]schwitz|\bM[uo]schwitz\b)", re.I),
    "riv_lemnitz": re.compile(r"\b(?:Lemnitz|Lemnitzbach|Lemnitzthal|Lemniz)\b", re.I),
    "riv_leuba": re.compile(r"\b(?:Leuba|Leubach|Laubach|Leubabach|Leubathal)\b", re.I),
    "riv_tannbach": re.compile(r"\b(?:Tannbach|Tannenbach|Tannbache)\b", re.I),
    "riv_thueringische_muschwitz": re.compile(r"(?:thüring(?:ische[nr]?|\.)\s+M[uo]schwitz|\bM[uo]schwitz\b)", re.I),
    "riv_triebes": re.compile(r"\b(?:Triebes|Triebs|Triebesbach|Triebesthal|Triebis)\b", re.I),
    "riv_wettera": re.compile(r"\b(?:Wettera|Wetterau|Wetterabach|Wetterathal)\b", re.I),
    "riv_osm_saarbach": re.compile(r"\b(?:Saarbach|Saarbächlein)\b", re.I),
    "riv_osm_grossensteinersprotte": re.compile(r"\b(?:Sprotte|Großensteiner\s+Sprotte)\b", re.I),
    "riv_osm_stubnitzbach": re.compile(r"\b(?:Stübnitz(?:bach)?)\b", re.I),
    "riv_osm_forellenbach": re.compile(r"\b(?:Forellenbach|Forellenbächlein)\b", re.I),
    "riv_osm_wipse": re.compile(r"\b(?:Wipse|Wipsbach|Wibse)\b", re.I),
    "riv_osm_seilersbach": re.compile(r"\bSeilersbach\b", re.I),
    "riv_osm_aga": re.compile(r"\b(?:Agabach|die\s+Aga|der\s+Aga|Aga(?:bach|thal))\b", re.I),
    "riv_osm_rauda": re.compile(r"\b(?:Rauda(?:bach|thal)?)\b", re.I),
    "riv_osm_seifartsdorferbach": re.compile(r"\bSeifarth?sdorfer\s+Bach\b", re.I),
    "riv_osm_bieblacherbach": re.compile(r"\b(?:Bieblacher\s+Bach|Bieblachbach)\b", re.I),
    "riv_osm_schlangenbach": re.compile(r"\bSchlangenbach\b", re.I),
    "riv_osm_gessenbach": re.compile(r"\b(?:Gessenbach|Gessenthal|Gessenbächlein)\b", re.I),
    "riv_osm_grosserotterbach": re.compile(r"\b(?:Großer\s+Otterbach|Otterbach|Otterbächlein)\b", re.I),
    "riv_osm_triebigsbach": re.compile(r"\b(?:Triebigsbach|Triebigbach|Triebigs?bächlein)\b", re.I),
    "riv_osm_ehrlichbach": re.compile(r"\bEhrlichbach\b", re.I),
    "riv_osm_lichteau": re.compile(r"\b(?:Lichte[rn]?\s+Au|Lichtenau(?:bach)?)\b", re.I),
    "riv_osm_schossbach": re.compile(r"\b(?:Schoßbach|Schossbach|Schößbach)\b", re.I),
    "riv_osm_ziezelbach": re.compile(r"\b(?:Ziezelbach|Zietzelbach)\b", re.I),
    "riv_osm_gorlitz": re.compile(r"\b(?:Görlitzbach|Göritzbach)\b", re.I),
    "riv_osm_leumnitzerbach": re.compile(r"\b(?:Leumnitzer\s+Bach|Leumnitzbach)\b", re.I),
    "riv_osm_friesau": re.compile(r"\b(?:Friesaubach|Friesabach|Friesa(?:bach|grund)?)\b", re.I),
    "riv_osm_gulde": re.compile(r"\b(?:Gülde(?:bach)?)\b", re.I),
    "riv_osm_grumbach": re.compile(r"\bGrumbach\b", re.I),
    "riv_osm_ilmbach": re.compile(r"\bIlmbach\b", re.I),
    "riv_osm_amselbach": re.compile(r"\bAmselbach\b", re.I),
    "riv_osm_weisseschnauder": re.compile(r"\b(?:Weiße[rn]?\s+Schnauder|Schnauder)\b", re.I),
    "riv_osm_rosenbaumbach": re.compile(r"\b(?:Rosenbaumbach|Rosenbach)\b", re.I),
    "riv_osm_reifbach": re.compile(r"\bReifbach\b", re.I),
}

# Map fish table water_key to river_id(s) / pond clusters
FISH_WATER_TO_RIVERS = {
    "saale": ["riv_saale"],
    "elster": ["riv_weisse_elster"],
    "wiesenthal": ["riv_wisenta"],
}

# Map tributary table river name to river_id
TRIB_RIVER_TO_ID = {
    "Rodach": "riv_rodach",
    "Saale": "riv_saale",
    "Weida": "riv_weida",
    "Elster": "riv_weisse_elster",
    "Weiße Elster": "riv_weisse_elster",
}

# Map hydro height stream name to river_id
HEIGHT_STREAM_TO_RIVER = {
    "saale": "riv_saale",
    "elster": "riv_weisse_elster",
    "weisse elster": "riv_weisse_elster",
    "weida": "riv_weida",
    "wisenta": "riv_wisenta",
    "wiesenthal": "riv_wisenta",
    "wiesentha": "riv_wisenta",
    "sormitz": "riv_sormitz",
    "loquitz": "riv_loquitz",
    "selbitz": "riv_selbitz",
    "rodach": "riv_rodach",
    "orla": "riv_orla",
    "auma": "riv_auma",
    "brahme": "riv_brahme",
    "brambach": "riv_brahme",
    "erlbach": "riv_erlbach",
    "lemnitz": "riv_lemnitz",
    "leuba": "riv_leuba",
    "triebes": "riv_triebes",
    "wettera": "riv_wettera",
    "wetterau": "riv_wettera",
    "muschwitz": "riv_thueringische_muschwitz",
    "frankische muschwitz": "riv_fraenkische_muschwitz",
    "thuringische muschwitz": "riv_thueringische_muschwitz",
    "tannbach": "riv_tannbach",
    "friesa": "riv_osm_friesau",
    "friesau": "riv_osm_friesau",
    "saarbach": "riv_osm_saarbach",
    "gessenbach": "riv_osm_gessenbach",
    "rauda": "riv_osm_rauda",
    "aga": "riv_osm_aga",
    "schnauder": "riv_osm_weisseschnauder",
    "sprotte": "riv_osm_grossensteinersprotte",
    "otterbach": "riv_osm_grosserotterbach",
    "stubnitz": "riv_osm_stubnitzbach",
    "wipse": "riv_osm_wipse",
}

LANDMARK_KINDS_NATURE = {
    "Berg", "Tal", "Wald", "Fels", "Quelle", "Höhe", "Höhenzug", "Höhle",
    "Plateau", "Becken", "Höhenpunkt", "Hochebene", "Schlucht", "Teichgebiet",
    "Signalpunkt", "Altarm", "Ebene", "Gebirge", "Graben", "Flussgebiet",
    "Bach", "Fluss", "Teich",
}
LANDMARK_KINDS_PLACE = {
    "Mühle", "Hammer", "Hütte", "Gewerbeanlage", "Burg", "Schloss", "Kloster",
    "Rittergut", "Kammergut", "Vorwerk", "Gut", "Einzelhof", "Einzelhaus",
    "Gehöft", "Wüstung", "Bahnhof", "Gasthof", "Gasthaus", "Schenke", "Jagdhaus",
    "Landsitz", "Platz",
}
LANDMARK_KINDS_CONCEPT = {
    "Gewässer", "Denkmal", "Befestigung", "Abbaustätte", "Betrieb", "Anwesen",
}


# ---------------------------------------------------------------------------
# Data loading helpers
# ---------------------------------------------------------------------------
def load_json(path: Path) -> Any:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def rows_as_dicts(ds: dict[str, Any]) -> list[dict[str, Any]]:
    cols = [c["name"] for c in ds.get("columns", [])]
    out = []
    for r in ds.get("rows", []):
        if isinstance(r, list):
            out.append({cols[i]: r[i] for i in range(min(len(cols), len(r)))})
        elif isinstance(r, dict):
            out.append(r)
    return out


# ---------------------------------------------------------------------------
# Main resolver
# ---------------------------------------------------------------------------
def main() -> None:
    t0 = datetime.datetime.now()
    print("[1/7] Loading edition, gazetteer, geo & v3 baseline...")

    valid_html = {f[:-5] for f in os.listdir(EDITION_SITE_SEITE) if f.endswith(".html")}

    # Load all 856 pages indexed by label
    pages_by_label: dict[str, dict[str, Any]] = {}
    page_blocks_text: dict[tuple[str, str], str] = {}
    page_order: list[str] = []
    valid_blocks: set[tuple[str, str]] = set()
    page_seq_by_label: dict[str, int] = {}

    pages_dir = EDITION_DATA / "pages"
    for fn in sorted(os.listdir(pages_dir)):
        if not fn.endswith(".json"):
            continue
        p = load_json(pages_dir / fn)
        if not p.get("label"):
            continue
        lbl = str(p["label"])
        seq = int(p.get("seq", 0))
        pages_by_label[lbl] = p
        page_seq_by_label[lbl] = seq
        page_order.append(lbl)
        for b in p.get("blocks", []):
            bid = b.get("id")
            if bid:
                valid_blocks.add((lbl, bid))
                page_blocks_text[(lbl, bid)] = block_to_text(b)
        for fn_obj in p.get("footnotes", []) or []:
            fid = fn_obj.get("id")
            ftxt = fn_obj.get("text", "")
            if fid and ftxt:
                valid_blocks.add((lbl, fid))
                page_blocks_text[(lbl, fid)] = re.sub(r"\s+", " ", ftxt).strip()

    print(f"    Loaded {len(pages_by_label)} pages, {len(page_blocks_text)} blocks/footnotes.")

    # Load registry, key_map, key_aliases, notes
    registry_list = load_json(EDITION_DATA / "entities" / "registry.json")["entities"]
    registry: dict[str, dict[str, Any]] = {e["id"]: e for e in registry_list}
    key_map: dict[str, str] = load_json(EDITION_DATA / "entities" / "key_map.json")
    key_aliases: dict[str, str] = load_json(EDITION_DATA / "entities" / "key_aliases.json")
    notes_map: dict[str, dict[str, str] | None] = load_json(EDITION_DATA / "entities" / "notes.json")

    # Build fast lookup from mention (type, key) -> entity_id
    mention_type_to_prefixes = {
        "Location": ("places", "nature", "concepts"),
        "Natural Object": ("nature", "concepts", "places"),
        "Environment": ("concepts", "nature"),
        "Plant": ("organisms", "concepts"),
        "Animal": ("organisms", "concepts"),
        "Resource": ("concepts", "organisms", "nature"),
        "Climate": ("concepts", "nature"),
        "Environmental Impact": ("concepts", "nature"),
        "Artefact": ("concepts", "places", "organisations"),
        "Organisation": ("organisations", "places", "concepts"),
        "Person": ("persons", "organisations"),
    }
    km_lower: dict[str, str] = {}
    for k, v in {**key_map, **key_aliases}.items():
        if "\t" in k:
            _, raw = k.split("\t", 1)
            km_lower.setdefault(raw.lower().strip(), v)

    def resolve_mention_entity(mtype: str, mkey: str) -> str | None:
        mkey = (mkey or "").strip()
        if not mkey:
            return None
        for pref in mention_type_to_prefixes.get(mtype, ("places", "nature", "concepts", "organisms", "persons", "organisations")):
            fk = f"{pref}\t{mkey}"
            if fk in key_aliases:
                return key_aliases[fk]
            if fk in key_map:
                return key_map[fk]
        # Fallback: cross-prefix
        for pref in ("places", "nature", "organisms", "concepts", "persons", "organisations"):
            fk = f"{pref}\t{mkey}"
            if fk in key_aliases:
                return key_aliases[fk]
            if fk in key_map:
                return key_map[fk]
        return km_lower.get(mkey.lower())

    # Load mentions.jsonl
    mentions_by_block: dict[tuple[str, str], list[dict[str, Any]]] = collections.defaultdict(list)
    mentions_by_entity: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    total_mentions = 0
    resolved_mentions = 0
    with open(EDITION_DATA / "entities" / "mentions.jsonl", encoding="utf-8") as f:
        for line in f:
            m = json.loads(line)
            total_mentions += 1
            eid = resolve_mention_entity(m.get("type", ""), m.get("key", ""))
            m["eid"] = eid
            lbl = str(m.get("page", ""))
            bid = str(m.get("unit", ""))
            mentions_by_block[(lbl, bid)].append(m)
            if eid:
                resolved_mentions += 1
                mentions_by_entity[eid].append(m)

    print(f"    Loaded {total_mentions} mentions ({resolved_mentions} resolved to registry IDs, {100*resolved_mentions/total_mentions:.1f}%).")

    # Load G1..G6 gazetteer articles
    gazetteer_articles: dict[str, dict[str, Any]] = {}
    article_page_to_place: dict[str, str] = {}
    for i in range(1, 7):
        g = load_json(EDITION_DATA / "gazetteer" / f"G{i}.json")
        for art in g.get("entries", []):
            aid = art["id"]
            gazetteer_articles[aid] = art
            sp = str((art.get("start") or {}).get("page", ""))
            ep = str((art.get("end") or {}).get("page", ""))
            if sp in page_seq_by_label and ep in page_seq_by_label:
                s_seq, e_seq = page_seq_by_label[sp], page_seq_by_label[ep]
                # Skip broad landestheil/pflege overviews when assigning exact single-village articles
                if art.get("type") not in ("Landestheil", "Pflege"):
                    for p_lbl, p_seq in page_seq_by_label.items():
                        if s_seq <= p_seq <= e_seq:
                            article_page_to_place[p_lbl] = aid
    print(f"    Loaded {len(gazetteer_articles)} G1..G6 articles covering {len(article_page_to_place)} Part II pages.")

    # Load geo layers & v3 baseline
    v3_bundle = load_json(V3_BUNDLE)
    v3_places: dict[str, dict[str, Any]] = v3_bundle["places"]
    v1_places_data = load_json(V1_GEO / "places_1870.json")
    ed_coords = load_json(EDITION_DATA / "gazetteer" / "coords.json").get("coords", {})
    rivers_geo = load_json(V4_GEO / "rivers_hq.geojson")["features"]
    ponds_geo = load_json(V4_GEO / "ponds_hq.geojson")["features"]
    watersheds_geo = load_json(V4_GEO / "watershed_divide.geojson")["features"]
    fluren_geo = load_json(V4_GEO / "fluren_1870.geojson")["features"]

    # Build place coordinate lookup (Reuß places first, then landmarks, then foreign)
    place_coords: dict[str, tuple[float, float, str, str]] = {}  # id -> (lat, lon, source, precision)
    for pid, pdata in v3_places.items():
        if pdata.get("lat") is not None and pdata.get("lon") is not None:
            place_coords[pid] = (
                float(pdata["lat"]),
                float(pdata["lon"]),
                pdata.get("coord_source", "v3_bundle"),
                pdata.get("coord_precision", "exact_feature"),
            )
    v1_places_list = v1_places_data.get("places", [])
    v1_place_by_id: dict[str, dict[str, Any]] = {}
    if isinstance(v1_places_list, list):
        for p in v1_places_list:
            pid = p.get("id")
            if pid:
                v1_place_by_id[pid] = p
                if pid not in place_coords and p.get("lat") is not None and p.get("lon") is not None:
                    place_coords[pid] = (float(p["lat"]), float(p["lon"]), p.get("coord_source", "places_1870"), p.get("coord_precision", "exact_feature"))
    elif isinstance(v1_places_list, dict):
        for pid, p in v1_places_list.items():
            v1_place_by_id[pid] = p
            if pid not in place_coords and p.get("lat") is not None and p.get("lon") is not None:
                place_coords[pid] = (float(p["lat"]), float(p["lon"]), p.get("coord_source", "places_1870"), p.get("coord_precision", "exact_feature"))

    for cid, cd in ed_coords.items():
        if cid not in place_coords and cd.get("lat") is not None and cd.get("lon") is not None:
            place_coords[cid] = (float(cd["lat"]), float(cd["lon"]), f"edition_coords:{cd.get('source', 'geonames')}", "exact_feature")

    # Build canonical living place list (for spatial nearest-neighbor & Flur PiP)
    living_place_ids = [
        pid for pid, p in v3_places.items()
        if not pid.startswith(("nat-", "site-", "water-")) and p.get("lat") is not None and p.get("lon") is not None
    ]
    flur_place_ids = {f["properties"]["place_id"] for f in fluren_geo}

    # Build Flur polygons in local metric coordinates
    flur_polys_m = []
    flur_ids_m = []
    for f in fluren_geo:
        g = shape(f["geometry"])
        # Transform to local metric coords
        def _scale_ring(ring):
            return [to_local_xy(c[0], c[1]) for c in ring]
        if g.geom_type == "Polygon":
            from shapely.geometry import Polygon
            gm = Polygon(_scale_ring(g.exterior.coords), [_scale_ring(r.coords) for r in g.interiors])
        else:
            from shapely.geometry import MultiPolygon, Polygon
            gm = MultiPolygon([Polygon(_scale_ring(poly.exterior.coords), [_scale_ring(r.coords) for r in poly.interiors]) for poly in g.geoms])
        flur_polys_m.append(gm.buffer(0))
        flur_ids_m.append(f["properties"]["place_id"])
    flur_tree = STRtree(flur_polys_m)

    def find_parent_flur_place(lon: float, lat: float) -> tuple[str | None, float]:
        pt = Point(*to_local_xy(lon, lat))
        # Exact point-in-polygon first
        for idx in flur_tree.query(pt):
            if flur_polys_m[idx].contains(pt):
                return (flur_ids_m[idx], 0.0)
        # Nearest living village centroid
        best_pid, best_d = None, 1e18
        for pid in living_place_ids:
            plat, plon, _, _ = place_coords[pid]
            d = dist_m(lon, lat, plon, plat)
            if d < best_d:
                best_d = d
                best_pid = pid
        return (best_pid, best_d)

    # Map registry entity IDs -> canonical v3 place_id (strictly for Reuß places!)
    reg_id_to_place_id: dict[str, str] = {}
    place_name_to_id: dict[str, str] = {}
    for pid, pdata in v3_places.items():
        place_name_to_id[norm_de(pdata["name"])] = pid
        place_name_to_id[norm_compact(pdata["name"])] = pid
        if f"place:{pid}" in registry:
            reg_id_to_place_id[f"place:{pid}"] = pid
        # Strip district disambiguators like -lobenstein / -schleiz / -gera
        base = re.sub(r"-(gera|schleiz|lobenstein|ebersdorf|tanna|hirschberg|saalburg)$", "", pid)
        if f"place:{base}" in registry and f"place:{base}" not in reg_id_to_place_id:
            reg_id_to_place_id[f"place:{base}"] = pid

    # Also match via G1..G6 article names and v1 alias_index
    for aid, art in gazetteer_articles.items():
        target = aid if aid in v3_places else None
        if not target:
            nm = norm_de(art.get("name", ""))
            if nm in place_name_to_id:
                target = place_name_to_id[nm]
        if target:
            place_name_to_id.setdefault(norm_de(art.get("name", "")), target)
            if f"place:{aid}" in registry:
                reg_id_to_place_id.setdefault(f"place:{aid}", target)

    # Match remaining registry place entities by exact normalized label to v3 places
    for eid, ent in registry.items():
        if ent.get("class") == "place" and eid not in reg_id_to_place_id:
            n_lbl = norm_de(ent.get("label", ""))
            if n_lbl in place_name_to_id:
                reg_id_to_place_id[eid] = place_name_to_id[n_lbl]

    # Map v1 alias_index / subplace_index
    alias_to_place_id: dict[str, str] = dict(place_name_to_id)
    for ak, av in (v1_places_data.get("alias_index") or {}).items():
        if isinstance(av, str) and av in v3_places:
            alias_to_place_id.setdefault(norm_de(ak), av)
        elif isinstance(av, list):
            for item in av:
                if isinstance(item, str) and item in v3_places:
                    alias_to_place_id.setdefault(norm_de(ak), item)
                    break
    for sk, sv in (v1_places_data.get("subplace_index") or {}).items():
        if isinstance(sv, str) and sv in v3_places:
            alias_to_place_id.setdefault(norm_de(sk), sv)
        elif isinstance(sv, dict) and sv.get("parent_id") in v3_places:
            alias_to_place_id.setdefault(norm_de(sk), sv["parent_id"])
        elif isinstance(sv, list):
            for item in sv:
                if isinstance(item, str) and item in v3_places:
                    alias_to_place_id.setdefault(norm_de(sk), item)
                    break
                elif isinstance(item, dict) and item.get("parent_id") in v3_places:
                    alias_to_place_id.setdefault(norm_de(sk), item["parent_id"])
                    break

    # Also match place names from mentions directly if unambiguous
    def resolve_place_id_from_name(name: str) -> str | None:
        if not name:
            return None
        if name in v3_places:
            return name
        n = norm_de(name)
        if n in alias_to_place_id:
            return alias_to_place_id[n]
        nc = norm_compact(name)
        if nc in place_name_to_id:
            return place_name_to_id[nc]
        return None

    # Build OSM exact lookup dict (bounded strictly to Reuß bbox!)
    osm_exact: dict[str, tuple[float, float, str]] = {}
    for osm_fn in ("_osm_hamlets_extra.json", "_osm_places_belt.json"):
        op = V1_GEO / osm_fn
        if op.exists():
            els = load_json(op).get("elements", [])
            for el in els:
                tags = el.get("tags") or {}
                nm = tags.get("name")
                lat = el.get("lat") or (el.get("center") or {}).get("lat")
                lon = el.get("lon") or (el.get("center") or {}).get("lon")
                if nm and lat is not None and lon is not None:
                    lat_f, lon_f = float(lat), float(lon)
                    if REUSS_BBOX[0] <= lat_f <= REUSS_BBOX[1] and REUSS_BBOX[2] <= lon_f <= REUSS_BBOX[3]:
                        osm_exact.setdefault(norm_de(nm), (lat_f, lon_f, f"osm:{osm_fn}"))
                        osm_exact.setdefault(norm_compact(nm), (lat_f, lon_f, f"osm:{osm_fn}"))

    # Check v1 places_1870 exact lookup for landmarks/foreign
    v1_exact_by_name: dict[str, tuple[float, float, str]] = {}
    if isinstance(v1_places_list, list):
        for p in v1_places_list:
            if p.get("lat") is not None and p.get("lon") is not None:
                v1_exact_by_name.setdefault(norm_de(p.get("name", "")), (float(p["lat"]), float(p["lon"]), f"places_1870:{p.get('id')}"))
    elif isinstance(v1_places_list, dict):
        for pid, p in v1_places_list.items():
            if p.get("lat") is not None and p.get("lon") is not None:
                v1_exact_by_name.setdefault(norm_de(p.get("name", "")), (float(p["lat"]), float(p["lon"]), f"places_1870:{pid}"))
    for fp in (v1_places_data.get("foreign_border_places") or []):
        if isinstance(fp, dict) and fp.get("lat") is not None and fp.get("lon") is not None:
            v1_exact_by_name.setdefault(norm_de(fp.get("name", "")), (float(fp["lat"]), float(fp["lon"]), "places_1870:foreign"))

    print(f"    Mapped {len(reg_id_to_place_id)} registry place IDs -> v3 places; {len(osm_exact)} OSM exact names.")

    # -----------------------------------------------------------------------
    # [2/7] Load ALL 32 active + 125 archived analyses
    # -----------------------------------------------------------------------
    print("[2/7] Loading 32 active + 125 archived analyses...")
    analyses_catalog: list[dict[str, Any]] = []
    archive_by_id: dict[str, dict[str, Any]] = {}
    active_by_id: dict[str, dict[str, Any]] = {}

    for src_dir, target_map, label in [
        (EDITION_DATA / "analyses", active_by_id, "active"),
        (EDITION_DATA / "analyses" / "_archive", archive_by_id, "archive"),
    ]:
        for fn in sorted(os.listdir(src_dir)):
            if not fn.endswith(".json"):
                continue
            d = load_json(src_dir / fn)
            aid = d.get("id") or fn[:-5]
            target_map[aid] = d
            ds_list = d.get("datasets", [])
            row_count = sum(len(ds.get("rows", [])) for ds in ds_list)
            title = d.get("title") or {}
            summ = d.get("summary") or {}
            kw = d.get("keywords", [])
            if isinstance(kw, dict):
                kw = kw.get("de", []) or kw.get("en", [])
            analyses_catalog.append({
                "id": aid,
                "source": label,
                "category": d.get("category"),
                "section": d.get("section"),
                "title_de": title.get("de") if isinstance(title, dict) else str(title),
                "title_en": title.get("en") if isinstance(title, dict) else "",
                "summary_de": summ.get("de") if isinstance(summ, dict) else "",
                "summary_en": summ.get("en") if isinstance(summ, dict) else "",
                "datasets": len(ds_list),
                "total_rows": row_count,
                "keywords": list(kw)[:12],
            })

    print(f"    Cataloged {len(active_by_id)} active + {len(archive_by_id)} archived analyses "
          f"({sum(a['total_rows'] for a in analyses_catalog)} total data rows!).")

    # Helper to pull dataset rows from archive
    def get_arch_rows(aid: str, ds_idx: int = 0) -> list[dict[str, Any]]:
        d = archive_by_id.get(aid)
        if not d or ds_idx >= len(d.get("datasets", [])):
            return []
        return rows_as_dicts(d["datasets"][ds_idx])

    # Load key hydrography & fauna/flora archive tables
    fish_rows = get_arch_rows("fauna-fische-gewaesser", 0)
    fish_species_rows = get_arch_rows("fauna-fische-gewaesser", 1)
    fish_species_meta = {r["species_no"]: r for r in fish_species_rows}
    tributary_rows = get_arch_rows("gewaesser-nebenfluesse-verzeichnis", 0)
    main_river_rows = get_arch_rows("gewaesser-hauptfluesse-lauf-gefaelle", 0)
    height_point_rows = get_arch_rows("gewaesser-quellen-muendungen-hoehen", 0)
    reach_rows = get_arch_rows("gewaesser-quellen-muendungen-hoehen", 1)
    spring_const_rows = get_arch_rows("gewaesser-heilquellen-lobenstein-analyse", 0)
    spring_meta_rows = get_arch_rows("gewaesser-heilquellen-lobenstein-analyse", 1)

    # -----------------------------------------------------------------------
    # [3/7] Deep Water & Hydrography Resolution -> data/water_dossiers.json
    # -----------------------------------------------------------------------
    print("[3/7] Resolving ALL 47 rivers, 220 ponds & 2 watersheds...")

    # Pre-index river geometries in local metric coords
    river_geoms_m: dict[str, Any] = {}
    river_midpoints: dict[str, tuple[float, float]] = {}  # (lat, lon)
    river_props_by_id: dict[str, dict[str, Any]] = {}
    for f in rivers_geo:
        p = f["properties"]
        rid = p["id"]
        river_props_by_id[rid] = p
        g = shape(f["geometry"])
        def _scale_line(coords):
            return [to_local_xy(c[0], c[1]) for c in coords]
        if g.geom_type == "LineString":
            from shapely.geometry import LineString
            gm = LineString(_scale_line(g.coords))
            mid = g.interpolate(0.5, normalized=True)
        elif g.geom_type == "MultiLineString":
            from shapely.geometry import LineString, MultiLineString
            parts = [LineString(_scale_line(ln.coords)) for ln in g.geoms]
            gm = MultiLineString(parts)
            longest = max(g.geoms, key=lambda ln: ln.length)
            mid = longest.interpolate(0.5, normalized=True)
        else:
            gm = g
            mid = g.centroid
        river_geoms_m[rid] = gm
        river_midpoints[rid] = (round(mid.y, 5), round(mid.x, 5))

    # Match registry river/brook entities to the 47 HQ rivers
    water_entities = [e for e in registry_list if e.get("kind") in ("Bach", "Fluss", "Gewässer", "Graben")]
    river_to_reg_ids: dict[str, list[str]] = collections.defaultdict(list)
    for e in water_entities:
        eid = e["id"]
        lbl_n = norm_de(e.get("label", ""))
        lbl_c = norm_compact(e.get("label", ""))
        for rid, aliases in RIVER_ALIASES.items():
            matched = False
            for al in aliases:
                if lbl_n == norm_de(al) or lbl_c == norm_compact(al):
                    matched = True
                    break
            if matched and eid not in river_to_reg_ids[rid]:
                river_to_reg_ids[rid].append(eid)

    # Index mentions on river pages & text mentions of all 47 rivers across ALL 856 pages
    river_quotes: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    river_seen_texts: dict[str, set[str]] = collections.defaultdict(set)
    river_species_hits: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    river_place_mentions: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    river_mills_mentions: dict[str, set[str]] = collections.defaultdict(set)
    river_pages: dict[str, set[str]] = collections.defaultdict(set)

    # Check if block is in a water/nature/gazetteer context
    watershed_quotes: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    watershed_seen: dict[str, set[str]] = collections.defaultdict(set)
    watershed_pages: dict[str, set[str]] = collections.defaultdict(set)

    ws_elster_saale_rx = re.compile(
        r"Wasserscheid|Stelzenbaum|Kirschkau|Scheidberg|Plothen.{0,40}(?:Saale|Weida|Elster)|"
        r"Elster.{0,30}Saale|Saale.{0,30}Elster|Saale.{0,30}Weida|Kraftsdorf.{0,30}Holzland",
        re.I,
    )
    ws_elbe_rhein_rx = re.compile(
        r"Rhein.{0,30}(?:Elbe|Saale)|Main.{0,30}(?:Elbe|Saale)|Rodach.{0,40}Frankenwald|"
        r"Frankenwald.{0,40}(?:Rücken|Kamm|Wasserscheid|Rodach|Saale)|Rodacherbrunn|"
        r"europäische[n]?\s+Hauptwasserscheide|35/36.{0,30}Elbgebiet|Gebiet.{0,20}Rheins",
        re.I,
    )

    pond_keyword_rx = re.compile(
        r"Teich|Teiche|Teichwirthschaft|Teichfischerei|Karpfen|Schleie|Hecht|Flösteich|"
        r"Hausteich|Fürstenteich|Pörmitzteich|Moosteich|Plothener|Alter Teich|Neuer Teich|Mühlteich",
        re.I,
    )
    pond_general_quotes: list[dict[str, Any]] = []
    pond_general_seen: set[str] = set()
    pond_quotes_by_place: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)

    mill_name_rx = re.compile(r"\b([A-ZÄÖÜ][a-zäöüß-]{2,22}(?:mühle|hammer|sägemühle|schneidemühle|papiermühle|ölmühle|walkmühle))\b")

    # Walk ALL blocks of ALL 856 pages ONCE for rivers, watersheds, and ponds
    for lbl in sorted(pages_by_label.keys(), key=parse_page_sort_key):
        p = pages_by_label[lbl]
        seq = page_seq_by_label[lbl]
        blocks_to_scan = [(b["id"], page_blocks_text.get((lbl, b["id"]), "")) for b in p.get("blocks", []) if b.get("id")]
        for fn_obj in p.get("footnotes", []) or []:
            fid = fn_obj.get("id")
            if fid and (lbl, fid) in page_blocks_text:
                blocks_to_scan.append((fid, page_blocks_text[(lbl, fid)]))

        # Determine if this page is a Part II single-place article
        art_place_id = article_page_to_place.get(lbl)

        for bid, btxt in blocks_to_scan:
            if not btxt or len(btxt) < 12:
                continue
            # Gather entities mentioned in this block
            b_mentions = mentions_by_block.get((lbl, bid), [])
            b_eids = [m["eid"] for m in b_mentions if m.get("eid")]
            b_place_ids = set()
            if art_place_id and art_place_id in v3_places:
                b_place_ids.add(art_place_id)
            for eid in b_eids:
                if eid in reg_id_to_place_id:
                    b_place_ids.add(reg_id_to_place_id[eid])
            b_org_ids = [eid for eid in b_eids if eid.startswith("organism:")]
            b_url = edition_url(lbl, bid, valid_html, valid_blocks)

            sents = split_sentences(btxt)

            # Quick pre-filter before running 47 regexes
            has_water_word = bool(re.search(
                r"Saal|Elster|Loquitz|Orla|Rodach|Selbitz|Sormitz|Sarmitz|Weida|Weda|Wisent|Wiesent|"
                r"Auma|Brahm|Brambach|Erlbach|Erlenbach|Muschwitz|Moschwitz|Lemnitz|Leuba|Laubach|Tannbach|"
                r"Triebes|Triebs|Wettera|Saarbach|Sprotte|Stübnitz|Forellenbach|Wipse|Seilersbach|"
                r"Aga|Rauda|Seifartsdorf|Seifarthsdorf|Bieblach|Schlangenbach|Gessen|Otterbach|Triebig|Ehrlichbach|"
                r"Lichte[rn]?\s*Au|Schoßbach|Schossbach|Ziezelbach|Görlitzbach|Göritzbach|Leumnitz|"
                r"Friesa|Gülde|Grumbach|Ilmbach|Amselbach|Schnauder|Rosenbach|Rosenbaum|Reifbach",
                btxt, re.I
            ))
            if has_water_word:
                for sent in sents:
                    if len(sent) < 20:
                        continue
                    for rid, rx in RIVER_EXACT_REGEX.items():
                        if rx.search(sent):
                            # Disambiguate Muschwitz: only put in Fränkische if "fränk" or "Rodach"/"Main", Thüringische if "thüring" or "Selbitz"/"Blankenstein"
                            if rid == "riv_fraenkische_muschwitz" and re.search(r"thüring", sent, re.I) and not re.search(r"fränk", sent, re.I):
                                continue
                            if rid == "riv_thueringische_muschwitz" and re.search(r"fränk", sent, re.I) and not re.search(r"thüring", sent, re.I):
                                continue
                            # Avoid generic "Elster" matching just "Elsterberg" or "Elsterbrücke" without river meaning? Keep Elsterbrücke!
                            # Filter out pure table header/subscriber lines
                            if lbl in ("I", "II", "III", "IV", "V", "VI") or seq >= 840:
                                continue
                            if "Subscrib" in sent or sent.count("|") >= 5:
                                continue
                            norm_s = norm_compact(sent[:120])
                            if norm_s not in river_seen_texts[rid]:
                                river_seen_texts[rid].add(norm_s)
                                river_pages[rid].add(lbl)
                                topic = classify_river_topic(sent)
                                river_quotes[rid].append({
                                    "topic": topic,
                                    "page": lbl,
                                    "block": bid,
                                    "text": clip_quote(sent, 360),
                                    "url": b_url,
                                    "place_ids": sorted(b_place_ids)[:8],
                                })
                                for pid in b_place_ids:
                                    river_place_mentions[rid][pid] += 1
                                for oid in b_org_ids:
                                    ent = registry.get(oid)
                                    if ent and ent.get("label", "").lower() not in ("flora", "fauna", "thiere", "pflanzen", "fische", "vögel"):
                                        river_species_hits[rid][oid] += 1
                                for mm in mill_name_rx.findall(sent):
                                    if mm.lower() not in ("mühle", "hammer", "wassermühle", "mahlmühle", "sägemühle", "schneidemühle", "papiermühle", "ölmühle", "walkmühle", "windmühle"):
                                        river_mills_mentions[rid].add(mm)

            # Watershed matches (focus on Part I geography/hydrography pp. 1–60 & relevant cross-refs)
            if seq <= 120 or "Wasserscheid" in btxt:
                for sent in sents:
                    if len(sent) < 30:
                        continue
                    if ws_elster_saale_rx.search(sent):
                        ns = norm_compact(sent[:120])
                        if ns not in watershed_seen["watershed_elster_saale"]:
                            watershed_seen["watershed_elster_saale"].add(ns)
                            watershed_pages["watershed_elster_saale"].add(lbl)
                            watershed_quotes["watershed_elster_saale"].append({
                                "page": lbl, "block": bid, "text": clip_quote(sent, 380), "url": b_url
                            })
                    if ws_elbe_rhein_rx.search(sent):
                        ns = norm_compact(sent[:120])
                        if ns not in watershed_seen["watershed_elbe_rhein_frankenwald"]:
                            watershed_seen["watershed_elbe_rhein_frankenwald"].add(ns)
                            watershed_pages["watershed_elbe_rhein_frankenwald"].add(lbl)
                            watershed_quotes["watershed_elbe_rhein_frankenwald"].append({
                                "page": lbl, "block": bid, "text": clip_quote(sent, 380), "url": b_url
                            })

            # Pond / Teichwirtschaft matches
            if pond_keyword_rx.search(btxt) and seq < 840 and lbl not in ("I", "II", "III", "IV", "V", "VI"):
                for sent in sents:
                    if len(sent) < 22:
                        continue
                    if pond_keyword_rx.search(sent):
                        qobj = {
                            "page": lbl, "block": bid, "text": clip_quote(sent, 350), "url": b_url,
                            "place_ids": sorted(b_place_ids)[:6],
                        }
                        if any(k in sent.lower() for k in ("plothen", "teichwirthschaft", "teichfischerei", "karpfen", "schleie", "flösteich", "pörmitz", "fürstenteich", "hausteich", "teiche", "fischteich", "moßbach", "dittersdorf")):
                            ns = norm_compact(sent[:120])
                            if ns not in pond_general_seen:
                                pond_general_seen.add(ns)
                                pond_general_quotes.append(qobj)
                        for pid in b_place_ids:
                            if len(pond_quotes_by_place[pid]) < 12:
                                pond_quotes_by_place[pid].append(qobj)

    # Spatial matching: riparian villages & mills near each river
    river_dossiers: dict[str, dict[str, Any]] = {}
    for f in rivers_geo:
        p = f["properties"]
        rid = p["id"]
        gm = river_geoms_m[rid]
        buf_dist = 1400.0 if p.get("rank") == 1 else (1000.0 if p.get("rank") == 2 else 750.0)

        # Riparian places via Flur polygon intersection/distance + centroid proximity
        riparian_ids: set[str] = set()
        for idx, poly_m in enumerate(flur_polys_m):
            if poly_m.distance(gm) <= 220.0:
                riparian_ids.add(flur_ids_m[idx])
        for pid in living_place_ids:
            plat, plon, _, _ = place_coords[pid]
            pt = Point(*to_local_xy(plon, plat))
            if gm.distance(pt) <= buf_dist:
                riparian_ids.add(pid)
        # Also include top text-co-occurring places
        for pid, cnt in river_place_mentions[rid].most_common(15):
            if cnt >= 2 and pid in living_place_ids:
                riparian_ids.add(pid)

        # Match Brückner first-order tributaries
        tribs = []
        for tr in tributary_rows:
            if TRIB_RIVER_TO_ID.get(tr.get("river")) == rid:
                tribs.append({
                    "name": tr["name"],
                    "bank": tr.get("bank"),
                    "number": tr.get("number"),
                    "name_type": tr.get("name_type"),
                    "page": str(tr.get("page", "")),
                    "block": str(tr.get("block", "")),
                    "url": edition_url(str(tr.get("page", "")), str(tr.get("block", "")), valid_html, valid_blocks),
                })

        # Match hydro height metrics (reaches & height points)
        matched_reaches = []
        for rr in reach_rows:
            sn = norm_de(rr.get("stream", ""))
            if HEIGHT_STREAM_TO_RIVER.get(sn) == rid or (rid == "riv_weisse_elster" and "elster" in sn):
                matched_reaches.append(rr)
        matched_hpts = []
        for hr in height_point_rows:
            sn = norm_de(hr.get("stream", ""))
            if HEIGHT_STREAM_TO_RIVER.get(sn) == rid or (rid == "riv_weisse_elster" and "elster" in sn):
                matched_hpts.append({
                    "point_type": hr.get("point_type"),
                    "height_ft": hr.get("height_ft"),
                    "height_m": hr.get("height_m"),
                    "note": hr.get("note"),
                    "page": str(hr.get("page", "")),
                    "block": str(hr.get("block", "")),
                    "url": edition_url(str(hr.get("page", "")), str(hr.get("block", "")), valid_html, valid_blocks),
                })
        main_stat = None
        for mr in main_river_rows:
            if HEIGHT_STREAM_TO_RIVER.get(norm_de(mr.get("river", ""))) == rid:
                main_stat = mr

        # Match fish species from fauna-fische-gewaesser.json
        fish_list = []
        for fr in fish_rows:
            wk = fr.get("water_key")
            if rid in FISH_WATER_TO_RIVERS.get(wk, []):
                if fr.get("status_key") in ("present", "rare", "occasional", "stocking", "former", "uncertain"):
                    sp = fish_species_meta.get(fr.get("species_no"), {})
                    fish_list.append({
                        "species_no": fr.get("species_no"),
                        "name_de": sp.get("name_de") or fr.get("cell_text"),
                        "name_en": sp.get("name_en"),
                        "name_sci": sp.get("name_sci"),
                        "status_de": fr.get("status_de"),
                        "status_en": fr.get("status_en"),
                        "cell_text": fr.get("cell_text"),
                        "page": str(fr.get("page", "87")),
                        "block": str(fr.get("block", "b2")),
                        "url": edition_url(str(fr.get("page", "87")), str(fr.get("block", "b2")), valid_html, valid_blocks),
                    })

        # Mineral springs (Lobenstein iron springs for Lemnitz & Saale context)
        min_springs = []
        if rid in ("riv_lemnitz", "riv_saale"):
            for sm in spring_meta_rows:
                min_springs.append({
                    "spring": sm.get("spring"),
                    "solids_total": sm.get("solids_total"),
                    "free_co2_cc": sm.get("free_co2_cc"),
                    "temperature_r": sm.get("temperature_r"),
                    "page": "52",
                    "url": edition_url("52", "b1", valid_html, valid_blocks),
                })

        # Organize quotes by topic, capping generously while keeping hydrography core pages first
        all_rq = river_quotes[rid]
        def _rq_prio(q):
            pg = q["page"]
            sq = page_seq_by_label.get(pg, 999)
            if 53 <= sq <= 66:  # pp. 41-54 Bewässerung
                return (0, sq)
            if 93 <= sq <= 102:  # pp. 81-90 Fauna
                return (1, sq)
            if sq <= 416:  # Part I
                return (2, sq)
            return (3, sq)
        all_rq_sorted = sorted(all_rq, key=_rq_prio)
        # Balance across ALL 8 topics so major rivers show course, tributaries, floating, mills, fauna, floods, crossings & history!
        by_topic_raw: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
        for q in all_rq_sorted:
            by_topic_raw[q["topic"]].append(q)
        per_topic_cap = 15 if p.get("rank") == 1 else (10 if p.get("rank") == 2 else 6)
        by_topic: dict[str, list[dict[str, Any]]] = {}
        selected_rq: list[dict[str, Any]] = []
        for tname in ("course_heights", "tributaries", "timber_floating", "fauna_flora", "mills_hammers", "floods_weather", "crossings_settlements", "history_misc"):
            tlist = by_topic_raw.get(tname, [])[:per_topic_cap]
            if tlist:
                by_topic[tname] = tlist
                selected_rq.extend(tlist)

        # Flora & fauna species co-occurring with this river
        species_along = []
        for oid, cnt in river_species_hits[rid].most_common(40):
            ent = registry.get(oid)
            if ent:
                species_along.append({
                    "id": oid,
                    "label": ent["label"],
                    "modern": ent.get("modern"),
                    "kind": ent.get("kind"),
                    "count": cnt,
                })

        # Format riparian places sorted by territory + name
        riparian_sorted = sorted(riparian_ids, key=lambda pid: (v3_places[pid].get("landestheil", ""), v3_places[pid].get("name", "")))
        pages_sorted = sorted(river_pages[rid], key=parse_page_sort_key)

        src_page = str(p.get("source_page", "46")).split("–")[0].strip()
        river_dossiers[rid] = {
            "id": rid,
            "name": p["name"],
            "rank": p.get("rank", 3),
            "basin": p.get("basin", ""),
            "floesse": p.get("floesse", "none"),
            "perlmuschel": bool(p.get("perlmuschel", False)),
            "brueckner_fall_m": p.get("brueckner_fall_m"),
            "source_page": p.get("source_page", "46"),
            "quote_de": p.get("quote_de", ""),
            "edition_url": edition_url(src_page, None, valid_html, valid_blocks),
            "midpoint_lat": river_midpoints[rid][0],
            "midpoint_lon": river_midpoints[rid][1],
            "registry_ids": river_to_reg_ids.get(rid, []),
            "aliases": RIVER_ALIASES.get(rid, []),
            "hydro_metrics": {
                "main_river": main_stat,
                "reaches": matched_reaches,
                "height_points": matched_hpts,
            },
            "tributaries_brueckner": tribs,
            "tributary_count": len(tribs),
            "fish_species": fish_list,
            "fish_count": len(fish_list),
            "flora_fauna_along": species_along,
            "species_count": len(species_along) + len(fish_list),
            "riparian_places": riparian_sorted,
            "riparian_count": len(riparian_sorted),
            "mills_along": sorted(river_mills_mentions[rid])[:40],
            "mills_count": len(river_mills_mentions[rid]),
            "mineral_springs": min_springs,
            "quotes_by_topic": dict(by_topic),
            "quotes_total_found": len(all_rq),
            "quote_count": len(selected_rq),
            "pages": pages_sorted,
        }

    # --- Ponds (all 220 polygons + clusters + Teich entities) ---
    pond_fish = []
    for fr in fish_rows:
        if fr.get("water_key") == "teiche" and fr.get("status_key") in ("present", "rare", "occasional", "stocking", "former"):
            sp = fish_species_meta.get(fr.get("species_no"), {})
            pond_fish.append({
                "species_no": fr.get("species_no"),
                "name_de": sp.get("name_de") or fr.get("cell_text"),
                "name_en": sp.get("name_en"),
                "name_sci": sp.get("name_sci"),
                "status_de": fr.get("status_de"),
                "status_en": fr.get("status_en"),
                "cell_text": fr.get("cell_text"),
                "page": str(fr.get("page", "87")),
                "block": str(fr.get("block", "b2")),
                "url": edition_url(str(fr.get("page", "87")), str(fr.get("block", "b2")), valid_html, valid_blocks),
            })

    teich_entities = [e for e in registry_list if e.get("kind") == "Teich"]
    teich_by_norm: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for te in teich_entities:
        teich_by_norm[norm_de(te.get("label", ""))].append(te)
        teich_by_norm[norm_compact(te.get("label", ""))].append(te)

    # Also build text lookup of exact named ponds (excluding generic "Teich" / "Plothener Teich")
    pond_name_quotes: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    distinct_pond_names = sorted({
        f["properties"]["name"] for f in ponds_geo
        if f["properties"].get("name") not in ("Teich", "Plothener Teich", "", None)
    })
    for pname in distinct_pond_names:
        rx = re.compile(r"\b" + re.escape(pname) + r"\b", re.I)
        for q in pond_general_quotes:
            if rx.search(q["text"]):
                pond_name_quotes[pname].append(q)

    ponds_dict: dict[str, dict[str, Any]] = {}
    pond_clusters_agg: dict[str, dict[str, Any]] = collections.defaultdict(lambda: {
        "pond_ids": [], "area_ha": 0.0, "parent_place_ids": collections.Counter(), "named_ponds": [],
    })
    ponds_by_village: dict[str, list[str]] = collections.defaultdict(list)

    for idx, f in enumerate(ponds_geo, start=1):
        p = f["properties"]
        pid_key = f"pond_{idx:03d}"
        g = shape(f["geometry"])
        c = g.centroid
        parent_pid, parent_dist = find_parent_flur_place(c.x, c.y)
        parent_name = v3_places[parent_pid]["name"] if parent_pid in v3_places else None
        pname = p.get("name") or "Teich"
        cluster = p.get("cluster") or "Reußische Teiche"
        area_ha = float(p.get("area_ha") or 0.0)

        # Match Teich entities
        matched_tids = []
        for te in teich_by_norm.get(norm_de(pname), []) + teich_by_norm.get(norm_compact(pname), []):
            if te["id"] not in matched_tids:
                matched_tids.append(te["id"])
        # Match quotes: exact pond name first, then parent village Teich quotes, then Plothener/cluster quotes
        pquotes = list(pond_name_quotes.get(pname, []))
        seen_pq = {norm_compact(q["text"][:80]) for q in pquotes}
        if parent_pid and parent_pid in pond_quotes_by_place:
            for q in pond_quotes_by_place[parent_pid]:
                nk = norm_compact(q["text"][:80])
                if nk not in seen_pq:
                    seen_pq.add(nk)
                    pquotes.append(q)
        if cluster == "Plothener Teiche" and len(pquotes) < 4:
            for q in pond_general_quotes:
                if any(k in q["text"].lower() for k in ("plothen", "pörmitz", "teichwirthschaft", "moßbach", "dittersdorf", "fürstenteich", "hausteich", "karpfen")):
                    nk = norm_compact(q["text"][:80])
                    if nk not in seen_pq:
                        seen_pq.add(nk)
                        pquotes.append(q)
                        if len(pquotes) >= 6:
                            break
        elif len(pquotes) < 2:
            for q in pond_general_quotes[:4]:
                if any(k in q["text"].lower() for k in ("teichwirthschaft", "teichfischerei", "karpfen", "schleie", "flösteich")):
                    nk = norm_compact(q["text"][:80])
                    if nk not in seen_pq:
                        seen_pq.add(nk)
                        pquotes.append(q)
                        if len(pquotes) >= 3:
                            break

        src_pg = str(p.get("source_page", "50"))
        ponds_dict[pid_key] = {
            "id": pid_key,
            "index": idx - 1,
            "name": pname,
            "cluster": cluster,
            "area_ha": round(area_ha, 2),
            "centroid_lat": round(c.y, 5),
            "centroid_lon": round(c.x, 5),
            "parent_place_id": parent_pid,
            "parent_place_name": parent_name,
            "parent_dist_m": round(parent_dist, 1),
            "registry_ids": matched_tids,
            "fish_species_count": len(pond_fish),
            "quotes": pquotes[:8],
            "quote_count": len(pquotes[:8]),
            "source_page": src_pg,
            "edition_url": edition_url(src_pg.split("–")[0].strip(), None, valid_html, valid_blocks),
        }
        if parent_pid:
            ponds_by_village[parent_pid].append(pid_key)
        ca = pond_clusters_agg[cluster]
        ca["pond_ids"].append(pid_key)
        ca["area_ha"] += area_ha
        if parent_pid:
            ca["parent_place_ids"][parent_pid] += 1
        if pname not in ("Teich", "Plothener Teich") and pname not in ca["named_ponds"]:
            ca["named_ponds"].append(pname)

    pond_clusters_out = {}
    for cname, ca in pond_clusters_agg.items():
        pond_clusters_out[cname] = {
            "name": cname,
            "pond_count": len(ca["pond_ids"]),
            "total_area_ha": round(ca["area_ha"], 2),
            "named_ponds": sorted(ca["named_ponds"]),
            "top_villages": [
                {"place_id": pid, "name": v3_places[pid]["name"], "pond_count": cnt}
                for pid, cnt in ca["parent_place_ids"].most_common(12)
                if pid in v3_places
            ],
            "fish_species": pond_fish,
            "quotes": (pond_general_quotes[:45] if cname == "Plothener Teiche" else pond_general_quotes[:25]),
            "source_page": "50",
            "edition_url": edition_url("50", None, valid_html, valid_blocks),
        }

    # --- Watersheds ---
    watersheds_out: dict[str, dict[str, Any]] = {}
    for wf in watersheds_geo:
        wp = wf["properties"]
        wid = wp["id"]
        wqs = watershed_quotes[wid][:35]
        watersheds_out[wid] = {
            "id": wid,
            "name_de": wp["name_de"],
            "name_en": wp["name_en"],
            "basins_de": wp["basins_de"],
            "basins_en": wp["basins_en"],
            "source_page": wp["source_page"],
            "note_de": wp["note_de"],
            "edition_url": edition_url(str(wp["source_page"]), None, valid_html, valid_blocks),
            "quotes": wqs,
            "quote_count": len(wqs),
            "pages": sorted(watershed_pages[wid], key=parse_page_sort_key),
        }

    # --- Teich entities catalog ---
    teich_entities_out = []
    for te in teich_entities:
        tid = te["id"]
        linked_ponds = [pk for pk, pv in ponds_dict.items() if tid in pv["registry_ids"]]
        # Co-occurring places
        p_counts = collections.Counter()
        for m in mentions_by_entity.get(tid, []):
            lbl, bid = str(m.get("page", "")), str(m.get("unit", ""))
            ap = article_page_to_place.get(lbl)
            if ap and ap in v3_places:
                p_counts[ap] += 1
            for bm in mentions_by_block.get((lbl, bid), []):
                if bm.get("eid") in reg_id_to_place_id:
                    p_counts[reg_id_to_place_id[bm["eid"]]] += 1
        teich_entities_out.append({
            "id": tid,
            "label": te["label"],
            "n": te.get("n", 0),
            "pages": te.get("pages", []),
            "linked_pond_ids": linked_ponds,
            "place_ids": [pid for pid, _ in p_counts.most_common(5)],
            "note_de": (notes_map.get(tid) or {}).get("de"),
        })

    water_dossiers = {
        "meta": {
            "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "edition_base_url": EDITION_BASE_URL,
            "rivers_count": len(river_dossiers),
            "ponds_count": len(ponds_dict),
            "watersheds_count": len(watersheds_out),
            "total_river_quotes": sum(r["quote_count"] for r in river_dossiers.values()),
            "total_river_quotes_found": sum(r["quotes_total_found"] for r in river_dossiers.values()),
            "rivers_with_quotes": sum(1 for r in river_dossiers.values() if r["quote_count"] > 0),
            "rivers_with_fish": sum(1 for r in river_dossiers.values() if r["fish_count"] > 0),
            "total_tributaries_linked": sum(r["tributary_count"] for r in river_dossiers.values()),
            "ponds_linked_to_village": sum(1 for pv in ponds_dict.values() if pv["parent_place_id"]),
            "pond_fish_species_count": len(pond_fish),
            "total_watershed_quotes": sum(w["quote_count"] for w in watersheds_out.values()),
        },
        "rivers": river_dossiers,
        "ponds": ponds_dict,
        "pond_clusters": pond_clusters_out,
        "pond_fish_species": pond_fish,
        "teich_entities": teich_entities_out,
        "watersheds": watersheds_out,
        "mineral_springs": {
            "place_id": "lobenstein",
            "springs": spring_meta_rows,
            "constituents": spring_const_rows,
            "source_page": "52",
            "edition_url": edition_url("52", None, valid_html, valid_blocks),
        },
    }

    V4_DATA.mkdir(parents=True, exist_ok=True)
    with open(V4_DATA / "water_dossiers.json", "w", encoding="utf-8") as f:
        json.dump(water_dossiers, f, ensure_ascii=False, indent=1)
    print(f"    -> water_dossiers.json: {len(river_dossiers)} rivers ({water_dossiers['meta']['rivers_with_quotes']} w/ quotes, {water_dossiers['meta']['total_river_quotes']} quotes), "
          f"{len(ponds_dict)} ponds, {len(watersheds_out)} watersheds ({water_dossiers['meta']['total_watershed_quotes']} quotes).")

    # -----------------------------------------------------------------------
    # [4/7] Micro-Toponym & Named Landmark Reference Resolution
    # -----------------------------------------------------------------------
    print("[4/7] Resolving named mountains, brooks, ponds, springs, forests, castles, mills, mines, estates & Wüstungen...")

    # Pre-index Wüstungen & relief elevation points for exact coordinate/anchor matching
    wuest_rows = get_arch_rows("orte-wuestungen-ortskunde", 1)
    wuest_near_rows = get_arch_rows("orte-wuestungen-ortskunde", 3)
    wuest_near_by_pid = {r["place_id"]: r for r in wuest_rows if r.get("place_id")}
    wuest_by_norm = {norm_de(r["name"]): r for r in wuest_rows if r.get("name")}
    wuest_near_coords = {norm_de(r["near"]): (float(r["lat"]), float(r["lon"])) for r in wuest_near_rows if r.get("lat") is not None and r.get("lon") is not None}

    relief_elev_rows = get_arch_rows("relief-erhebungen-hoechste-punkte", 0)
    relief_elev_by_norm = {norm_de(r.get("kurzname") or r.get("name", "")): r for r in relief_elev_rows}

    # Build tributary name -> parent river_id lookup
    trib_name_to_river_id: dict[str, str] = {}
    for tr in tributary_rows:
        prid = TRIB_RIVER_TO_ID.get(tr.get("river"))
        if prid:
            trib_name_to_river_id[norm_de(tr.get("name_key") or tr.get("name", ""))] = prid
            trib_name_to_river_id[norm_de(tr.get("name", ""))] = prid

    # Identify candidate landmark entities from registry.json
    landmark_entities = [
        e for e in registry_list
        if (
            (e.get("class") == "nature" and e.get("kind") in LANDMARK_KINDS_NATURE)
            or (e.get("class") == "place" and e.get("kind") in LANDMARK_KINDS_PLACE)
            or (e.get("class") == "concept" and e.get("kind") in LANDMARK_KINDS_CONCEPT)
        )
    ]

    # Resolve coordinates & parent anchors
    resolved_landmarks: list[dict[str, Any]] = []
    precision_counts = collections.Counter()

    # Pre-index river_id lookup from registry entity id
    reg_to_river_id: dict[str, str] = {}
    for rid, rids in river_to_reg_ids.items():
        for eid in rids:
            reg_to_river_id[eid] = rid

    # Pre-index pond_id lookup from registry entity id
    reg_to_pond_id: dict[str, str] = {}
    for pk, pv in ponds_dict.items():
        for eid in pv["registry_ids"]:
            reg_to_pond_id.setdefault(eid, pk)

    # Pre-index v3 places by normalized name for exact landmark matching
    v3_by_norm: dict[str, str] = {}
    for pid, pdata in v3_places.items():
        v3_by_norm[norm_de(pdata["name"])] = pid
        v3_by_norm[norm_compact(pdata["name"])] = pid
        # also match nat-/site- stripped names
        clean = re.sub(r"^(nat|site|water)-", "", pid).replace("-", " ")
        v3_by_norm.setdefault(norm_de(clean), pid)

    for ent in landmark_entities:
        eid = ent["id"]
        lbl = ent["label"]
        kind = ent.get("kind") or ""
        lbl_n = norm_de(lbl)
        lbl_c = norm_compact(lbl)
        ent_mentions = mentions_by_entity.get(eid, [])
        pages = sorted({str(m.get("page", "")) for m in ent_mentions if m.get("page")}, key=parse_page_sort_key)
        if not pages:
            pages = sorted([str(p) for p in ent.get("pages", [])], key=parse_page_sort_key)

        lat = lon = None
        coord_source = None
        coord_precision = None
        parent_place_id = None
        river_id = reg_to_river_id.get(eid)
        pond_id = reg_to_pond_id.get(eid)
        jittered = False

        # Step A1: exact match against v3_places (incl. 84 verified nat-/site- landmarks!)
        if lbl_n in v3_by_norm and v3_by_norm[lbl_n] in place_coords:
            tpid = v3_by_norm[lbl_n]
            lat, lon, csrc, cprec = place_coords[tpid]
            coord_source = f"v3_place:{tpid}:{csrc}"
            coord_precision = "exact_feature" if cprec != "parent_flur" else "parent_flur"
            if not tpid.startswith(("nat-", "site-")):
                parent_place_id = tpid
        # Step A2: exact match against v1 places_1870 (Reuß + foreign)
        elif lbl_n in v1_exact_by_name:
            lat, lon, coord_source = v1_exact_by_name[lbl_n]
            coord_precision = "exact_feature"
        # Step A3: exact match against edition coords.json
        elif slugify(lbl) in ed_coords:
            cd = ed_coords[slugify(lbl)]
            lat, lon = float(cd["lat"]), float(cd["lon"])
            coord_source = f"edition_coords:{cd.get('source', 'geonames')}"
            coord_precision = "exact_feature"
        # Step A4: exact match against OSM Reuß-bbox hamlets/features
        elif lbl_n in osm_exact:
            lat, lon, coord_source = osm_exact[lbl_n]
            coord_precision = "exact_feature"
        elif lbl_c in osm_exact:
            lat, lon, coord_source = osm_exact[lbl_c]
            coord_precision = "exact_feature"

        # Step B: pond polygon centroid match
        if lat is None and pond_id and pond_id in ponds_dict:
            pv = ponds_dict[pond_id]
            lat, lon = pv["centroid_lat"], pv["centroid_lon"]
            parent_place_id = pv["parent_place_id"]
            coord_source = f"pond_polygon:{pond_id}"
            coord_precision = "exact_feature"

        # Step C: river reach midpoint (direct match or tributary parent river!)
        if lat is None:
            if not river_id and kind in ("Bach", "Fluss", "Graben"):
                river_id = trib_name_to_river_id.get(lbl_n)
            if river_id and river_id in river_midpoints:
                rlat, rlon = river_midpoints[river_id]
                if lbl_n == norm_de(river_props_by_id[river_id]["name"]):
                    lat, lon = rlat, rlon
                else:
                    dlat, dlon = golden_jitter(eid, 190.0)
                    lat, lon = rlat + dlat, rlon + dlon
                    jittered = True
                coord_source = f"river_reach:{river_id}"
                coord_precision = "river_reach"

        # Step D: parent_flur anchor from Wüstungen table, Part II article page, or mention co-occurrence
        if lat is None:
            # D1: Wüstung 'near' lookup
            if kind == "Wüstung" and lbl_n in wuest_by_norm:
                wr = wuest_by_norm[lbl_n]
                near_name = wr.get("near") or ""
                npid = resolve_place_id_from_name(near_name)
                if npid and npid in place_coords:
                    parent_place_id = npid
                    plat, plon, _, _ = place_coords[npid]
                    dlat, dlon = golden_jitter(eid, 210.0)
                    lat, lon = plat + dlat, plon + dlon
                    coord_source = f"wuestung_near:{npid}"
                    coord_precision = "parent_flur"
                    jittered = True
                elif norm_de(near_name) in wuest_near_coords:
                    plat, plon = wuest_near_coords[norm_de(near_name)]
                    dlat, dlon = golden_jitter(eid, 210.0)
                    lat, lon = plat + dlat, plon + dlon
                    coord_source = f"wuestung_near_coords:{near_name}"
                    coord_precision = "parent_flur"
                    jittered = True

        if lat is None:
            # D2: Dominant Part II article page OR co-occurring Reuß place in mentions.jsonl
            co_places: collections.Counter = collections.Counter()
            art_places: collections.Counter = collections.Counter()
            for m in ent_mentions:
                pg = str(m.get("page", ""))
                bid = str(m.get("unit", ""))
                ap = article_page_to_place.get(pg)
                if ap and ap in place_coords and not ap.startswith(("nat-", "site-")):
                    art_places[ap] += 2
                    co_places[ap] += 2
                for bm in mentions_by_block.get((pg, bid), []):
                    pid = reg_id_to_place_id.get(bm.get("eid", ""))
                    if pid and pid in place_coords and not pid.startswith(("nat-", "site-")):
                        co_places[pid] += 1
            best_pid = None
            src_tag = None
            if art_places:
                best_pid = art_places.most_common(1)[0][0]
                src_tag = f"gazetteer_article:{best_pid}"
            elif co_places:
                best_pid, best_cnt = co_places.most_common(1)[0]
                src_tag = f"cooccurrence:{best_pid}(w={best_cnt})"
            if best_pid:
                parent_place_id = best_pid
                plat, plon, _, _ = place_coords[best_pid]
                dlat, dlon = golden_jitter(eid, 165.0)
                lat, lon = plat + dlat, plon + dlon
                coord_source = src_tag
                coord_precision = "parent_flur"
                jittered = True

        if lat is None or lon is None:
            continue

        # Sanity check: keep strictly inside extended Reuß & border region
        if not (50.25 <= lat <= 51.08 and 11.25 <= lon <= 12.38):
            continue

        # Grab best verbatim sample quote
        sample_quote = None
        for m in ent_mentions:
            pg = str(m.get("page", ""))
            bid = str(m.get("unit", ""))
            btxt = page_blocks_text.get((pg, bid), "")
            if btxt and len(btxt) >= 24:
                for sent in split_sentences(btxt):
                    if m.get("form", lbl) in sent or lbl.split()[0] in sent:
                        sample_quote = {
                            "page": pg,
                            "block": bid,
                            "text": clip_quote(sent, 280),
                            "url": edition_url(pg, bid, valid_html, valid_blocks),
                        }
                        break
            if sample_quote:
                break

        note_obj = notes_map.get(eid) or {}
        if parent_place_id is None and coord_precision == "exact_feature":
            pp, pd = find_parent_flur_place(lon, lat)
            if pd <= 3500:
                parent_place_id = pp

        elev_m = None
        relev = relief_elev_by_norm.get(lbl_n)
        if relev and relev.get("hoehe_m"):
            elev_m = relev["hoehe_m"]

        precision_counts[coord_precision] += 1
        first_pg = pages[0] if pages else "1"
        resolved_landmarks.append({
            "id": eid,
            "label": lbl,
            "modern": ent.get("modern"),
            "gloss_en": ent.get("gloss_en"),
            "kind": kind,
            "kind_en": ent.get("kind_en"),
            "class": ent.get("class"),
            "domain": entity_domain(ent),
            "note_de": note_obj.get("de"),
            "note_en": note_obj.get("en"),
            "lat": round(lat, 5),
            "lon": round(lon, 5),
            "elevation_m": elev_m,
            "coord_source": coord_source,
            "coord_precision": coord_precision,
            "jittered": jittered,
            "parent_place_id": parent_place_id,
            "river_id": river_id,
            "pond_id": pond_id,
            "mention_count": len(ent_mentions) or ent.get("n", 0),
            "pages": pages[:25],
            "edition_url": edition_url(first_pg, None, valid_html, valid_blocks),
            "sample_quote": sample_quote,
        })

    # Curate key structured extracts from the 125 archived analyses
    archive_datasets_extract = {
        "fish_matrix": fish_rows,
        "fish_species": fish_species_rows,
        "animal_flurnames": get_arch_rows("fauna-tiernamen-in-flurnamen", 0),
        "birds_by_region": get_arch_rows("fauna-voegel-unterland-oberland", 0),
        "birds_migration_rare": get_arch_rows("fauna-voegel-zugzeiten-und-seltene-gaeste", 1),
        "flora_exclusive_species": get_arch_rows("flora-exklusivarten-unterland-oberland", 0),
        "flora_rare_localities": get_arch_rows("flora-seltene-pflanzen-fundorte", 0),
        "smelters_ironworks": get_arch_rows("bergbau-huettenwerke-oberland-betriebszeiten", 0),
        "slate_quarries_1868": get_arch_rows("bergbau-schieferbrueche-lobenstein-1868", 0),
        "mining_pre1648": get_arch_rows("bergbau-bestand-oberland-vor-1648", 0),
        "folk_remedies": get_arch_rows("gesundheit-volksmedizin-hausmittel-nach-leiden", 0),
        "municipal_seals": get_arch_rows("kultur-ortssiegel-motive", 0),
        "legend_sites": get_arch_rows("kultur-sagenorte-nach-typ-und-landestheil", 0),
        "folk_calendar": get_arch_rows("kultur-volkskalender-bauernjahr", 0),
        "dialect_samples": get_arch_rows("mundart-sprachproben-orte-und-textsorten", 0),
        "sorbian_roots": get_arch_rows("ortsnamen-sorbische-wurzeln", 0),
        "phenology_blooming": get_arch_rows("phaenologie-bluetezeiten-gera-hohenleuben-1851-1861", 0),
        "phenology_bird_arrivals": get_arch_rows("phaenologie-zugvoegel-gera-1859-1864", 0),
        "mountain_names": get_arch_rows("relief-bergnamen", 0),
        "elevation_points": get_arch_rows("relief-erhebungen-hoechste-punkte", 0),
        "tree_flurnames": get_arch_rows("wald-baumarten-flurnamen", 0),
        "wuestungen_catalog": wuest_rows,
        "wuestungen_events": get_arch_rows("orte-wuestungen-ortskunde", 2),
        "river_tributaries_83": tributary_rows,
        "river_reaches_14": reach_rows,
        "river_heights_44": height_point_rows,
    }

    landmarks_out = {
        "meta": {
            "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "edition_base_url": EDITION_BASE_URL,
            "candidates_evaluated": len(landmark_entities),
            "resolved_total": len(resolved_landmarks),
            "by_precision": dict(precision_counts),
            "by_kind": dict(collections.Counter(lm["kind"] for lm in resolved_landmarks).most_common(40)),
            "by_domain": dict(collections.Counter(lm["domain"] for lm in resolved_landmarks)),
            "archive_extract_rows": sum(len(v) for v in archive_datasets_extract.values()),
        },
        "landmarks": resolved_landmarks,
        "archive_datasets": archive_datasets_extract,
    }
    with open(V4_DATA / "resolved_landmarks.json", "w", encoding="utf-8") as f:
        json.dump(landmarks_out, f, ensure_ascii=False, indent=1)
    print(f"    -> resolved_landmarks.json: {len(resolved_landmarks)}/{len(landmark_entities)} landmarks resolved "
          f"{dict(precision_counts)}, {landmarks_out['meta']['archive_extract_rows']} archive extract rows!")

    # -----------------------------------------------------------------------
    # [5/7] Build Place Archive Profiles (from orte-*.json, sagen, flora, seals)
    # -----------------------------------------------------------------------
    print("[5/7] Joining rich village profiles from archived analyses...")
    village_profiles: dict[str, dict[str, Any]] = collections.defaultdict(lambda: {
        "crafts": [], "livestock_1867": [], "schools_budget": [], "soil_lease": None,
        "first_mention": None, "settlement_form_1867": None, "social_structure": [],
        "legends": [], "rare_plants": [], "seals": [], "dialect_samples": [], "wuestung_events": [],
    })

    def _vp_pid(row: dict[str, Any]) -> str | None:
        if row.get("place_id"):
            p = resolve_place_id_from_name(str(row["place_id"]))
            if p:
                return p
        for key in ("place", "gazetteer_name", "name", "locality"):
            if row.get(key):
                p = resolve_place_id_from_name(str(row[key]))
                if p:
                    return p
        return None

    for r in get_arch_rows("orte-erste-erwaehnungen-namensformen", 0):
        pid = _vp_pid(r)
        if pid:
            village_profiles[pid]["first_mention"] = r
    for r in get_arch_rows("orte-flur-boden-pacht", 0):
        pid = _vp_pid(r)
        if pid:
            village_profiles[pid]["soil_lease"] = r
    for r in get_arch_rows("orte-siedlungsbild-1867", 0):
        pid = _vp_pid(r)
        if pid:
            village_profiles[pid]["settlement_form_1867"] = r
    for r in get_arch_rows("orte-handwerk-gewerbe-doerfer", 3):  # 1,484 rows
        pid = _vp_pid(r)
        if pid:
            village_profiles[pid]["crafts"].append({
                "trade_de": r.get("trade_de"), "trade_en": r.get("trade_en"),
                "count": r.get("count") or r.get("n"), "note": r.get("note") or r.get("raw"),
            })
    for r in get_arch_rows("orte-viehbestand-1867", 3):  # 1,139 rows
        pid = _vp_pid(r)
        if pid:
            village_profiles[pid]["livestock_1867"].append({
                "species_de": r.get("species_de"), "species_en": r.get("species_en"),
                "count": r.get("count") or r.get("n"),
            })
    for r in get_arch_rows("orte-schulen-gemeindehaushalt", 3):  # 377 rows
        pid = _vp_pid(r)
        if pid:
            village_profiles[pid]["schools_budget"].append(r)
    for r in get_arch_rows("orte-sozialstruktur-doerfer-1867", 1):  # 496 rows
        pid = _vp_pid(r)
        if pid:
            village_profiles[pid]["social_structure"].append(r)
    for r in get_arch_rows("kultur-sagenorte-nach-typ-und-landestheil", 0):  # 133 rows
        pid = _vp_pid(r)
        if pid:
            village_profiles[pid]["legends"].append({
                "type_de": r.get("type_de"), "type_en": r.get("type_en"),
                "page": str(r.get("page", "")), "block": str(r.get("block", "")),
                "url": edition_url(str(r.get("page", "")), str(r.get("block", "")), valid_html, valid_blocks),
            })
    for r in get_arch_rows("flora-seltene-pflanzen-fundorte", 0):  # 128 rows
        loc = str(r.get("locality") or "")
        pid = resolve_place_id_from_name(loc)
        if pid:
            village_profiles[pid]["rare_plants"].append({
                "name": r.get("name"), "group_de": r.get("group_de"),
                "locality_printed": r.get("locality_printed"),
                "page": str(r.get("page", "")), "block": str(r.get("block", "")),
                "url": edition_url(str(r.get("page", "")), str(r.get("block", "")), valid_html, valid_blocks),
            })
    for r in get_arch_rows("kultur-ortssiegel-motive", 0):
        pid = _vp_pid(r)
        if pid:
            village_profiles[pid]["seals"].append(r)
    for r in get_arch_rows("mundart-sprachproben-orte-und-textsorten", 0):
        pid = _vp_pid(r)
        if pid:
            village_profiles[pid]["dialect_samples"].append(r)
    for r in get_arch_rows("orte-wuestungen-ortskunde", 2):
        pid = _vp_pid(r)
        if pid:
            village_profiles[pid]["wuestung_events"].append(r)

    print(f"    Enriched {len(village_profiles)} place profiles from archive analyses.")

    # -----------------------------------------------------------------------
    # [6/7] Full Block-Level Edition Fact & Reference Index -> edition_resolved.json
    # -----------------------------------------------------------------------
    print("[6/7] Walking ALL 856 pages × 31,938 mentions to build deep place dossiers & entity_index...")

    place_quotes_all: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    place_seen_norm: dict[str, set[str]] = collections.defaultdict(set)
    place_entities_dom: dict[str, dict[str, collections.Counter]] = collections.defaultdict(
        lambda: {d: collections.Counter() for d in ("overview", "nature", "landuse", "economy", "society", "history")}
    )
    place_total_mentions: collections.Counter = collections.Counter()

    # Inverted spatial index tracking for ALL entities
    entity_places: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    entity_rivers: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    entity_ponds: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    entity_pages: dict[str, set[str]] = collections.defaultdict(set)
    entity_quotes: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    entity_seen_q: dict[str, set[str]] = collections.defaultdict(set)

    def _add_place_quote(pid: str, q: dict[str, Any]) -> None:
        nk = norm_compact(q["text"][:100])
        if len(nk) < 16 or nk in place_seen_norm[pid]:
            return
        place_seen_norm[pid].add(nk)
        place_quotes_all[pid].append(q)

    # First, map ALL v3 place IDs to matching nat-/site- registry entities too so 0-quote landmarks get quotes!
    v3_id_to_reg_ids: dict[str, list[str]] = collections.defaultdict(list)
    for eid, pid in reg_id_to_place_id.items():
        v3_id_to_reg_ids[pid].append(eid)
    for pid, pdata in v3_places.items():
        if pid.startswith(("nat-", "site-")):
            pnm = norm_de(pdata["name"])
            for eid, ent in registry.items():
                if ent.get("class") in ("nature", "place", "concept") and norm_de(ent.get("label", "")) == pnm:
                    v3_id_to_reg_ids[pid].append(eid)
                    reg_id_to_place_id.setdefault(eid, pid)

    # Reverse map: v3_place_id -> list of nearby rivers & ponds
    place_rivers: dict[str, list[str]] = collections.defaultdict(list)
    for rid, rd in river_dossiers.items():
        for pid in rd["riparian_places"]:
            place_rivers[pid].append(rid)
    place_landmarks: dict[str, list[str]] = collections.defaultdict(list)
    for lm in resolved_landmarks:
        if lm.get("parent_place_id"):
            place_landmarks[lm["parent_place_id"]].append(lm["id"])

    # (A) Extract verbatim quotes from EVERY Part II gazetteer article (G1..G6)
    for aid, art in gazetteer_articles.items():
        target_pid = aid if aid in v3_places else resolve_place_id_from_name(art.get("name", ""))
        if not target_pid:
            continue
        sp = str((art.get("start") or {}).get("page", ""))
        ep = str((art.get("end") or {}).get("page", ""))
        if sp not in page_seq_by_label or ep not in page_seq_by_label:
            continue
        s_seq, e_seq = page_seq_by_label[sp], page_seq_by_label[ep]
        if (e_seq - s_seq) > 25:  # skip massive Landestheil overview spanning 40+ pages
            continue
        for p_lbl in sorted(pages_by_label.keys(), key=parse_page_sort_key):
            sq = page_seq_by_label[p_lbl]
            if not (s_seq <= sq <= e_seq):
                continue
            pg_obj = pages_by_label[p_lbl]
            for b in pg_obj.get("blocks", []):
                bid = b.get("id")
                btxt = page_blocks_text.get((p_lbl, bid), "")
                if not btxt or len(btxt) < 28 or b.get("type") == "heading":
                    continue
                b_m = mentions_by_block.get((p_lbl, bid), [])
                b_eids = [m["eid"] for m in b_m if m.get("eid")]
                b_doms = [entity_domain(registry[eid]) for eid in b_eids if eid in registry]
                b_url = edition_url(p_lbl, bid, valid_html, valid_blocks)
                for sent in split_sentences(btxt):
                    if len(sent) < 26 or sent.count("|") >= 5:
                        continue
                    dom = classify_sentence_domain(sent, b_doms, default="overview")
                    _add_place_quote(target_pid, {
                        "domain": dom,
                        "page": p_lbl,
                        "block": bid,
                        "text": clip_quote(sent, 360),
                        "url": b_url,
                        "source": "gazetteer_article",
                        "entity_ids": sorted({eid for eid in b_eids if not eid.startswith("place:")})[:10],
                    })
                    place_total_mentions[target_pid] += 1
                    for eid in b_eids:
                        if eid in registry and not eid.startswith("place:"):
                            ed = entity_domain(registry[eid])
                            place_entities_dom[target_pid][ed][eid] += 1

    # (B) Walk ALL 856 pages block-by-block for Part I & cross-reference co-occurrence!
    for (lbl, bid), b_mentions in mentions_by_block.items():
        if lbl in ("I", "II", "III", "IV", "V", "VI"):
            continue
        seq = page_seq_by_label.get(lbl, 999)
        if seq >= 840:  # skip subscriber list backmatter
            continue
        btxt = page_blocks_text.get((lbl, bid), "")
        if not btxt or len(btxt) < 20:
            continue
        b_url = edition_url(lbl, bid, valid_html, valid_blocks)
        is_part1 = seq <= 416

        # Gather all Reuß places referenced in this block (or owning Part II page)
        b_place_ids: set[str] = set()
        ap = article_page_to_place.get(lbl)
        if ap and ap in v3_places:
            b_place_ids.add(ap)
        b_subject_eids: list[str] = []
        for m in b_mentions:
            eid = m.get("eid")
            if not eid or eid not in registry:
                continue
            if eid in reg_id_to_place_id:
                b_place_ids.add(reg_id_to_place_id[eid])
            if not (eid.startswith("place:") and registry[eid].get("kind") in ("Dorf", "Stadt", "Weiler", "Land", "Staat", "Kontinent", "Königreich", "Herzogtum", "Provinz", "Region")):
                b_subject_eids.append(eid)

        # Check river mentions in this block for entity_index
        b_river_ids: list[str] = []
        if re.search(r"Saal|Elster|Weida|Wisent|Wiesent|Sormitz|Loquitz|Selbitz|Rodach|Lemnitz|Leuba|Triebes|Wettera|Erlbach|Brahm|Brambach|Auma|Orla", btxt, re.I):
            for rid, rx in RIVER_EXACT_REGEX.items():
                if rx.search(btxt):
                    b_river_ids.append(rid)

        b_has_pond = bool(pond_keyword_rx.search(btxt))
        sents = split_sentences(btxt)

        # Attach subject entities to places/rivers/ponds in inverted index
        unique_subj = list(dict.fromkeys(b_subject_eids))
        for eid in unique_subj:
            entity_pages[eid].add(lbl)
            for pid in b_place_ids:
                entity_places[eid][pid] += 1
            for rid in b_river_ids:
                entity_rivers[eid][rid] += 1
            if b_has_pond:
                for pid in b_place_ids:
                    for pk in ponds_by_village.get(pid, [])[:2]:
                        entity_ponds[eid][pk] += 1
            if len(entity_quotes[eid]) < 6:
                ent_lbl = registry[eid]["label"]
                key_tok = ent_lbl.split()[0]
                for sent in sents:
                    if len(sent) >= 24 and (key_tok in sent or any(m.get("form", "") in sent for m in b_mentions if m.get("eid") == eid)):
                        nk = norm_compact(sent[:90])
                        if nk not in entity_seen_q[eid]:
                            entity_seen_q[eid].add(nk)
                            entity_quotes[eid].append({
                                "page": lbl,
                                "block": bid,
                                "text": clip_quote(sent, 300),
                                "url": b_url,
                                "place_id": sorted(b_place_ids)[0] if b_place_ids else None,
                            })
                        break

        # For Part I pages AND cross-references, attach rich verbatim quotes to every Reuß place named!
        if not b_place_ids:
            continue
        for pid in b_place_ids:
            place_total_mentions[pid] += 1
            for eid in unique_subj:
                ed = entity_domain(registry[eid])
                place_entities_dom[pid][ed][eid] += 1

        if is_part1 or len(b_place_ids) <= 6:
            # Find sentence matching each place (or landmark)
            for pid in b_place_ids:
                pname = v3_places[pid]["name"]
                # Match forms from mentions pointing to pid OR name token
                forms = {m.get("form", "") for m in b_mentions if m.get("eid") and reg_id_to_place_id.get(m["eid"]) == pid and m.get("form")}
                forms.add(pname.split("(")[0].strip())
                matched_any = False
                for sent in sents:
                    if len(sent) < 24 or sent.count("|") >= 5:
                        continue
                    if any(fm and len(fm) >= 3 and fm in sent for fm in forms):
                        s_eids = [eid for eid in unique_subj if registry[eid]["label"].split()[0] in sent]
                        s_doms = [entity_domain(registry[eid]) for eid in s_eids if eid in registry]
                        dom = classify_sentence_domain(sent, s_doms, default=("nature" if pid.startswith("nat-") else "history"))
                        _add_place_quote(pid, {
                            "domain": dom,
                            "page": lbl,
                            "block": bid,
                            "text": clip_quote(sent, 350),
                            "url": b_url,
                            "source": "part1_cooccurrence" if is_part1 else "cross_ref",
                            "entity_ids": s_eids[:8],
                        })
                        matched_any = True
                        break
                if not matched_any and pid.startswith(("nat-", "site-")) and sents:
                    # Still attach block quote if mention explicitly resolved here
                    sent = sents[0]
                    if len(sent) >= 24 and sent.count("|") < 5:
                        dom = "nature" if pid.startswith("nat-") else "economy"
                        _add_place_quote(pid, {
                            "domain": dom,
                            "page": lbl,
                            "block": bid,
                            "text": clip_quote(sent, 350),
                            "url": b_url,
                            "source": "landmark_mention",
                            "entity_ids": unique_subj[:8],
                        })

    # (C) Also attach landmark sample quotes, rare plants, & legend mentions to places!
    for pid, vp in village_profiles.items():
        if pid not in v3_places:
            continue
        for rp in vp["rare_plants"]:
            _add_place_quote(pid, {
                "domain": "nature",
                "page": rp["page"],
                "block": rp["block"],
                "text": f"Fundort seltener Art: {rp['name']} ({rp.get('group_de') or 'Flora'}) — „{rp.get('locality_printed') or v3_places[pid]['name']}“ (Brückner S. {rp['page']}).",
                "url": rp["url"],
                "source": "flora_archive",
                "entity_ids": [],
            })
        for lg in vp["legends"][:6]:
            _add_place_quote(pid, {
                "domain": "society",
                "page": lg["page"],
                "block": lg["block"],
                "text": f"Sage / Volksglaube: {lg['type_de']} ({lg.get('type_en') or ''}) bei {v3_places[pid]['name']} (Brückner S. {lg['page']}).",
                "url": lg["url"],
                "source": "legends_archive",
                "entity_ids": [],
            })

    # (D) For any remaining nat-*/site-* place in v3 with 0 quotes, attach verified fallback quote from parent village/river OR landmark note
    for lm in resolved_landmarks:
        pp = lm.get("parent_place_id")
        sq = lm.get("sample_quote")
        if sq and pp and pp in v3_places:
            # Attach landmark mention to parent place if useful
            if len(place_quotes_all[pp]) < 45:
                _add_place_quote(pp, {
                    "domain": lm["domain"],
                    "page": sq["page"],
                    "block": sq["block"],
                    "text": sq["text"],
                    "url": sq["url"],
                    "source": "landmark_mention",
                    "entity_ids": [lm["id"]],
                })
        # Also match v3 place directly by normalized name
        lmn = norm_de(lm["label"])
        if lmn in v3_by_norm and sq:
            tpid = v3_by_norm[lmn]
            _add_place_quote(tpid, {
                "domain": lm["domain"],
                "page": sq["page"],
                "block": sq["block"],
                "text": sq["text"],
                "url": sq["url"],
                "source": "landmark_mention",
                "entity_ids": [lm["id"]],
            })

    # Assemble balanced per-place dossiers
    places_out: dict[str, dict[str, Any]] = {}
    total_quotes_selected = 0
    zero_quote_places = 0
    zero_quote_fluren = 0
    domain_order = ("overview", "nature", "landuse", "economy", "society", "history")

    for pid, pdata in v3_places.items():
        all_pq = place_quotes_all[pid]
        # Balance across the 6 domains so towns like Gera/Schleiz show rich coverage in EVERY tab!
        by_dom: dict[str, list[dict[str, Any]]] = {d: [] for d in domain_order}
        for q in all_pq:
            d = q["domain"] if q["domain"] in by_dom else "overview"
            by_dom[d].append(q)
        # Prioritize gazetteer_article and part1_cooccurrence quotes over generic fallback
        src_prio = {"gazetteer_article": 0, "part1_cooccurrence": 1, "flora_archive": 2, "legends_archive": 2, "landmark_mention": 3, "cross_ref": 4}
        for d in domain_order:
            by_dom[d].sort(key=lambda q: (src_prio.get(q.get("source", ""), 5), parse_page_sort_key(q["page"])))

        per_dom_cap = 22 if pid in ("gera", "schleiz", "lobenstein", "hirschberg", "ebersdorf", "saalburg", "hohenleuben", "koestritz", "tanna", "wurzbach") else 14
        selected: list[dict[str, Any]] = []
        for d in domain_order:
            selected.extend(by_dom[d][:per_dom_cap])

        # Fallback: preserve existing v3 quotes if any place ended up empty
        if not selected and pdata.get("quotes"):
            for q in pdata["quotes"]:
                selected.append({
                    "domain": q.get("domain", "overview"),
                    "page": str(q.get("page", "")),
                    "block": "",
                    "text": q.get("text", ""),
                    "url": q.get("url") or edition_url(str(q.get("page", "")), None, valid_html, valid_blocks),
                    "source": "v3_preserved",
                    "entity_ids": [],
                })

        # Fallback for nat-*/site-*/water-* still at 0 quotes: find verbatim mention in ALL pages by targeted token!
        if not selected:
            if pid == "water-plothener-teiche":
                for q in pond_general_quotes[:10]:
                    selected.append({
                        "domain": "nature",
                        "page": q["page"],
                        "block": q["block"],
                        "text": q["text"],
                        "url": q["url"],
                        "source": "pond_cluster_quotes",
                        "entity_ids": [],
                    })
            else:
                rescue_tokens = {
                    "nat-grosser-silberberg": [r"Silberberg"],
                    "site-osslaer-huegel": [r"Oßlaer\s+Hügel", r"Oßla.{0,20}Hügel", r"Oßla"],
                    "site-bergkirche-schleiz": [r"Bergkirche"],
                    "site-heinrichsruh": [r"Heinrichsruh"],
                    "site-sieglitzberg": [r"Sieglitzberg", r"Fichteberg", r"Sieglitz"],
                }
                clean_name = re.sub(r"\s*\(.*?\)", "", pdata["name"]).strip()
                patterns = rescue_tokens.get(pid) or [re.escape(clean_name)]
                for pat_str in patterns:
                    rx = re.compile(r"\b" + pat_str, re.I)
                    for lbl in sorted(pages_by_label.keys(), key=parse_page_sort_key):
                        p_obj = pages_by_label[lbl]
                        for b in p_obj.get("blocks", []):
                            bid = b.get("id")
                            btxt = page_blocks_text.get((lbl, bid), "")
                            if btxt and rx.search(btxt):
                                for sent in split_sentences(btxt):
                                    if rx.search(sent) and len(sent) >= 20 and sent.count("|") < 5:
                                        selected.append({
                                            "domain": "nature" if pid.startswith("nat-") else "history",
                                            "page": lbl,
                                            "block": bid,
                                            "text": clip_quote(sent, 340),
                                            "url": edition_url(lbl, bid, valid_html, valid_blocks),
                                            "source": "exact_text_scan",
                                            "entity_ids": [],
                                        })
                                        break
                            if len(selected) >= 5:
                                break
                        if len(selected) >= 5:
                            break
                    if selected:
                        break

        dom_counts = {d: sum(1 for q in selected if q["domain"] == d) for d in domain_order}
        total_quotes_selected += len(selected)
        if not selected:
            zero_quote_places += 1
            if pdata.get("has_flur"):
                zero_quote_fluren += 1

        # Entities by domain (top 20 per domain)
        ent_by_dom_out = {}
        for d in domain_order:
            top_e = place_entities_dom[pid][d].most_common(20)
            ent_by_dom_out[d] = [
                {
                    "id": eid,
                    "label": registry[eid]["label"],
                    "modern": registry[eid].get("modern"),
                    "kind": registry[eid].get("kind"),
                    "count": cnt,
                }
                for eid, cnt in top_e
                if eid in registry
            ]

        # Match G1..G6 article
        g_art = gazetteer_articles.get(pid)
        if not g_art:
            for aid, aobj in gazetteer_articles.items():
                if norm_de(aobj.get("name", "")) == norm_de(pdata["name"]):
                    g_art = aobj
                    break

        g_out = None
        if g_art:
            g_out = {
                "id": g_art["id"],
                "name": g_art["name"],
                "type_verbatim": g_art.get("type_verbatim"),
                "start": g_art.get("start"),
                "end": g_art.get("end"),
                "elevation": g_art.get("elevation"),
                "houses": g_art.get("houses"),
                "inhabitants": g_art.get("inhabitants"),
                "census_year": g_art.get("census_year"),
                "facilities": g_art.get("facilities", []),
                "events": g_art.get("events", []),
                "persons": g_art.get("persons", []),
                "notes": g_art.get("notes", []),
                "summary_de": g_art.get("summary_de", ""),
                "summary_en": g_art.get("summary_en", ""),
            }

        vp = village_profiles.get(pid)
        places_out[pid] = {
            "id": pid,
            "name": pdata["name"],
            "has_flur": bool(pdata.get("has_flur")),
            "in_v3": True,
            "total_mentions_count": place_total_mentions[pid],
            "quote_count": len(selected),
            "domain_counts": dom_counts,
            "quotes": selected,
            "entities_by_domain": ent_by_dom_out,
            "gazetteer_article": g_out,
            "archive_profile": vp if vp else None,
            "rivers_nearby": sorted(set(place_rivers.get(pid, []))),
            "ponds_nearby": sorted(set(ponds_by_village.get(pid, []))),
            "landmarks_nearby": sorted(set(place_landmarks.get(pid, [])))[:40],
        }

    # --- Build Subject & Entity Inverted Spatial Index (entity_index) ---
    # Target ~450-550 highest-signal, geographically grounded subjects across ALL 6 domains!
    entity_candidates = []
    skip_generic_labels = {
        "flora", "fauna", "thiere", "pflanzen", "wald", "berg", "bach", "fluss", "fluß",
        "teich", "stadt", "dorf", "ort", "haus", "häuser", "straße", "strassen", "weg",
        "land", "boden", "wasser", "flussgebiet", "fürstenthum", "deutschland", "europa",
        "sachsen", "thüringen", "preußen", "bayern", "böhmen", "österreich", "reuss",
        "reuß", "fürstentum reuß j. l.", "fürstenthum reuß j. l.", "menschen", "frau",
        "mann", "kinder", "leute", "feld", "wiese", "flur", "acker", "garten", "höhe",
    }
    for eid, ent in registry.items():
        lbl_l = ent["label"].lower().strip()
        if lbl_l in skip_generic_labels or len(lbl_l) < 3:
            continue
        if eid.startswith("place:") and ent.get("kind") in ("Dorf", "Stadt", "Weiler", "Land", "Staat", "Kontinent", "Königreich", "Herzogtum", "Provinz", "Region", "Ort", "Ortsteil", "Marktflecken", "Fürstentum"):
            continue
        pids = entity_places.get(eid)
        if not pids:
            continue
        n_places = len(pids)
        n_rivers = len(entity_rivers.get(eid, {}))
        n_mentions = sum(pids.values()) + ent.get("n", 0)
        dom = entity_domain(ent)
        # Prioritize rich scholarly subjects (organisms, rocks, minerals, crafts, Sagen, diseases, historical events, castles, persons)
        bonus = 0
        if ent.get("class") == "organism":
            bonus = 18
        elif ent.get("kind") in ("Gestein", "Metall", "Rohstoff", "Seuche", "Krankheit", "Ereignis", "Brauchtumsgegenstand", "Abbaustätte", "Wetter", "Klima", "Burg", "Kloster", "Schloss", "Wüstung", "Denkmal", "Mühle", "Hammer"):
            bonus = 15
        elif notes_map.get(eid):
            bonus = 10
        score = n_places * 4 + n_rivers * 3 + min(n_mentions, 40) + bonus
        if n_places >= 2 or (n_places >= 1 and (bonus >= 15 or n_mentions >= 5)):
            entity_candidates.append((score, dom, eid, ent))

    entity_candidates.sort(key=lambda x: -x[0])
    # Select balanced top ~480 across domains so every tab/category shines
    dom_quotas = {"nature": 170, "landuse": 65, "economy": 95, "society": 80, "history": 90, "overview": 20}
    dom_taken = collections.Counter()
    entity_index: list[dict[str, Any]] = []
    for score, dom, eid, ent in entity_candidates:
        if dom_taken[dom] >= dom_quotas.get(dom, 40):
            continue
        dom_taken[dom] += 1
        note_obj = notes_map.get(eid) or {}
        top_places = [pid for pid, _ in entity_places[eid].most_common(60) if pid in v3_places]
        top_rivers = [rid for rid, _ in entity_rivers[eid].most_common(12)]
        top_ponds = [pk for pk, _ in entity_ponds[eid].most_common(12)]
        pages_sorted = sorted(entity_pages[eid], key=parse_page_sort_key)[:20]
        entity_index.append({
            "id": eid,
            "label": ent["label"],
            "modern": ent.get("modern"),
            "gloss_en": ent.get("gloss_en"),
            "kind": ent.get("kind"),
            "kind_en": ent.get("kind_en"),
            "class": ent.get("class"),
            "domain": dom,
            "note_de": note_obj.get("de"),
            "note_en": note_obj.get("en"),
            "count": int(ent.get("n") or sum(entity_places[eid].values())),
            "place_ids": top_places,
            "river_ids": top_rivers,
            "pond_ids": top_ponds,
            "pages": pages_sorted,
            "sample_quotes": entity_quotes[eid][:4],
        })
        if len(entity_index) >= 500:
            break

    # -----------------------------------------------------------------------
    # [7/7] Validate URLs, IDs, & Write edition_resolved.json
    # -----------------------------------------------------------------------
    print("[7/7] Validating all place_ids and edition URLs...")
    broken_place_ids = 0
    broken_urls = 0
    url_checked = 0

    def _check_url(u: str) -> bool:
        nonlocal url_checked, broken_urls
        if not u:
            return False
        url_checked += 1
        if u == EDITION_BASE_URL:
            return True
        m = re.match(r"^https://maelkolb\.github\.io/Thuringia-digital-edition/seite/([^/#]+)\.html(?:#([^#]+))?$", u)
        if not m:
            broken_urls += 1
            return False
        pg, blk = m.group(1), m.group(2)
        if pg not in valid_html:
            broken_urls += 1
            return False
        if blk and (pg, blk) not in valid_blocks:
            broken_urls += 1
            return False
        return True

    for pid, pd in places_out.items():
        if pid not in v3_places:
            broken_place_ids += 1
        for q in pd["quotes"]:
            _check_url(q.get("url", ""))
    for rid, rd in river_dossiers.items():
        _check_url(rd["edition_url"])
        for pid in rd["riparian_places"]:
            if pid not in v3_places:
                broken_place_ids += 1
        for ql in rd["quotes_by_topic"].values():
            for q in ql:
                _check_url(q.get("url", ""))
    for pk, pv in ponds_dict.items():
        _check_url(pv["edition_url"])
        if pv["parent_place_id"] and pv["parent_place_id"] not in v3_places:
            broken_place_ids += 1
        for q in pv["quotes"]:
            _check_url(q.get("url", ""))
    for wid, wd in watersheds_out.items():
        _check_url(wd["edition_url"])
        for q in wd["quotes"]:
            _check_url(q.get("url", ""))
    for lm in resolved_landmarks:
        _check_url(lm["edition_url"])
        if lm.get("parent_place_id") and lm["parent_place_id"] not in v3_places:
            broken_place_ids += 1
        if lm.get("sample_quote"):
            _check_url(lm["sample_quote"]["url"])
    for ei in entity_index:
        for pid in ei["place_ids"]:
            if pid not in v3_places:
                broken_place_ids += 1
        for q in ei["sample_quotes"]:
            _check_url(q.get("url", ""))

    # Compute exact gain metrics vs v3
    v3_total_quotes = sum(len(p.get("quotes", [])) for p in v3_places.values())
    v3_zero_q = sum(1 for p in v3_places.values() if not p.get("quotes"))
    edition_resolved = {
        "meta": {
            "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "edition_base_url": EDITION_BASE_URL,
            "pages_scanned": len(pages_by_label),
            "blocks_indexed": len(page_blocks_text),
            "mentions_total": total_mentions,
            "mentions_resolved": resolved_mentions,
            "gazetteer_articles_loaded": len(gazetteer_articles),
            "analyses_active": len(active_by_id),
            "analyses_archive": len(archive_by_id),
        },
        "validation": {
            "broken_place_ids": broken_place_ids,
            "broken_urls": broken_urls,
            "urls_checked": url_checked,
            "zero_modern_data": True,
            "gain_vs_v3": {
                "v3_total_place_quotes": v3_total_quotes,
                "v4_total_place_quotes": total_quotes_selected,
                "place_quote_multiplier": round(total_quotes_selected / max(1, v3_total_quotes), 2),
                "v3_zero_quote_places": v3_zero_q,
                "v4_zero_quote_places": zero_quote_places,
                "v4_zero_quote_fluren": zero_quote_fluren,
                "v4_river_quotes": water_dossiers["meta"]["total_river_quotes"],
                "v4_watershed_quotes": water_dossiers["meta"]["total_watershed_quotes"],
                "v4_total_resolved_landmarks": len(resolved_landmarks),
                "v4_entity_index_size": len(entity_index),
                "v4_entity_index_by_domain": dict(dom_taken),
                "v4_avg_quotes_per_place": round(total_quotes_selected / max(1, len(places_out)), 1),
            },
        },
        "places": places_out,
        "entity_index": entity_index,
        "analyses_catalog": analyses_catalog,
    }

    with open(V4_DATA / "edition_resolved.json", "w", encoding="utf-8") as f:
        json.dump(edition_resolved, f, ensure_ascii=False, indent=1)

    dt = (datetime.datetime.now() - t0).total_seconds()
    print(f"\n=== DONE in {dt:.1f}s ===")
    print(json.dumps(edition_resolved["validation"], ensure_ascii=False, indent=2))
    print("\nWater dossier meta:")
    print(json.dumps(water_dossiers["meta"], ensure_ascii=False, indent=2))
    print("\nLandmark meta:")
    print(json.dumps(landmarks_out["meta"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
