#!/usr/bin/env python3
"""
Stateroom details the deck plans print beside the map: the symbol legend,
the accessibility legend and the category descriptions, plus the symbols
themselves as they're stamped next to individual rooms on the map.

Every page carries its own copy of the left-hand column (intro and both
legends) and a middle column describing just the categories found on that
deck, so the legend comes from any page and the category descriptions are
gathered across all of them.

The map symbols are vector art, some of it inline and some (the
connecting-room crosses) nested in form XObjects, and they differ in
construction from the legend's own copies of the same symbols. So rather
than match path data, both are matched as pictures: the page is rendered
with its text removed, small ink shapes are cut out of the map and the
legend column alike, and each map shape takes the meaning of the legend
symbol it most resembles.
"""
import re
from collections import Counter

import numpy as np
import pymupdf as fitz
from scipy import ndimage

# Page layout, in source-page points. The left column holds the intro and
# legends, the middle one the category descriptions, the map starts at 386
# (see extract_decks.MAP_RECT) but nothing of the map's own sits left of 420.
LEFT_COLUMN = (28.0, 215.0)
LEGEND_SYMBOL_X = (30.0, 48.0)
MIDDLE_COLUMN = (215.0, 410.0)
MAP_X0 = 420.0
BODY_Y0 = 80.0   # below the banner

# Render scale for symbol matching (px per pt). Map symbols are ~2.5-4 pt
# across, so this gives them 30-50 px.
SYMBOL_ZOOM = 12
# Ink: every channel darker than this. Room fills are mid-tone at their
# darkest (the Pinnacle magenta), linework and symbols near black.
INK_MAX = 110
# Shapes closer than this (pt) are one symbol: the wheelchair's head and
# body, the parts of the asterisk. Kept under the ~0.5 pt a symbol sits
# from the nearest wall.
SYMBOL_JOIN_PT = 0.08
MAP_SYMBOL_SIZE = (1.2, 7.5)      # pt, each side
LEGEND_SYMBOL_SIZE = (2.0, 10.0)  # pt, each side
TEMPLATE_PX = 32
STROKE_PX = 1
BLUR_SIGMA = 1.0
# Match quality: normalized cross-correlation of blurred silhouettes, plus a
# bonus when the map symbol is built from the same paths as the legend's.
# Silhouettes alone can't reliably tell a diamond from a four-point star at
# 3 pt; construction usually can.
MATCH_MIN = 0.85
MATCH_MARGIN = 0.015
SIGNATURE_BONUS = 0.2
ASPECT_LOG_MAX = float(np.log(1.6))
# How far (fraction, plus 0.3 pt) a match's width and height may stray from
# the usual size of that symbol on the map. Genuine copies agree to a few
# percent.
SIZE_TOLERANCE = 0.15
SIZE_MIN_SAMPLES = 3
# Share of a vector symbol's ink the rendered page must show where the
# path says it is (anti-aliasing at the edges accounts for the rest).
DRAWN_MIN = 0.8
RENDER_PAD = 1.0  # pt of margin around a shape drawn on its own

# A symbol inside a room's block belongs to the nearest label in that block;
# one outside every block to a label within this distance (pt). Anything
# further is on a public deck (deck chairs read as squares, and so on).
SYMBOL_REACH_PT = 3.0
# Connecting crosses sit in the margin outside the hull, level with the
# wall between the two rooms, or between two labels on one row. How far
# (pt) the cross may sit from the rooms' labels, across and along the row.
CONNECT_REACH_X = 25.0
CONNECT_REACH_Y = 10.0

CABIN_REF_RE = re.compile(r"\b([A-Z]{1,2})-?(\d{4,5})\b")
AREA_RE = re.compile(r"Approximately\s+([\d,]+)(?:\s*[–-]\s*([\d,]+))?\s*sq\.\s*ft\.?\s*(including [^.]*)?", re.I)
CATEGORY_WIDE_RE = re.compile(r"\bAll ([A-Z]{1,2})-category\b")
CODES_RE = re.compile(r"^[A-Z]{1,2}(?:\s+[A-Z]{1,2})*$")

