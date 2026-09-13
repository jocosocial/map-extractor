#!/usr/bin/env python3
"""
Extract the deck-map (top-down ship diagram) from each page of the Holland
America deck plan PDF into its own single-page PDF: no title header, no
legend column - just the map, cropped tight to its own content in width and
to a consistent height shared by every deck (so the ship's bow/stern line
up at the same vertical position across decks, e.g. when swiping between
them in an app). Room numbers and venue labels stay real vector text, so
they remain searchable/selectable in the output files.

Usage:
    python3 extract_decks.py [input.pdf] [output_dir]
"""
import re
import sys
from pathlib import Path

import numpy as np
import pymupdf as fitz

DEFAULT_SRC = Path(__file__).parent / "hal-ed-deckplan.pdf"
DEFAULT_OUT = Path(__file__).parent / "decks"

# Working bounding box (PDF points, letter page = 612x792) that safely
# contains the map column and its title for every deck, before the tighter
# per-page auto-crop below: never starts left of x=391, and the title block
# ("DECK N-NAME" / "Staterooms ...") ends by y=57 on every page.
MAP_RECT = fitz.Rect(386, 60, 612, 792)

# Extra breathing room (pt) added around the auto-detected ink bounds.
PAD = 6
# Render resolution used to detect the true ink bounds (vector bboxes can
# overstate content - light background swatches behind labels, etc. - so
# actual pixels are the ground truth here).
ZOOM = 4.0
WHITE_THRESHOLD = 250


def deck_title(page: fitz.Page) -> str:
    """Read the 'DECK N-NAME' heading printed above each map (before redaction)."""
    words = [w for w in page.get_text("words") if 30 <= w[1] < 45 and w[0] > 400]
    words.sort(key=lambda w: w[0])
    return " ".join(w[4] for w in words)


def slugify(title: str) -> str:
    m = re.match(r"DECK\s+(\d+)\s*[—-]\s*(.*)", title, re.IGNORECASE)
    if not m:
        return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    num, name = m.group(1), m.group(2).strip()
    name = re.sub(r"[^a-zA-Z0-9]+", "-", name).strip("-").lower()
    return f"deck-{int(num):02d}-{name}" if name else f"deck-{int(num):02d}"


def strip_to_map(page: fitz.Page, keep: fitz.Rect) -> None:
    """Permanently remove everything outside `keep` (title, legend column,
    header banner, hidden a11y text) rather than merely hiding it, so it
    can't leak into search/selection later."""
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
    for w in page.get_text("words"):
        wrect = fitz.Rect(w[:4])
        if wrect.x0 < keep.x0 or wrect.y0 < keep.y0:
            page.add_redact_annot(wrect, fill=False)

    # graphics=2 removes any vector path that touches the stripped regions
    # at all (not just ones fully contained in them), which clears template
    # decorations (e.g. the ship-profile icon) that otherwise poke a sliver
    # across the boundary into the map crop.
    page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_REMOVE, graphics=2)
    page.set_cropbox(keep)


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


def extract(src_path: Path, out_dir: Path) -> None:
    src = fitz.open(src_path)
    out_dir.mkdir(parents=True, exist_ok=True)

    pages = []  # (page_doc, page, title, keep, tight_bbox)
    for pno in range(src.page_count):
        title = deck_title(src[pno]) or f"page-{pno + 1}"

        page_doc = fitz.open()
        page_doc.insert_pdf(src, from_page=pno, to_page=pno)
        page = page_doc[0]
        keep = MAP_RECT & page.rect

        strip_to_map(page, keep)
        tight = ink_bbox(page, keep.top_left)
        pages.append((page_doc, page, title, keep, tight))

    # Consistent height: every deck crops to the same absolute y-range, so
    # decks stay aligned bow-to-stern when flipping between them.
    y0 = min(p[4].y0 for p in pages) - PAD
    y1 = max(p[4].y1 for p in pages) + PAD

    for page_doc, page, title, keep, tight in pages:
        final = fitz.Rect(tight.x0 - PAD, y0, tight.x1 + PAD, y1) & keep
        page.set_cropbox(final)
        page.set_mediabox(final)

        slug = slugify(title)
        out_path = out_dir / f"{slug}.pdf"
        page_doc.save(out_path, garbage=4, deflate=True)
        page_doc.close()
        print(f"{slug:35} {final.width:6.1f} x {final.height:6.1f} pt  <- {title!r}")

    src.close()


if __name__ == "__main__":
    src_path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_SRC
    out_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_OUT
    extract(src_path, out_dir)
