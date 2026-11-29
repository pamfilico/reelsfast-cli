"""An app's brand, kept in the repo and synced to reelsfa.st.

    <brand_dir>/brand.json     committed — name, domain, colors, font, radius, logo, description, assets
    <brand_dir>/knowledge.md   committed — what the reel agent knows about the product (optional)
    <brand_dir>/assets/        committed — the logo / mark / wordmark files brand.json points at
    <brand_dir>/.synced.json   committed — what was last pushed (asset ids + sha256), so a push only
                               re-uploads what changed
    <brand_dir>/scan.json      gitignored — `brand scan` candidates (the skill reads them, then writes brand.json)

brand.json::

    {"name": "MyApp", "domain": "myapp.com",
     "colors": {"primary": "#ff5f00", "secondary": "…", "ink": "#000e33", "paper": "#fff9e5", "night": "#000e33"},
     "font": {"family": "Geist", "url": "https://fonts.googleapis.com/css2?family=Geist:wght@400;700"},
     "radius": 12,
     "logo": {"file": "assets/mark.svg"},          # or {"svg": "<svg…>"} or {"url": "https://…"}
     "description": "One sentence for the app card",
     "assets": [{"file": "assets/wordmark.svg", "key": "wordmark", "name": "MyApp wordmark"}]}

`logo.file`: an SVG is sent inline (reelsfa.st sanitises it); a PNG/JPG/WebP is uploaded to the library
and its https URL becomes `logo.url`. Every `assets[]` entry is uploaded to the library as
`<app>-<key>` (library keys are per user), tagged with the app.
"""

from __future__ import annotations

import hashlib
import json
import re
import struct
from pathlib import Path
from typing import Any

BRAND_FILE = "brand.json"
KNOWLEDGE_FILE = "knowledge.md"
SYNCED_FILE = ".synced.json"
SCAN_FILE = "scan.json"
BRAND_FIELDS = ("name", "domain", "colors", "font", "radius", "logo")

IMAGE_EXT = {".svg", ".png", ".webp", ".jpg", ".jpeg", ".gif", ".ico"}
#: a logo-ish file: one of these words as a whole part of the name (so `checkmark.svg` / `toolbar-icon.svg` don't count)
LOGO_WORDS = re.compile(r"(?:^|[-_.\s])(logo|logos|mark|wordmark|logomark|brand|favicon|apple-touch-icon|apple-touch|"
                        r"emblem|monogram|app-icon|icon-\d+|android-chrome-\d+x\d+)(?=[-_.\s]|$)", re.I)
TEXT_EXT = {".css", ".scss", ".ts", ".tsx", ".js", ".jsx", ".json", ".mjs", ".cjs", ".html", ".md"}
SKIP_DIRS = {"node_modules", ".next", ".git", "dist", "build", "out", ".turbo", "coverage", "storybook-static",
             "__pycache__", ".venv", "artifacts", "vendor", "third_party", "_export"}
#: vendored libraries ship their own icons (pdf.js toolbar, …) — never the app's brand
SKIP_DIR_PREFIXES = ("pdfjs", "pdf.js", "monaco", "tinymce", "ckeditor")
MAX_TEXT = 400_000

HEX = r"#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})\b"
CSS_VAR = re.compile(r"(--[\w-]+)\s*:\s*(" + HEX + r"|rgba?\([^)]*\)|hsla?\([^)]*\))")
JS_COLOR = re.compile(r"\b(primary|secondary|accent|brand|main|light|dark|ink|paper|background|default|text|night|"
                      r"success|error|warning|info|surface|foreground)\b\s*:\s*['\"](" + HEX + r")['\"]")