# Stable keys for the legend's entries, matched against its wording. The
# wording differs a little between ships ("Partially obstructed view" vs
# "Partial sea view"), so these are patterns, tried in order.
FEATURE_KEYS = [
    (r"^quad\b.*sofa bed for 2", "quad_sofa"),
    (r"^quad\b.*upper", "quad_upper"),
    (r"^triple\b.*upper", "triple_upper"),
    (r"^triple\b.*sofa", "triple_sofa"),
    (r"^double\b", "double_only"),
    (r"^partially obstructed", "partial_view"),
    (r"^partial sea view", "partial_view"),
    (r"^fully obstructed", "obstructed_view"),
    (r"^connecting", "connecting"),
    (r"^floor-to-ceiling", "floor_to_ceiling_windows"),
    (r"^shower only", "shower_only"),
    (r"^single sink vanity, bathtub only", "single_sink_tub_only"),
    (r"^single sink vanity", "single_sink"),
    (r"^uncovered verandah", "uncovered_verandah"),
    (r"part solid steel", "part_steel_railing"),
    (r"solid steel", "steel_railing"),
    (r"^fully accessible with single side", "accessible_single_side"),
    (r"^fully accessible", "accessible_full"),
    (r"^ambulatory accessible", "accessible_ambulatory"),
]
CONNECTING = "connecting"


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def feature_key(label: str) -> str:
    low = label.lower()
    for pattern, key in FEATURE_KEYS:
        if re.search(pattern, low):
            return key
    return _slug(re.split(r"[(:]", label)[0])


def _clean(text: str) -> str:
    # The legend's text runs carry stray control characters (BEL, BS) where
    # its symbols were once typeset as glyphs.
    text = re.sub(r"[\x00-\x08\x0b-\x1f\u00ad]", "", text).replace("\t", " ")
    text = re.sub(r"\s+", " ", text).strip()
    # Lines broken at a hyphen ("queen-" / "size") rejoin without the space.
    return re.sub(r"(\w)- (\w)", r"\1-\2", text)


def _is_heading(text: str) -> bool:
    # Headings are set in caps; so are lists of stateroom numbers, which
    # carry digits.
    return text.isupper() and not any(c.isdigit() for c in text)


def _lines(page: fitz.Page, x_range: tuple[float, float], y0: float = BODY_Y0) -> list[dict]:
    """Text lines starting inside a column, top to bottom, each with its
    spans (text + whether bold)."""
    out = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            x, y = line["bbox"][0], line["bbox"][1]
            if not (x_range[0] <= x < x_range[1] and y >= y0):
                continue
            spans = [{"text": s["text"], "bold": "Bold" in s["font"], "font": s["font"]}
                     for s in line["spans"] if s["text"].strip()]
            if spans:
                out.append({"bbox": fitz.Rect(line["bbox"]), "spans": spans,
                            "text": _clean(" ".join(s["text"] for s in spans))})
    out.sort(key=lambda l: (round(l["bbox"].y0, 1), l["bbox"].x0))
    return out


# --- Symbols as pictures ----------------------------------------------------

def textless_page(src: fitz.Document, pno: int) -> tuple[fitz.Document, fitz.Page]:
    """A copy of the page with every glyph removed and all graphics kept."""
    doc = fitz.open()
    doc.insert_pdf(src, from_page=pno, to_page=pno)
    page = doc[0]
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                page.add_redact_annot(fitz.Rect(span["bbox"]), fill=False)
    page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE,
                          graphics=fitz.PDF_REDACT_LINE_ART_NONE,
                          text=fitz.PDF_REDACT_TEXT_REMOVE)
    return doc, page


