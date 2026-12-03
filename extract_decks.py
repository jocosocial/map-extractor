#!/usr/bin/env python3
"""
Batch-extract deck-map images (top-down ship diagrams) from Holland America
deck-plan PDFs in ./input into one combined PDF per ship in ./output, named
after the source file: no title header, no legend column - just the map,
one deck per page.

Alongside that PDF, each ship also gets a directory of per-deck PNGs and a
ship.json index of every label printed on every deck (see deckmeta.py), so
a client app can point at a named venue or stateroom rather than merely
open a deck.

Every deck of a given ship shares the exact same crop box (in PDF points),
computed once from the union of decks 1-3's actual ink content (the biggest
maps in the document, so their bounds safely contain every other deck's).
Applying one fixed box to every page keeps output geometry pixel-identical
across decks, so client apps get consistent framing/scale when switching
between them.

Usage:
    python3 extract_decks.py [input_dir] [output_dir] [--no-pdf|--no-png|--no-json]
"""
import argparse
import datetime
import hashlib
import json
import re
from pathlib import Path

import numpy as np
import pymupdf as fitz
from scipy import ndimage

import cabininfo
import deckmeta
import venues as venues_module

DEFAULT_INPUT_DIR = Path(__file__).parent / "input"
DEFAULT_OUTPUT_DIR = Path(__file__).parent / "output"

FILENAME_RE = re.compile(r"^hal-([a-z]+)-deckplan\.pdf$", re.IGNORECASE)

# Ship names for the codes FILENAME_RE pulls out of the input filenames.
SHIP_NAMES = {"ed": "Eurodam", "ko": "Koningsdam", "na": "Nieuw Amsterdam"}

# ship.json is versioned so a client can refuse an index it predates.
SCHEMA_VERSION = 1

# Render scale for the per-deck PNGs. The shared crop is ~704 pt tall, so
# this lands each image near 5,600 px on its long edge - the resolution the
# existing app assets already use.
PNG_ZOOM = 8.0

# Working bounding box (PDF points, letter page = 612x792) that safely
# contains the map column and its title for every deck, before the tighter
# per-ship auto-crop below: never starts left of x=386, and the title block
# ("DECK N-NAME" / "Staterooms ...") ends by y=60 on every page.
MAP_RECT = fitz.Rect(386, 60, 612, 792)

# Extra breathing room (pt) added around the auto-detected ink bounds.
PAD = 6
# Render resolution used to detect the true ink bounds (vector bboxes can
# overstate content - light background swatches behind labels, etc. - so
# actual pixels are the ground truth here).
ZOOM = 4.0
WHITE_THRESHOLD = 250

# Number of leading decks used as anchors to compute the shared crop box.
# Decks 1-3 are the largest maps in each ship's plan, so a box sized to them
# safely contains every smaller deck that follows.
ANCHOR_DECKS = 3

# How far a drawing's own origin must sit beyond keep.x0/keep.y0 (into the
# stripped legend/title area) before it's treated as template chrome to be
# removed outright, rather than real map content that merely bulges past
# the boundary (e.g. a theater wall, a ship's bow). Legend decorations -
# category-divider rules, the mini ship-profile icon, its caption box -
# consistently originate 45+ points into the stripped zone; real map
# geometry that pokes across the line starts within a few points of it.
BLEED_MARGIN = 40

# Connecting-room "+" markers sit in the corridor margin outside the hull
# outline, one per pair of connecting rooms whose numbers are printed in
# the side lists. Detected as small, mostly-white connected components in
# the rendered pixels (see remove_plus_symbols for why not vector/text
# based): each is roughly this square (pt) with only a thin cross actually
# inked, so its filled-pixel fraction of the bounding box is well below a
# solid glyph or icon's.
PLUS_ZOOM = 6
PLUS_SIZE_RANGE = (4.0, 7.5)      # pt, width and height
PLUS_ASPECT_TOLERANCE = 1.2       # pt, max |width - height|
PLUS_FILL_RANGE = (0.18, 0.30)    # inked-pixel fraction of bounding box


_REPEATED_CHAR_RE = re.compile(r"^(.)\1+$")