MUI_BLOCK = re.compile(r"\b(primary|secondary|success|error|warning|info)\s*:\s*\{([^{}]{0,400})\}", re.S)
GOOGLE_FONT = re.compile(r"https://fonts\.googleapis\.com/css2?\?[^\s'\"`)]+")
NEXT_FONT = re.compile(r"import\s*\{([^}]+)\}\s*from\s*['\"]next/font/google['\"]")
FONT_FAMILY = re.compile(r"font-?[Ff]amily['\"]?\s*:\s*['\"`]([^'\"`;]{2,120})")
RADIUS = re.compile(r"(?:borderRadius|--radius[\w-]*|border-radius)['\"]?\s*:\s*['\"]?(\d{1,2})(?:px)?\b")


# ── files ───────────────────────────────────────────────────────────────────────


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path: Path, default: Any = None) -> Any:
    if not path.is_file():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def image_size(path: Path) -> tuple[int, int] | None:
    """PNG / GIF / SVG(viewBox) dimensions without Pillow."""
    try:
        head = path.read_bytes()[:4096]
    except OSError:
        return None
    if head[:8] == b"\x89PNG\r\n\x1a\n" and len(head) >= 24:
        return struct.unpack(">II", head[16:24])
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return struct.unpack("<HH", head[6:10])
    if path.suffix.lower() == ".svg":
        m = re.search(rb'viewBox\s*=\s*["\'][\d.\-]+[\s,]+[\d.\-]+[\s,]+([\d.]+)[\s,]+([\d.]+)', head)
        if m:
            return int(float(m.group(1))), int(float(m.group(2)))
    return None


# ── scan ────────────────────────────────────────────────────────────────────────

COLOR_VALUE = re.compile(r"^(" + HEX + r"|rgba?\([^)]*\)|hsla?\([^)]*\)|oklch\([^)]*\))$")


def _families(node):
    """`families: {display: "Newsreader, Georgia, serif", ui: "Inter, …"}` anywhere in a token file."""
    if isinstance(node, dict):
        for k, v in node.items():
            if k.lower() in ("families", "fontfamilies", "font_families", "fontfamily") and isinstance(v, dict):
                for role, fam in v.items():
                    if isinstance(fam, str):
                        yield role, fam
            elif isinstance(v, (dict, list)):
                yield from _families(v)
    elif isinstance(node, list):
        for v in node:
            yield from _families(v)


def _token_entries(node, trail=()):
    """Design-token JSON (Claude Design / W3C-ish): every {name|$name, value|$value, usage?} anywhere."""
    if isinstance(node, dict):
        name = node.get("name") or node.get("$name")
        value = node.get("value", node.get("$value"))
        if name and isinstance(value, (str, int, float)):
            yield trail, str(name), str(value), node.get("usage") or node.get("description") or ""
        for k, v in node.items():
            if isinstance(v, (dict, list)):
                yield from _token_entries(v, trail + (str(k),))
    elif isinstance(node, list):
        for v in node:
            yield from _token_entries(v, trail)


def _walk(roots: list[Path]):
    seen: set[Path] = set()
    for root in roots:
        if root.is_file():
            if root not in seen:
                seen.add(root)
                yield root
            continue
        if not root.is_dir():
            continue
        stack = [root]
        while stack:
            d = stack.pop()
            try:
                entries = sorted(d.iterdir())
            except OSError:
                continue
            for e in entries:
                if e.is_dir():
                    low = e.name.lower()
                    if low not in SKIP_DIRS and not low.startswith(".") and not low.startswith(SKIP_DIR_PREFIXES):
                        stack.append(e)
                elif e not in seen:
                    seen.add(e)
                    yield e