def _shapes(page: fitz.Page, clip: fitz.Rect, size: tuple[float, float]) -> list[tuple[fitz.Rect, np.ndarray]]:
    """Small ink shapes inside `clip`: (box in page points, ink mask)."""
    z = SYMBOL_ZOOM
    pix = page.get_pixmap(matrix=fitz.Matrix(z, z), clip=clip, alpha=False)
    rgb = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)
    ink = np.all(rgb < INK_MAX, axis=2)
    joined = ndimage.binary_dilation(ink, iterations=max(1, round(SYMBOL_JOIN_PT * z)))
    labels, _ = ndimage.label(joined, structure=np.ones((3, 3)))
    lo, hi = size
    boxes = []
    for sl in ndimage.find_objects(labels):
        if sl is None:
            continue
        h, w = (sl[0].stop - sl[0].start) / z, (sl[1].stop - sl[1].start) / z
        if lo <= w <= hi and lo <= h <= hi:
            boxes.append(sl)

    # A ring around a dot (the "triple, upper" symbol) is two shapes, the
    # second wholly inside the first's box: keep the outer one only.
    def inside(a, b):
        return (a is not b and b[0].start <= a[0].start and a[0].stop <= b[0].stop
                and b[1].start <= a[1].start and a[1].stop <= b[1].stop)
    boxes = [a for a in boxes if not any(inside(a, b) for b in boxes)]

    out = []
    for ys, xs in boxes:
        rect = fitz.Rect(clip.x0 + xs.start / z, clip.y0 + ys.start / z,
                         clip.x0 + xs.stop / z, clip.y0 + ys.stop / z)
        out.append((rect, ink[ys, xs]))
    return out


def _vector_groups(page: fitz.Page, clip: fitz.Rect, size: tuple[float, float]) -> list[list[dict]]:
    """Small vector paths inside `clip`, grouped where their boxes overlap
    (a ring and its dot, the parts of the wheelchair). A group can also be
    two symbols printed side by side; detect_symbols splits those."""
    hi = size[1]
    paths = [d for d in page.get_drawings()
             if clip.contains(d["rect"]) and d["rect"].width <= hi and d["rect"].height <= hi]
    parent = list(range(len(paths)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    grown = [p["rect"] + (-SYMBOL_JOIN_PT, -SYMBOL_JOIN_PT, SYMBOL_JOIN_PT, SYMBOL_JOIN_PT) for p in paths]
    for i in range(len(paths)):
        for j in range(i + 1, len(paths)):
            if grown[i].intersects(grown[j]):
                parent[find(i)] = find(j)
    groups: dict[int, list[dict]] = {}
    for i, p in enumerate(paths):
        groups.setdefault(find(i), []).append(p)
    return list(groups.values())


def _render_paths(group: list[dict], size: tuple[float, float]) -> tuple[fitz.Rect, np.ndarray, tuple] | None:
    """Draw just these paths, alone, as an ink mask. None if the result
    isn't symbol-sized."""
    lo, hi = size
    # By hand: Rect's union skips empty rects, and a straight line's rect
    # is empty.
    rect = fitz.Rect(min(p["rect"].x0 for p in group), min(p["rect"].y0 for p in group),
                     max(p["rect"].x1 for p in group), max(p["rect"].y1 for p in group))
    if not (lo <= max(rect.width, rect.height) <= hi):
        return None
    pad = RENDER_PAD
    doc = fitz.open()
    canvas = doc.new_page(width=rect.width + 2 * pad, height=rect.height + 2 * pad)
    shift = fitz.Point(rect.x0 - pad, rect.y0 - pad)
    shape = canvas.new_shape()
    for p in group:
        for item in p["items"]:
            op, pts = item[0], [v - shift for v in item[1:] if isinstance(v, fitz.Point)]
            if op == "l":
                shape.draw_line(*pts)
            elif op == "c":
                shape.draw_bezier(*pts)
            elif op == "re":
                shape.draw_rect(fitz.Rect(item[1]) - (shift.x, shift.y, shift.x, shift.y))
            elif op == "qu":
                q = item[1]
                shape.draw_quad(fitz.Quad(q.ul - shift, q.ur - shift, q.ll - shift, q.lr - shift))
        shape.finish(fill=p.get("fill"), color=p.get("color"), width=p.get("width") or 0,
                     closePath=p.get("closePath", False), even_odd=p.get("even_odd", False),
                     lineCap=max(p.get("lineCap") or (0,)), lineJoin=p.get("lineJoin") or 0)
    shape.commit()
    z = SYMBOL_ZOOM
    pix = canvas.get_pixmap(matrix=fitz.Matrix(z, z), alpha=False)
    rgb = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)
    ink = np.all(rgb < INK_MAX, axis=2)
    doc.close()
    return (rect, ink, _signature(group)) if ink.any() else None


def _vector_shapes(page: fitz.Page, clip: fitz.Rect, size: tuple[float, float]) -> list[tuple[fitz.Rect, np.ndarray, tuple]]:
    """Every group from _vector_groups, rendered."""
    return [shape for shape in (_render_paths(g, size) for g in _vector_groups(page, clip, size)) if shape]


def _signature(paths: list[dict]) -> tuple:
    """How a symbol is built: each path's operators and whether it's filled.
    Stroke styling is left out; the legend and the map differ there."""
    return tuple(sorted(("f" in (p.get("type") or ""), "".join(i[0] for i in p["items"])) for p in paths))


def _template(mask: np.ndarray) -> np.ndarray:
    """The shape scaled to fit a fixed square (aspect kept), its strokes
    thickened to a common minimum (the legend draws its symbols larger but
    with the same line weight, so they'd otherwise look spidery next to the
    map's), then blurred so anti-aliasing differences don't count."""
    ys, xs = np.nonzero(mask)
    if not len(ys):
        return np.zeros((TEMPLATE_PX, TEMPLATE_PX))
    mask = mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1].astype(float)
    scale = (TEMPLATE_PX - 6) / max(mask.shape)
    scaled = ndimage.zoom(mask, scale, order=1) > 0.3
    out = np.zeros((TEMPLATE_PX, TEMPLATE_PX), bool)
    oy, ox = (TEMPLATE_PX - scaled.shape[0]) // 2, (TEMPLATE_PX - scaled.shape[1]) // 2
    out[oy:oy + scaled.shape[0], ox:ox + scaled.shape[1]] = scaled
    if STROKE_PX:
        out = ndimage.binary_dilation(out, iterations=STROKE_PX)
    return ndimage.gaussian_filter(out.astype(float), BLUR_SIGMA)


