import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"

REQUIRED_FILES = [
    SITE / "index.html",
    SITE / ".nojekyll",
    SITE / "css" / "atlas.css",
    SITE / "vendor" / "leaflet" / "leaflet.js",
    SITE / "vendor" / "leaflet" / "leaflet.css",
    SITE / "js" / "i18n.js",
    SITE / "js" / "symbology.js",
    SITE / "js" / "polygons.js",
    SITE / "js" / "layers.js",
    SITE / "js" / "profiler.js",
    SITE / "js" / "timeline.js",
    SITE / "js" / "inspector.js",
    SITE / "js" / "analytics_dock.js",
    SITE / "js" / "app.js",
]

CDN_PATTERN = re.compile(r"https?://(unpkg|cdn\.jsdelivr|cdnjs|fonts\.googleapis|fonts\.gstatic)", re.IGNORECASE)
FORBIDDEN_MODERN = re.compile(
    r"(vergleichsvorhang|topplusopen|bleiloch|hohenwarte|\bera5\b|\ba9\b|\ba4/a9\b|tab_modern|swipe_handle|plate_9_modern|\bheute\b)",
    re.IGNORECASE,
)


def check_required_files():
    missing = [str(p.relative_to(ROOT)) for p in REQUIRED_FILES if not p.exists()]
    if missing:
        raise RuntimeError(f"Missing required files: {missing}")
    fonts = list((SITE / "vendor" / "fonts").glob("*.woff2"))
    if len(fonts) < 6:
        raise RuntimeError(f"Expected vendored woff2 fonts, found {len(fonts)}")
    return len(fonts)


def check_hygiene():
    files = [SITE / "index.html", SITE / "css" / "atlas.css"] + sorted((SITE / "js").glob("*.js"))
    middots = []
    cdns = []
    modern_hits = []
    for path in files:
        text = path.read_text(encoding="utf-8")
        if "\u00b7" in text:
            middots.append(str(path.relative_to(ROOT)))
        if CDN_PATTERN.search(text):
            cdns.append(str(path.relative_to(ROOT)))
        m = FORBIDDEN_MODERN.search(text)
        if m:
            modern_hits.append(f"{path.relative_to(ROOT)}:{m.group(0)}")
    if middots:
        raise RuntimeError(f"Forbidden middot character found in: {middots}")
    if cdns:
        raise RuntimeError(f"Forbidden external CDN reference found in: {cdns}")
    if modern_hits:
        raise RuntimeError(f"Forbidden modern-comparison references found in: {modern_hits}")
    return len(files)


def check_js_syntax():
    js_files = sorted((SITE / "js").glob("*.js"))
    for path in js_files:
        proc = subprocess.run(["node", "--check", str(path)], capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"JS syntax error in {path.name}:\n{proc.stderr}")
    return len(js_files)


def check_data_bundles():
    core_js = SITE / "data" / "atlas_v4_core.js"
    dos_js = SITE / "data" / "atlas_v4_dossiers.js"
    bundle_json = ROOT / "data" / "atlas_v4_bundle.json"
    hs_light = SITE / "img" / "hillshade_light.webp"
    hs_dark = SITE / "img" / "hillshade_dark.webp"
    info = {
        "core_js_exists": core_js.exists(),
        "dossiers_js_exists": dos_js.exists(),
        "bundle_json_exists": bundle_json.exists(),
        "hillshade_light_exists": hs_light.exists(),
        "hillshade_dark_exists": hs_dark.exists(),
    }
    if core_js.exists():
        info["core_js_mb"] = round(core_js.stat().st_size / (1024 * 1024), 2)
    if dos_js.exists():
        info["dossiers_js_mb"] = round(dos_js.stat().st_size / (1024 * 1024), 2)
    if bundle_json.exists():
        raw = json.loads(bundle_json.read_text(encoding="utf-8"))
        if "modern" in raw:
            raise RuntimeError("Forbidden top-level 'modern' key found in atlas_v4_bundle.json")
        data = raw.get("core", raw)
        info["counts"] = data.get("meta", {}).get("counts", {})
        info["plates"] = len(data.get("plates", []))
        info["places"] = len(data.get("places_summary", data.get("places", {})))
        info["entity_index"] = len(data.get("entity_index", []))
        info["polygons"] = {
            k: len(v.get("features", [])) if isinstance(v, dict) else 0
            for k, v in data.get("polygons", {}).items()
        }
    return info


def main():
    font_count = check_required_files()
    checked_files = check_hygiene()
    js_count = check_js_syntax()
    bundle_info = check_data_bundles()
    summary = {
        "status": "ok",
        "vendored_fonts": font_count,
        "checked_source_files": checked_files,
        "js_modules_valid": js_count,
        "modern_comparison_refs": 0,
        "middots": 0,
        "external_cdns": 0,
        "data": bundle_info,
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"BUILD CHECK FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