def _span_color(span: dict) -> tuple[float, float, float]:
    srgb = span["color"]
    return (((srgb >> 16) & 255) / 255, ((srgb >> 8) & 255) / 255, (srgb & 255) / 255)


def preserve_fonts(page: fitz.Page) -> dict[str, bytes]:
    """Extract every font actually used on this page before any redaction
    touches it. apply_redactions() resubsets fonts in place as part of
    rewriting the content stream, and for this particular embedded font
    that resubsetting corrupts specific glyphs (see fix_corrupted_glyphs) -
    confirmed by rendering the page before any redaction, where the glyphs
    are still correct. Keeping these untouched bytes means later fixes can
    redraw in the real original typeface instead of a mismatched
    substitute. Returns {span-reported font name: font file bytes}.

    These are re-inserted as a page resource right before each use rather
    than once up front: apply_redactions() rewrites the resource
    dictionary to match the redacted content stream, and drops any font
    resource not yet referenced by an actual text-show operator - which an
    early, unused insertion never is until the fix functions draw with it."""
    fonts: dict[str, bytes] = {}
    for xref, _ext, _type, basefont, _name, _enc in page.get_fonts():
        name = basefont.split("+", 1)[-1]  # strip subset tag, e.g. "ABCDEF+"
        if name not in fonts:
            _, _, _, buf = page.parent.extract_font(xref)
            fonts[name] = buf
    return fonts


def _use_font(page: fitz.Page, font_bytes: dict[str, bytes], font_cache: dict[str, str], name: str) -> str:
    """Re-insert one of the preserve_fonts() bytes as a page resource,
    right before it's actually used - see preserve_fonts for why this
    can't just happen once up front."""
    if name not in font_cache:
        alias = f"safe{len(font_cache)}"
        page.insert_font(fontname=alias, fontbuffer=font_bytes[name])
        font_cache[name] = alias
    return font_cache[name]


def dedupe_labels(page: fitz.Page, font_bytes: dict[str, bytes]) -> None:
    """Venue-name labels (room names like the ship's Rembrandt-themed
    lounges) are drawn twice at the exact same position/font/size in the
    source PDF - an authoring artifact, invisible when rendered since the
    duplicate perfectly overlaps, but it leaves copy/paste and search text
    doubled (e.g. "HUDSONHUDSON"). Collapse each duplicate pair back to a
    single real text draw rather than leaving it or deleting it outright."""
    groups: dict[tuple[str, tuple[float, ...]], list[dict]] = {}
    for block in page.get_text("dict")["blocks"]:
        if block["type"] != 0:
            continue
        for line in block["lines"]:
            for span in line["spans"]:
                key = (span["text"], tuple(round(v, 1) for v in span["bbox"]))
                groups.setdefault(key, []).append(span)

    dupes = [spans[0] for spans in groups.values() if len(spans) > 1]
    if not dupes:
        return

    for span in dupes:
        page.add_redact_annot(fitz.Rect(span["bbox"]), fill=False)
    # graphics=0: this pass only removes the duplicated text runs, and must
    # not touch any vector paths (room-color fills, walls) sharing the area.
    page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_REMOVE, graphics=0)

    font_cache: dict[str, str] = {}
    for span in dupes:
        alias = _use_font(page, font_bytes, font_cache, span["font"])
        page.insert_text(
            span["origin"], span["text"],
            fontname=alias, fontsize=span["size"], color=_span_color(span),
        )