def _similarity(a: np.ndarray, b: np.ndarray) -> float:
    a, b = a - a.mean(), b - b.mean()
    return float((a * b).sum() / (np.sqrt((a * a).sum() * (b * b).sum()) + 1e-9))


# --- Legend -----------------------------------------------------------------

def parse_legend(page: fitz.Page, textless: fitz.Page) -> dict:
    """The intro paragraph and both symbol legends from the left column.

    Returns {"intro", "features": [{key, label, detail, group, cabins}],
    "templates": [(key, template)]}."""
    lines = _lines(page, LEFT_COLUMN)
    heads = [l for l in lines if "SYMBOL LEGEND" in l["text"].upper()]
    if not heads:
        return {"intro": None, "features": [], "templates": []}
    # Line boxes run a few points taller than their glyphs.
    start = heads[0]["bbox"].y0 + 8
    end = next((l["bbox"].y0 for l in lines
                if l["bbox"].y0 > start and l["text"].lower().startswith("for more information")),
               max(l["bbox"].y1 for l in lines))
    access_y = next((l["bbox"].y0 for l in lines if l["bbox"].y0 > start
                     and l["text"].upper().startswith("ACCESSIBILITY")), end)

    intro_lines = [l["text"] for l in lines if l["bbox"].y1 <= heads[0]["bbox"].y0
                   and not _is_heading(l["text"])]
    intro = _clean(" ".join(intro_lines))
    # Keep only the equipment sentence; the rest is about the brochure.
    m = re.search(r"All staterooms[^.]*\.", intro)
    intro = m.group(0) if m else None

    clip = fitz.Rect(LEGEND_SYMBOL_X[0], start, LEGEND_SYMBOL_X[1], end)
    symbols = _vector_shapes(textless, clip, LEGEND_SYMBOL_SIZE)
    if not symbols:
        symbols = [(rect, mask, None) for rect, mask in _shapes(textless, clip, LEGEND_SYMBOL_SIZE)]
    symbols.sort(key=lambda s: s[0].y0)

    # Each line belongs to the last symbol at or above it, so wrapped
    # entries keep their continuation lines.
    bodies: list[list[dict]] = [[] for _ in symbols]
    for line in lines:
        y = line["bbox"].y0
        if not (start <= y < end) or _is_heading(line["text"]):
            continue
        owner = [i for i, (rect, _, _) in enumerate(symbols) if rect.y0 <= y + 5]
        if owner:
            bodies[owner[-1]].append(line)

    features, templates = [], []
    for (rect, mask, sig), body in zip(symbols, bodies):
        if not body:
            continue
        group = "accessibility" if rect.y0 > access_y else "stateroom"
        spans = [s for l in body for s in l["spans"]]
        bold = _clean(" ".join(s["text"] for s in spans if s["bold"])).rstrip(":")
        text = _clean(" ".join(l["text"] for l in body))
        if bold and text.startswith(bold):
            label, detail = bold, text[len(bold):].lstrip(": ").strip()
        else:
            label, detail = text, None
        key = feature_key(label)
        features.append({
            "key": key, "label": label, "detail": detail or None, "group": group,
            "cabins": [f"{c}{n}" for c, n in CABIN_REF_RE.findall(detail or "")],
        })
        templates.append((key, _template(mask), sig, (rect.width, rect.height)))
    return {"intro": intro, "features": features, "templates": templates}