def scan(roots: list[Path], repo_root: Path) -> dict:
    """Candidates only — logos, colours, fonts, radius, manifest — each with the file it came from.
    Deciding which is THE primary / THE mark is the skill's job, not this function's."""
    rel = lambda p: str(p.relative_to(repo_root)) if p.is_relative_to(repo_root) else str(p)  # noqa: E731
    logos, colors, fonts, radii, manifests, docs, hints = [], [], [], [], [], [], []
    font_seen: set[str] = set()
    for f in _walk(roots):
        ext = f.suffix.lower()
        if ext in IMAGE_EXT and (LOGO_WORDS.search(f.name) or f.parent.name.lower() in ("logo", "logos", "brand", "icons")):
            size = image_size(f)
            logos.append({"file": rel(f), "type": ext.lstrip("."), "bytes": f.stat().st_size,
                          "size": list(size) if size else None})
            continue
        if ext not in TEXT_EXT or f.stat().st_size > MAX_TEXT:
            continue
        try:
            text = f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        where = rel(f)
        if ext == ".md" and f.stem.lower() in ("readme", "brand", "design-system", "guidelines"):
            docs.append(where)
            continue
        if ext == ".json" and "token" in f.name.lower():
            try:
                tok = json.loads(text)
                for role, fam in _families(tok):
                    key = f"family:{role}:{fam}"
                    if key not in font_seen:
                        font_seen.add(key)
                        fonts.append({"role": role, "family": fam, "file": where, "token": True})
                hinted = (((tok.get("meta") or {}).get("paths") or {}) if isinstance(tok, dict) else {})
                for kind, rels in hinted.items():
                    for r in rels if isinstance(rels, list) else [rels]:
                        hints.append({"kind": kind, "file": str(r)})
                for trail, name, value, usage in _token_entries(tok):
                    section = (trail[0] if trail else "").lower()
                    if COLOR_VALUE.match(value.strip()):
                        colors.append({"name": name, "value": value.strip(), "file": where, "usage": usage[:160], "token": True})
                    elif section in ("type", "typography", "font", "fonts") or "font" in name.lower() or "family" in name.lower():
                        key = f"token:{name}:{value}"
                        if key not in font_seen:
                            font_seen.add(key)
                            fonts.append({"token": name, "value": value, "file": where, "usage": usage[:160]})
                    elif section in ("radius", "radii", "rounded") or "radius" in name.lower():
                        m = re.match(r"^(\d{1,3})(?:px)?$", value.strip())
                        if m:
                            radii.append({"px": int(m.group(1)), "name": name, "file": where, "usage": usage[:160]})
            except ValueError:
                pass
        if f.name in ("manifest.json", "site.webmanifest", "manifest.webmanifest"):
            try:
                m = json.loads(text)
                manifests.append({"file": where, "name": m.get("name"), "short_name": m.get("short_name"),
                                  "theme_color": m.get("theme_color"), "background_color": m.get("background_color"),
                                  "icons": [i.get("src") for i in m.get("icons") or []][:8]})
            except ValueError:
                pass
        for name, value in CSS_VAR.findall(text):
            colors.append({"name": name, "value": value, "file": where})
        for block_name, body in MUI_BLOCK.findall(text):
            for k, v in re.findall(r"\b(main|light|dark|contrastText)\s*:\s*['\"](" + HEX + r")['\"]", body):
                colors.append({"name": f"palette.{block_name}.{k}", "value": v, "file": where})
        for name, value in JS_COLOR.findall(text):
            colors.append({"name": name, "value": value, "file": where})
        for url in GOOGLE_FONT.findall(text):
            if url not in font_seen:
                font_seen.add(url)
                fonts.append({"google_url": url, "file": where})
        for group in NEXT_FONT.findall(text):
            for fam in [g.strip().split(" as ")[0] for g in group.split(",") if g.strip()]:
                key = f"next:{fam}"
                if key not in font_seen:
                    font_seen.add(key)
                    fonts.append({"next_font": fam.replace("_", " "), "file": where})
        for fam in FONT_FAMILY.findall(text):
            key = f"family:{fam.strip()}"
            if key not in font_seen and "var(" not in fam and not fam.strip().startswith("$"):
                font_seen.add(key)
                fonts.append({"family": fam.strip(), "file": where})
        for r in RADIUS.findall(text):
            radii.append({"px": int(r), "file": where})
    # the most repeated colour values first (a palette's main colour shows up everywhere)
    counts: dict[str, int] = {}
    for c in colors:
        counts[c["value"].lower()] = counts.get(c["value"].lower(), 0) + 1
    for h in hints:
        p = (repo_root / h["file"]).resolve()
        if p.is_file() and p.suffix.lower() in TEXT_EXT and p.stat().st_size <= MAX_TEXT:
            t = p.read_text(encoding="utf-8", errors="ignore")
            for group in NEXT_FONT.findall(t):
                for fam in [g.strip().split(" as ")[0] for g in group.split(",") if g.strip()]:
                    key = f"next:{fam}"
                    if key not in font_seen:
                        font_seen.add(key)
                        fonts.append({"next_font": fam.replace("_", " "), "file": rel(p), "via": "token meta.paths"})
            for url in GOOGLE_FONT.findall(t):
                if url not in font_seen:
                    font_seen.add(url)
                    fonts.append({"google_url": url, "file": rel(p), "via": "token meta.paths"})
    # design tokens first (they are the declared palette), then the most repeated values
    colors.sort(key=lambda c: (not c.get("token"), -counts[c["value"].lower()], c["name"]))
    logos.sort(key=lambda lo: (lo["type"] != "svg", "favicon" in lo["file"].lower(), -(lo["bytes"] or 0)))
    return {"roots": [rel(r) for r in roots], "logos": logos[:60], "colors": colors[:200],
            "color_counts": dict(sorted(counts.items(), key=lambda kv: -kv[1])[:40]),
            "fonts": fonts[:40], "radius": radii[:40], "manifests": manifests, "docs": docs[:20],
            "hints": hints[:20]}