def fix_corrupted_glyphs(page: fitz.Page, font_bytes: dict[str, bytes]) -> None:
    """Single-letter icon labels (M/W/E for restrooms/elevators) come out
    doubled too (e.g. an elevator box reading "EE" instead of "E"), but
    that isn't a duplicate text run like dedupe_labels handles above - it's
    PyMuPDF's own apply_redactions() corrupting this particular embedded,
    subsetted font when it resubsets it during redaction (confirmed: the
    doubling is entirely absent until the first apply_redactions() call
    touching this page, and stable after). Since the page's own font
    resource is what's broken, redraw using the pristine copy preserve_fonts
    made before any redaction happened, in the real original typeface
    rather than a mismatched substitute. Must run after all of this page's
    own apply_redactions() calls (i.e. after strip_to_map), since that's
    when the corruption actually appears."""
    fixes = []
    for block in page.get_text("dict")["blocks"]:
        if block["type"] != 0:
            continue
        for line in block["lines"]:
            for span in line["spans"]:
                m = _REPEATED_CHAR_RE.match(span["text"].strip())
                if m:
                    fixes.append((span, m.group(1)))
    if not fixes:
        return

    for span, _char in fixes:
        page.add_redact_annot(fitz.Rect(span["bbox"]), fill=False)
    page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_REMOVE, graphics=0)

    font_cache: dict[str, str] = {}
    font_obj_cache: dict[str, fitz.Font] = {}
    for span, char in fixes:
        alias = _use_font(page, font_bytes, font_cache, span["font"])
        if span["font"] not in font_obj_cache:
            font_obj_cache[span["font"]] = fitz.Font(fontbuffer=font_bytes[span["font"]])
        size = span["size"]
        width = font_obj_cache[span["font"]].text_length(char, fontsize=size)
        cx = (span["bbox"][0] + span["bbox"][2]) / 2
        origin = (cx - width / 2, span["origin"][1])
        page.insert_text(origin, char, fontname=alias, fontsize=size, color=_span_color(span))


def capture_pristine_word_rects(page: fitz.Page) -> list[fitz.Rect]:
    """Snapshot every word's bounding box before any redaction touches the
    page, in absolute page coordinates (before cropping shifts the origin).
    See remove_synthetic_garbage for why."""
    return [fitz.Rect(w[:4]) for w in page.get_text("words")]


def remove_synthetic_garbage(page: fitz.Page, pristine_rects: list[fitz.Rect]) -> None:
    """apply_redactions() corrupting this font (see fix_corrupted_glyphs)
    isn't limited to doubling single characters - on some decks it also
    fabricates short, nonsense text fragments (e.g. "RABELLA", "ARY") out
    of thin air, in areas that were blank whitespace before any redaction
    ran. There's no original word to recover here (confirmed: the text
    doesn't exist anywhere in the page's pristine content, not even
    garbled), so the fix is simply to detect and remove it: any word in
    the current page with no corresponding word nearby in the pristine
    snapshot is fabricated and gets redacted away. Must run after every
    other redaction pass (i.e. last), since it needs the final text layout
    to check against the pristine baseline."""
    # get_text() reports coordinates relative to the *current* cropbox;
    # the pristine snapshot was taken before cropping, in absolute page
    # coordinates - translate back to compare like with like.
    origin = page.cropbox.top_left
    tolerance = 3  # pt of slack for our own redraws' slightly-adjusted bboxes
    expanded = [r + (-tolerance, -tolerance, tolerance, tolerance) for r in pristine_rects]

    garbage = []
    for w in page.get_text("words"):
        wrect_abs = fitz.Rect(w[:4]) + (origin.x, origin.y, origin.x, origin.y)
        if not any(wrect_abs.intersects(r) for r in expanded):
            garbage.append(fitz.Rect(w[:4]))
    if not garbage:
        return

    for rect in garbage:
        page.add_redact_annot(rect, fill=False)
    page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_REMOVE, graphics=0)