def detect_symbols(textless: fitz.Page, templates: list[tuple], warn) -> list[dict]:
    """Every legend symbol stamped on the map: [{key, rect (page pt), score}]."""
    clip = fitz.Rect(MAP_X0, BODY_Y0 - 30, textless.rect.width, textless.rect.height)
    def classify(rect, mask, sig):
        t = _template(mask)
        best: dict[str, float] = {}
        for key, ref, ref_sig, (lw, lh) in templates:
            # Matching is scale-free, so check the proportions separately: a
            # lone stroke is not a cross.
            if abs(np.log((rect.width + 0.5) / (rect.height + 0.5) * (lh + 0.5) / (lw + 0.5))) > ASPECT_LOG_MAX:
                continue
            score = _similarity(t, ref) + (SIGNATURE_BONUS if sig and sig == ref_sig else 0)
            best[key] = max(best.get(key, -1.0), score)
        scores = sorted(((v, k) for k, v in best.items()), reverse=True)
        if not scores or scores[0][0] < MATCH_MIN:
            return None
        score, key = scores[0]
        if len(scores) > 1 and score - scores[1][0] < MATCH_MARGIN:
            warn(f"ambiguous symbol at {rect.x0:.0f},{rect.y0:.0f}: "
                 f"{key} {score:.2f} vs {scores[1][1]} {scores[1][0]:.2f}")
            return None
        return {"key": key, "rect": rect, "score": round(score, 3)}

    # Inline vector symbols are matched as drawn on their own. Symbols nested
    # in form XObjects (the connecting crosses) don't show up as drawings,
    # so the rendered page fills in wherever the vector pass found nothing.
    # PyMuPDF reports paths inside some form XObjects without the form's
    # transform, so a path can claim to be somewhere it isn't drawn (even
    # off the page). Keep a vector match only where the rendered page has
    # the same ink.
    z = SYMBOL_ZOOM
    pix = textless.get_pixmap(matrix=fitz.Matrix(z, z), clip=clip, alpha=False)
    page_ink = np.all(np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n) < INK_MAX, axis=2)

    def drawn_there(rect, mask):
        pad = RENDER_PAD
        x0, y0 = round((rect.x0 - pad - clip.x0) * z), round((rect.y0 - pad - clip.y0) * z)
        h, w = mask.shape
        if x0 < 0 or y0 < 0 or y0 + h > page_ink.shape[0] or x0 + w > page_ink.shape[1]:
            return False
        window = page_ink[y0:y0 + h, x0:x0 + w]
        return (window & mask).sum() >= DRAWN_MIN * mask.sum()

    def match(paths):
        shape = _render_paths(paths, MAP_SYMBOL_SIZE)
        return classify(*shape) if shape and drawn_there(shape[0], shape[1]) else None

    # A group that isn't one symbol as a whole is several printed close
    # together (a cross beside a star): try its paths one by one.
    found = []
    for group in _vector_groups(textless, clip, MAP_SYMBOL_SIZE):
        hit = match(group)
        if hit:
            found.append(hit)
        elif len(group) > 1:
            found += [h for h in (match([p]) for p in group) if h]
    for rect, mask in _shapes(textless, clip, MAP_SYMBOL_SIZE):
        if not any(rect.intersects(hit["rect"]) for hit in found):
            hit = classify(rect, mask, None)
            if hit:
                found.append(hit)
    return found