# ── push / pull ────────────────────────────────────────────────────────────────


def brand_payload(brand_dir: Path, brand: dict, logo_url: str | None) -> dict:
    """brand.json → what PUT /apps/<id> takes as `brand`."""
    out = {k: brand[k] for k in ("name", "domain", "colors", "font", "radius") if brand.get(k) not in (None, "", {})}
    logo = brand.get("logo") or {}
    if logo.get("file"):
        p = brand_dir / logo["file"]
        if p.suffix.lower() == ".svg":
            out["logo"] = {"svg": p.read_text(encoding="utf-8")}
        elif logo_url:
            out["logo"] = {"url": logo_url}
    elif logo.get("svg") or logo.get("url"):
        out["logo"] = {k: logo[k] for k in ("svg", "url") if logo.get(k)}
    return out


def uploads_wanted(brand_dir: Path, brand: dict) -> list[dict]:
    """Every file that must be in the library: a raster logo, and each assets[] entry."""
    out = []
    logo = brand.get("logo") or {}
    if logo.get("file") and Path(logo["file"]).suffix.lower() != ".svg":
        out.append({"file": logo["file"], "key": "logo", "name": f"{brand.get('name', '')} logo".strip(), "role": "logo"})
    for a in brand.get("assets") or []:
        if not a.get("file"):
            continue
        key = a.get("key") or Path(a["file"]).stem
        out.append({"file": a["file"], "key": key, "name": a.get("name") or key, "role": "asset"})
    for u in out:
        p = brand_dir / u["file"]
        if not p.is_file():
            raise FileNotFoundError(f"{p} (named in {brand_dir / BRAND_FILE}) does not exist")
        u["path"], u["sha256"] = p, sha256(p)
    return out


def diff(current: dict, wanted: dict) -> list[str]:
    lines = []
    for k in BRAND_FIELDS:
        a, b = current.get(k), wanted.get(k)
        if k == "colors" and isinstance(a, dict) and isinstance(b, dict):
            for ck in sorted(set(a) | set(b)):
                if b.get(ck) and str(a.get(ck, "")).lower() != str(b.get(ck)).lower():
                    lines.append(f"colors.{ck}: {a.get(ck)} → {b.get(ck)}")
        elif k == "logo":
            if (a or {}) != (b or {}) and b:
                lines.append("logo: " + ("svg" if b.get("svg") else b.get("url", "")) + " (changed)")
        elif b is not None and a != b:
            lines.append(f"{k}: {json.dumps(a, ensure_ascii=False)} → {json.dumps(b, ensure_ascii=False)}")
    return lines