def strip_to_map(page: fitz.Page, keep: fitz.Rect) -> None:
    """Permanently remove everything outside `keep` (title, legend column,
    header banner, hidden a11y text) rather than merely hiding it, so it
    can't leak into search/selection later."""
    # Legend decorations (category-divider rules, the mini ship-profile
    # icon, its caption box) that originate well into the stripped zone but
    # poke a sliver across the boundary: real map content that merely
    # bulges past the boundary starts close to it, so gate on how far into
    # the stripped zone the drawing originates. Applied in its own pass,
    # before the blanket strip redactions below: combining them in a single
    # apply_redactions call makes PyMuPDF's graphics=1 containment test
    # miss these (reproducibly - a fully-contained small path stops being
    # recognized as such once a second, much larger redaction rectangle is
    # pending in the same call), leaving stray hairline fragments behind.
    for d in page.get_drawings():
        drect = d["rect"]
        # Inflated a couple points on every side: get_drawings() reports
        # mathematical path bounds, not stroke width, so a horizontal/
        # vertical line's rect is 0pt tall/wide - too thin an area to
        # redact - and would otherwise leave a hairline sliver behind.
        padded = drect + (-2, -2, 2, 2)
        if drect.x0 < keep.x0 - BLEED_MARGIN and drect.x1 > keep.x0:
            page.add_redact_annot(padded, fill=False)
        elif drect.y0 < keep.y0 - BLEED_MARGIN and drect.y1 > keep.y0:
            page.add_redact_annot(padded, fill=False)
    page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_REMOVE, graphics=1)

    for strip in (
        fitz.Rect(0, 0, keep.x0, page.rect.height),        # left of map
        fitz.Rect(keep.x0, 0, page.rect.width, keep.y0),   # above map
    ):
        if not strip.is_empty:
            page.add_redact_annot(strip, fill=False)

    # Some left-column text bleeds a few points past keep.x0/keep.y0 (e.g.
    # the small "<Deck Name>" caption under the mini ship-profile icon, the
    # page footer date). A plain rectangle redaction would clip such a
    # word's glyphs right at the boundary, leaving stray fragments visible
    # inside the kept region. Redact those words by their own full bbox
    # instead, so they're removed whole.
    words = [fitz.Rect(w[:4]) for w in page.get_text("words")]
    bleeding = [r for r in words if r.x0 < keep.x0 or r.y0 < keep.y0]

    # A legend paragraph can wrap such that one more word (a footnote
    # marker, a trailing bit of punctuation) lands just past keep.x0 on
    # the same line right after a word that does bleed - not caught above
    # since its own x0 already clears the boundary. Chase those same-line
    # continuations too, since they're never real map content.
    changed = True
    while changed:
        changed = False
        for r in words:
            if r in bleeding:
                continue
            if any(
                abs(r.y0 - b.y0) < 2 and 0 <= r.x0 - b.x1 < 12
                for b in bleeding
            ):
                bleeding.append(r)
                changed = True

    for wrect in bleeding:
        page.add_redact_annot(wrect, fill=False)

    # graphics=1 removes vector paths fully contained in the stripped
    # regions. Using graphics=2 here (remove on any touch) is too
    # aggressive: on several decks the hull-outline border is one
    # continuous path that dips left of keep.x0 at a bulge (e.g. a theater
    # or lounge overhang), so touch mode deletes the entire border instead
    # of just the offending sliver; the final crop already hides whatever
    # of that path falls outside the kept rect, so only fully-contained
    # paths need removing here.
    page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_REMOVE, graphics=1)
    page.set_cropbox(keep)