# --- Category descriptions --------------------------------------------------

def parse_categories(page: fitz.Page) -> dict[str, dict]:
    """The middle column: section headings ("VERANDAH SUITES"), then for each
    group of categories a row of codes, a bold name and its description,
    ending in the approximate area."""
    out: dict[str, dict] = {}
    section, codes, name, body = None, [], None, []

    def flush():
        if not codes or name is None:
            return
        text = _clean(" ".join(body)).lstrip(": ")
        area = None
        m = AREA_RE.search(text)
        if m:
            lo = int(m.group(1).replace(",", ""))
            hi = int(m.group(2).replace(",", "")) if m.group(2) else lo
            area = {"min": lo, "max": hi, "note": (m.group(3) or "").strip(" .") or None}
            text = text[:m.start()].strip()
        for code in codes:
            out[code] = {"code": code, "section": section, "name": name,
                         "description": text, "area": area}

    for line in _lines(page, MIDDLE_COLUMN):
        if line["bbox"].x0 > MIDDLE_COLUMN[0] + 120 and line["bbox"].y0 > 650:
            break  # the "<Deck name>" caption under the profile drawing
        first = line["spans"][0]
        if first["bold"] and line["text"].isupper() and not CODES_RE.match(line["text"]):
            flush()
            section, codes, name, body = _titlecase(line["text"]), [], None, []
        elif all(s["bold"] for s in line["spans"]) and CODES_RE.match(line["text"]):
            if name is not None:
                flush()
                codes, name, body = [], None, []
            codes += line["text"].split()
        elif first["bold"] and name is None and codes:
            name = _clean(first["text"]).rstrip(":")
            body.append(" ".join(s["text"] for s in line["spans"][1:]))
        elif name is not None:
            body.append(line["text"])
    flush()
    return out


def _titlecase(text: str) -> str:
    return " ".join(w[:1].upper() + w[1:].lower() for w in _clean(text).split())


# --- Putting symbols on rooms -----------------------------------------------

def _pt_box(label: dict, crop: fitz.Rect, key: str = None) -> fitz.Rect:
    b = label[key] if key else label
    return fitz.Rect(crop.x0 + b["x"] * crop.width, crop.y0 + b["y"] * crop.height,
                     crop.x0 + (b["x"] + b["w"]) * crop.width, crop.y0 + (b["y"] + b["h"]) * crop.height)


def _gap(a: fitz.Rect, b: fitz.Rect) -> float:
    dx = max(0.0, max(a.x0, b.x0) - min(a.x1, b.x1))
    dy = max(0.0, max(a.y0, b.y0) - min(a.y1, b.y1))
    return float(np.hypot(dx, dy))


def _row_cost(symbol: fitz.Rect, label: fitz.Rect) -> float:
    """How unlikely a symbol is to belong to a label. Symbols sit on the
    label's line, before or after it, and a diagonal neighbour can be just
    as close by plain distance; so being off the line costs double. Labels
    set sideways (taller than wide, at the bow) run the other way."""
    s, l = (symbol.tl + symbol.br) / 2, (label.tl + label.br) / 2
    if label.width >= label.height:
        return 2 * abs(s.y - l.y) + max(0.0, label.x0 - symbol.x1, symbol.x0 - label.x1)
    return 2 * abs(s.x - l.x) + max(0.0, label.y0 - symbol.y1, symbol.y0 - label.y1)


def cabin_id(label: dict) -> str:
    return f"{label['number']}{label['suffix'] or ''}"


def _connected_pair(cross: fitz.Rect, labels: list[fitz.Rect]) -> tuple[int, int] | None:
    """The two rooms a connecting cross joins, as indexes into `labels`."""
    c = (cross.tl + cross.br) / 2
    mid = lambda r: (r.tl + r.br) / 2

    # Between two labels on one row.
    row = [i for i, r in enumerate(labels) if abs(mid(r).y - c.y) < 2]
    left = [i for i in row if labels[i].x1 <= c.x + 1 and c.x - labels[i].x1 < 4]
    right = [i for i in row if labels[i].x0 >= c.x - 1 and labels[i].x0 - c.x < 4]
    if left and right:
        return (max(left, key=lambda i: labels[i].x1), min(right, key=lambda i: labels[i].x0))

    # Beside a column of rooms, level with the wall between two of them:
    # the nearest column, then the nearest label above and below in it.
    def dx(r):
        return max(0.0, r.x0 - c.x, c.x - r.x1)
    near = [i for i, r in enumerate(labels)
            if dx(r) < CONNECT_REACH_X and abs(mid(r).y - c.y) < CONNECT_REACH_Y]
    if near:
        closest = min(dx(labels[i]) for i in near)
        column = [i for i in near if dx(labels[i]) < closest + 3]
        above = [i for i in column if mid(labels[i]).y < c.y]
        below = [i for i in column if mid(labels[i]).y > c.y]
        if above and below:
            return (max(above, key=lambda i: mid(labels[i]).y), min(below, key=lambda i: mid(labels[i]).y))

    # Above or below a row of rooms (the bow, where labels run vertically),
    # level with the wall between two of them.
    def dy(r):
        return max(0.0, r.y0 - c.y, c.y - r.y1)
    near = [i for i, r in enumerate(labels)
            if dy(r) < CONNECT_REACH_X and abs(mid(r).x - c.x) < CONNECT_REACH_Y]
    if near:
        closest = min(dy(labels[i]) for i in near)
        row = [i for i in near if dy(labels[i]) < closest + 3]
        left = [i for i in row if mid(labels[i]).x < c.x]
        right = [i for i in row if mid(labels[i]).x > c.x]
        if left and right:
            return (max(left, key=lambda i: mid(labels[i]).x), min(right, key=lambda i: mid(labels[i]).x))
    return None


def assign_symbols(labels: list[dict], symbols: list[dict], crop: fitz.Rect,
                   deck_number: int, warn) -> list[tuple[dict, list[dict]]]:
    """Work out which stateroom(s) each symbol is printed on: one room, or
    for a connecting cross the pair it joins. Symbols on no room (deck
    chairs and the like on public decks) are dropped. `crop` is the deck's
    crop box in page points, the frame the labels' normalized boxes are
    relative to. Nothing is recorded on the labels until apply_symbols."""
    cabins = [l for l in labels if l["kind"] == "cabin"]
    boxes = [(_pt_box(c, crop), _pt_box(c, crop, "block") if c.get("block") else None) for c in cabins]
    out = []
    for sym in symbols:
        r = sym["rect"]
        center = (r.tl + r.br) / 2
        if sym["key"] == CONNECTING:
            pair = _connected_pair(r, [label for label, _ in boxes])
            if pair:
                out.append((sym, [cabins[i] for i in pair]))
            else:
                warn(f"deck {deck_number}: connecting mark at {r.x0:.0f},{r.y0:.0f} has no room pair")
            continue
        inside = [i for i, (_, block) in enumerate(boxes) if block and block.contains(center)]
        pool = inside or [i for i, (label, _) in enumerate(boxes) if _gap(r, label) < SYMBOL_REACH_PT]
        if pool:
            out.append((sym, [cabins[min(pool, key=lambda i: _row_cost(r, boxes[i][0]))]]))
    return out