def remove_plus_symbols(page: fitz.Page, font_bytes: dict[str, bytes]) -> None:
    """Connecting-room "+" markers are drawn via a nested Form XObject
    rather than inline vector paths or text, so they don't show up in
    get_drawings() or get_text() at all - detect them from the rendered
    pixels instead. Each is a small, mostly-white square (a thin cross
    fills only about a quarter of its bounding box), a signature distinct
    from both the hull/room-grid lines (one large connected shape) and
    text glyphs (a much higher fill fraction) - see PLUS_* constants."""
    pix = page.get_pixmap(matrix=fitz.Matrix(PLUS_ZOOM, PLUS_ZOOM), alpha=False)
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    mask = np.any(arr < 128, axis=2)
    labeled, _ = ndimage.label(mask, structure=np.ones((3, 3)))

    lo, hi = PLUS_SIZE_RANGE
    rects = []
    for i, sl in enumerate(ndimage.find_objects(labeled), start=1):
        if sl is None:
            continue
        ys, xs = sl
        x0, y0 = xs.start / PLUS_ZOOM, ys.start / PLUS_ZOOM
        x1, y1 = xs.stop / PLUS_ZOOM, ys.stop / PLUS_ZOOM
        w, h = x1 - x0, y1 - y0
        if not (lo <= w <= hi and lo <= h <= hi and abs(w - h) < PLUS_ASPECT_TOLERANCE):
            continue
        area = (labeled[sl] == i).sum() / (PLUS_ZOOM * PLUS_ZOOM)
        fill = area / (w * h)
        if not (PLUS_FILL_RANGE[0] <= fill <= PLUS_FILL_RANGE[1]):
            continue
        # A cross has ink at its own center; a small ring/circle outline
        # (e.g. a lifeboat-davit icon) can coincidentally match the size
        # and fill-fraction checks above but is hollow in the middle.
        component = labeled[sl] == i
        cy, cx = component.shape[0] // 2, component.shape[1] // 2
        if not component[max(0, cy - 1):cy + 2, max(0, cx - 1):cx + 2].any():
            continue
        rects.append(fitz.Rect(x0, y0, x1, y1))
    if not rects:
        return

    # These markers are printed hard against the stateroom numbers on
    # either side (K6124 + K6131), close enough that their bounding boxes
    # touch. apply_redactions() drops every character whose box meets a
    # redaction rect, so redacting the marker alone silently rewrites the
    # neighboring room numbers in both the rendered map and its text layer
    # ("K6124" -> "K612"). Take the whole affected label out with the
    # marker and redraw it afterwards - the same remove-then-restore the
    # duplicate and corrupted-glyph passes above use.
    pads = [rect + (-1, -1, 1, 1) for rect in rects]
    damaged = [
        span
        for block in page.get_text("dict")["blocks"] if block["type"] == 0
        for line in block["lines"] for span in line["spans"]
        if any(pad.intersects(fitz.Rect(span["bbox"])) for pad in pads)
    ]

    for pad in pads:
        page.add_redact_annot(pad, fill=False)
    for span in damaged:
        page.add_redact_annot(fitz.Rect(span["bbox"]), fill=False)
    page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_REMOVE, graphics=1)

    font_cache: dict[str, str] = {}
    for span in damaged:
        alias = _use_font(page, font_bytes, font_cache, span["font"])
        page.insert_text(
            span["origin"], span["text"],
            fontname=alias, fontsize=span["size"], color=_span_color(span),
        )


def ink_bbox(page: fitz.Page, origin: fitz.Point) -> fitz.Rect:
    """Tight bounding box of actual rendered (non-white) pixels, in
    absolute page points (origin = this page's current cropbox offset)."""
    pix = page.get_pixmap(matrix=fitz.Matrix(ZOOM, ZOOM), alpha=False)
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    mask = np.any(arr < WHITE_THRESHOLD, axis=2)
    rows = np.where(mask.any(axis=1))[0]
    cols = np.where(mask.any(axis=0))[0]
    x0, x1 = cols.min() / ZOOM, (cols.max() + 1) / ZOOM
    y0, y1 = rows.min() / ZOOM, (rows.max() + 1) / ZOOM
    return fitz.Rect(x0, y0, x1, y1) + (origin.x, origin.y, origin.x, origin.y)