def apply_symbols(assignments: list[tuple[dict, list[dict]]], all_labels, warn) -> None:
    """Record each symbol on its room(s), first dropping matches the wrong
    size for their symbol: a stair stub read as a cross, a porthole ring
    read as the triple-berth circle. Every copy of a symbol is printed at
    one size throughout a ship's plans, so the sizes of a symbol's matches
    on staterooms form a sharp mode, and look-alikes scatter around it."""
    sizes: dict[str, Counter] = {}
    for sym, _ in assignments:
        r = sym["rect"]
        sizes.setdefault(sym["key"], Counter())[(round(r.width, 1), round(r.height, 1))] += 1
    reference = {}
    for key, counts in sizes.items():
        size, count = counts.most_common(1)[0]
        if count >= SIZE_MIN_SAMPLES:
            reference[key] = size

    for label in all_labels:
        if label["kind"] == "cabin":
            label.setdefault("features", [])
    for sym, rooms in assignments:
        want = reference.get(sym["key"])
        r = sym["rect"]
        if want and not all(abs(got - w) <= SIZE_TOLERANCE * w + 0.3
                            for got, w in zip((r.width, r.height), want)):
            continue
        for room in rooms:
            if sym["key"] not in room["features"]:
                room["features"].append(sym["key"])
        if sym["key"] == CONNECTING:
            a, b = rooms
            for x, y in ((a, b), (b, a)):
                x.setdefault("connectsTo", [])
                if cabin_id(y) not in x["connectsTo"]:
                    x["connectsTo"].append(cabin_id(y))


def apply_text_references(decks: list[dict], legend: dict, categories: dict, warn) -> None:
    """Room-specific facts stated in words rather than symbols: the
    accessibility legend's room lists, and sentences in a category's
    description naming a room ("Stateroom FB1172 is triple capacity only")."""
    by_number = {}
    for deck in decks:
        for label in deck["labels"]:
            if label["kind"] == "cabin":
                by_number[cabin_id(label)] = label

    def find(ref: str):
        m = CABIN_REF_RE.fullmatch(ref)
        category, number = m.group(1), m.group(2)
        label = by_number.get(number)
        if label is None:
            warn(f"legend names stateroom {ref}, which isn't on any deck")
        elif label["category"] != category:
            warn(f"legend names {ref} but the plan prints {label['category']}{number}")
        return label

    # The accessibility legend lists its rooms and the map marks them too:
    # check the two agree, then take the union.
    for feature in legend["features"]:
        if not feature["cabins"]:
            continue
        listed = {cabin_id(l) for l in (find(ref) for ref in feature["cabins"]) if l is not None}
        marked = {n for n, l in by_number.items() if feature["key"] in l.get("features", [])}
        for n in sorted(listed - marked):
            warn(f"{feature['key']}: {n} is in the legend but has no symbol on the map")
        for n in sorted(marked - listed):
            warn(f"{feature['key']}: {n} has the symbol on the map but isn't in the legend")
        for n in listed:
            features = by_number[n].setdefault("features", [])
            if feature["key"] not in features:
                features.append(feature["key"])
        # Each sentence names some rooms and then what they have ("...have a
        # roll-in shower only"); that clause is the room's own detail.
        for sentence in re.split(r"(?<=\.)\s+", feature["detail"] or ""):
            m = re.search(r"\bha(?:ve|s) (.+?)\.?$", sentence)
            if not m:
                continue
            clause = re.sub(r"^(?:a|an) ", "", m.group(1))
            clause = clause[:1].upper() + clause[1:]
            for c, n in CABIN_REF_RE.findall(sentence):
                label = by_number.get(n)
                if label is not None:
                    label.setdefault("featureNotes", {})[feature["key"]] = clause

    for category in categories.values():
        category.setdefault("notes", [])
    for category in list(categories.values()):
        sentences = re.split(r"(?<=\.)\s+", category["description"])
        kept = []
        for sentence in sentences:
            # "All VH-category staterooms have partially obstructed views."
            # turns up under the VB/VF group: it's about VH.
            m = CATEGORY_WIDE_RE.search(sentence)
            if m:
                target = categories.get(m.group(1))
                if target is None:
                    warn(f"note about unknown category {m.group(1)}: {sentence}")
                elif sentence not in target["notes"]:
                    target["notes"].append(sentence)
                continue
            refs = CABIN_REF_RE.findall(sentence)
            if not refs:
                kept.append(sentence)
                continue
            for c, n in refs:
                label = find(f"{c}{n}")
                if label is not None and sentence not in label.setdefault("notes", []):
                    label["notes"].append(sentence)
        category["description"] = " ".join(kept)