def extract_ship(src_path: Path, out_dir: Path, ship_code: str, *,
                 want_pdf: bool = True, want_png: bool = True, want_json: bool = True,
                 png_zoom: float = PNG_ZOOM, venues: dict | None = None) -> None:
    src = fitz.open(src_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{src_path.stem}_extracted{src_path.suffix}"
    asset_dir = out_dir / f"hal-{ship_code}"
    warnings: list[str] = []

    def warn(message: str) -> None:
        warnings.append(message)

    pages = []  # (page_doc, page, keep, tight_bbox, title, symbols)
    legend = None
    categories: dict[str, dict] = {}
    for pno in range(src.page_count):
        page_doc = fitz.open()
        page_doc.insert_pdf(src, from_page=pno, to_page=pno)
        page = page_doc[0]
        keep = MAP_RECT & page.rect

        # Read the deck's name and stateroom range before strip_to_map
        # removes the title block along with the rest of the page chrome.
        title = deckmeta.parse_deck_title(page, MAP_RECT.x0, MAP_RECT.y0)
        if not title:
            warn(f"page {pno + 1}: no deck title found; falling back to page order")
            title = {"number": pno + 1, "name": None, "title": None,
                     "roomStart": None, "roomEnd": None}
        elif title["number"] != pno + 1:
            warn(f"page {pno + 1}: title says deck {title['number']}; using page order")
            title["number"] = pno + 1

        # Stateroom details, read off the untouched page: the legend and
        # category columns are about to be stripped, and the map symbols
        # (connecting crosses especially) removed or damaged.
        textless_doc, textless = cabininfo.textless_page(src, pno)
        if legend is None or not legend["features"]:
            legend = cabininfo.parse_legend(page, textless)
        for code, info in cabininfo.parse_categories(page).items():
            if code in categories and categories[code] != info:
                warn(f"page {pno + 1}: category {code} is described differently than before")
            categories.setdefault(code, info)
        symbols = cabininfo.detect_symbols(textless, legend["templates"], warn)
        textless_doc.close()

        pristine_word_rects = capture_pristine_word_rects(page)
        font_bytes = preserve_fonts(page)
        dedupe_labels(page, font_bytes)
        strip_to_map(page, keep)
        fix_corrupted_glyphs(page, font_bytes)
        remove_synthetic_garbage(page, pristine_word_rects)
        # Last: a "+" touching a not-yet-cleaned corruption fragment reads
        # as one oversized blob and escapes detection, so this needs the
        # text passes above done first. Its own redaction can in turn
        # trigger fresh corruption, so re-run those two once more after.
        remove_plus_symbols(page, font_bytes)
        fix_corrupted_glyphs(page, font_bytes)
        remove_synthetic_garbage(page, pristine_word_rects)
        tight = ink_bbox(page, keep.top_left)
        pages.append((page_doc, page, keep, tight, title, symbols))
    src.close()

    # Shared crop box for every deck in this ship: the union of the anchor
    # decks' (1-3) ink bounds, so it contains every smaller deck too.
    anchors = pages[:ANCHOR_DECKS]
    x0 = min(p[3].x0 for p in anchors) - PAD
    y0 = min(p[3].y0 for p in anchors) - PAD
    x1 = max(p[3].x1 for p in anchors) + PAD
    y1 = max(p[3].y1 for p in anchors) + PAD
    # Decks 1-3 are the biggest maps by design, but not guaranteed to be
    # the widest/tallest on every single edge (e.g. a bow-area structure a
    # few tenths of a point wider on some other deck) - widen the box
    # rather than clip if any deck's own ink exceeds it.
    x0 = min(x0, min(p[3].x0 for p in pages) - PAD)
    y0 = min(y0, min(p[3].y0 for p in pages) - PAD)
    x1 = max(x1, max(p[3].x1 for p in pages) + PAD)
    y1 = max(y1, max(p[3].y1 for p in pages) + PAD)
    shared = fitz.Rect(x0, y0, x1, y1) & MAP_RECT

    if want_png or want_json:
        asset_dir.mkdir(parents=True, exist_ok=True)

    combined = fitz.open()
    decks = []
    assignments = []
    image_sizes = set()
    for i, (page_doc, page, keep, tight, title, symbols) in enumerate(pages, start=1):
        final = shared & keep
        page.set_cropbox(final)
        if want_pdf:
            combined.insert_pdf(page_doc, from_page=0, to_page=0)

        image_name = f"deck{i}.png"
        if want_png:
            hull_x_pt = (tight.x0 - final.x0, tight.x1 - final.x0)
            image_sizes.add(deckmeta.render_deck_png(page, asset_dir / image_name, png_zoom, hull_x_pt))
        elif (asset_dir / image_name).exists():
            # Not re-rendered, but ship.json still has to describe the PNG that's there: clients
            # need imagePx to place anything on it.
            existing = fitz.Pixmap(str(asset_dir / image_name))
            image_sizes.add((existing.width, existing.height))

        if want_json:
            geometry = deckmeta.deck_geometry(tight, final)
            # Last: labels need the final crop in place, since get_text()
            # reports coordinates relative to the current crop box.
            labels = deckmeta.harvest_labels(page, i, geometry, warn)
            assignments += cabininfo.assign_symbols(labels, symbols, final, i, warn)
            decks.append({
                "number": i,
                "name": title["name"],
                "title": title["title"],
                "roomStart": title["roomStart"],
                "roomEnd": title["roomEnd"],
                "image": image_name,
                **geometry,
                "labels": labels,
            })

        page_doc.close()
        print(f"hal-{ship_code} deck {i:2d}   {final.width:6.1f} x {final.height:6.1f} pt")

    if want_pdf:
        combined.save(out_path, garbage=4, deflate=True)
    combined.close()

    # One shared crop means one image size for every deck; the client relies
    # on a single transform across the whole ship, so a mismatch here is a
    # correctness bug, not a cosmetic one.
    if want_png and len(image_sizes) > 1:
        raise RuntimeError(f"decks rendered at differing sizes: {sorted(image_sizes)}")

    if want_json:
        venues_module.apply_overlays(ship_code, decks, venues or {}, warn)
        cabininfo.apply_symbols(assignments, [l for d in decks for l in d["labels"]], warn)
        cabininfo.apply_text_references(decks, legend, categories, warn)
        write_ship_json(asset_dir, src_path, ship_code, shared,
                        image_sizes.pop() if image_sizes else None, png_zoom, decks,
                        legend, categories)

    for message in warnings:
        print(f"  warning: {message}")


def write_ship_json(asset_dir: Path, src_path: Path, ship_code: str, crop: fitz.Rect,
                    image_size: tuple[int, int] | None, png_zoom: float,
                    decks: list[dict], legend: dict, categories: dict) -> None:
    """Emit the per-ship index. Coordinates in it are normalized to the
    shared crop, so they address the PDF page and the rendered PNG alike."""
    doc = {
        "schemaVersion": SCHEMA_VERSION,
        "ship": ship_code,
        "shipName": SHIP_NAMES.get(ship_code),
        "source": src_path.name,
        "sourceSha256": hashlib.sha256(src_path.read_bytes()).hexdigest(),
        "generated": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "geometry": {
            "cropPt": {"w": round(crop.width, 3), "h": round(crop.height, 3)},
            "imagePx": ({"w": image_size[0], "h": image_size[1]} if image_size else None),
            "zoom": png_zoom,
            # The plans are drawn bow-up; every side/region in this file is
            # derived from that geometry, not from any printed caption.
            "orientation": {"forward": "top", "port": "left"},
        },
        # What the brochure says about staterooms generally ("intro"), what
        # each map symbol means ("features", keyed as in a cabin's
        # "features"), and each category's description.
        "staterooms": {
            "intro": legend["intro"],
            "features": [{k: f[k] for k in ("key", "label", "detail", "group")}
                         for f in legend["features"]],
            "categories": categories,
        },
        "decks": decks,
    }
    path = asset_dir / "ship.json"
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
    labels = sum(len(d["labels"]) for d in decks)
    print(f"{path.relative_to(asset_dir.parent)}  {len(decks)} decks, {labels} labels")


def extract(input_dir: Path, output_dir: Path, **kwargs) -> None:
    pdfs = sorted(input_dir.glob("*.pdf"))
    if not pdfs:
        print(f"No PDFs found in {input_dir}")
        return

    venues = venues_module.load_venues()
    for pdf_path in pdfs:
        match = FILENAME_RE.match(pdf_path.name)
        if not match:
            print(f"Skipping {pdf_path.name!r}: doesn't match hal-<code>-deckplan.pdf")
            continue
        extract_ship(pdf_path, output_dir, match.group(1).lower(), venues=venues, **kwargs)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument("input_dir", nargs="?", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("output_dir", nargs="?", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--no-pdf", dest="want_pdf", action="store_false",
                        help="skip the combined per-ship PDF")
    parser.add_argument("--no-png", dest="want_png", action="store_false",
                        help="skip the per-deck PNGs")
    parser.add_argument("--no-json", dest="want_json", action="store_false",
                        help="skip the ship.json label index")
    parser.add_argument("--zoom", dest="png_zoom", type=float, default=PNG_ZOOM,
                        help=f"PNG render scale (default {PNG_ZOOM})")
    args = parser.parse_args()
    extract(args.input_dir, args.output_dir, want_pdf=args.want_pdf,
            want_png=args.want_png, want_json=args.want_json, png_zoom=args.png_zoom)


if __name__ == "__main__":
    main()
