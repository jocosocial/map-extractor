#!/usr/bin/env python3
"""
Extract the deck-map (top-down ship diagram) column from each page of the
Holland America deck plan PDF into its own single-page PDF, preserving the
real vector text (stateroom numbers, venue labels, etc.) so it stays
searchable/selectable in the output files.

Usage:
    python3 extract_decks.py [input.pdf] [output_dir]
"""
import re
import sys
from pathlib import Path

import pymupdf as fitz

DEFAULT_SRC = Path(__file__).parent / "hal-ed-deckplan.pdf"
DEFAULT_OUT = Path(__file__).parent / "decks"

# Bounding box (in PDF points, letter page = 612x792) that contains just the
# right-hand deck-map column: title, ship outline, and room labels. Derived
# by inspecting word/drawing coordinates across all 11 pages - the map
# content never starts left of x=391 or above y=34, and the page is 612pt
# wide, so this keeps a small margin without clipping any deck's artwork.
MAP_RECT = fitz.Rect(386, 18, 612, 792)


def deck_title(page: fitz.Page) -> str:
    """Read the 'DECK N-NAME' heading printed above each map."""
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


def extract(src_path: Path, out_dir: Path) -> None:
    src = fitz.open(src_path)
    out_dir.mkdir(parents=True, exist_ok=True)

    for pno in range(src.page_count):
        title = deck_title(src[pno]) or f"page-{pno + 1}"

        # Work on an isolated single-page copy so redaction/cropping one
        # deck never touches another.
        page_doc = fitz.open()
        page_doc.insert_pdf(src, from_page=pno, to_page=pno)
        page = page_doc[0]
        keep = MAP_RECT & page.rect

        # Permanently strip everything outside the map column (left text
        # column, header banner, hidden a11y text) rather than merely
        # hiding it, so it can't leak into search/selection later.
        for strip in (
            fitz.Rect(0, 0, keep.x0, page.rect.height),   # left of map
            fitz.Rect(keep.x0, 0, page.rect.width, keep.y0),  # above map
        ):
            if not strip.is_empty:
                page.add_redact_annot(strip, fill=False)

        # Some left-column text/rules bleed a few points past keep.x0 (e.g.
        # the small "<Deck Name>" caption under the mini ship-profile icon,
        # the page footer date). A plain rectangle redaction would clip
        # such a word's glyphs right at the boundary, leaving stray
        # fragments visible inside the kept region. Redact those words by
        # their own full bbox instead, so they're removed whole.
        for w in page.get_text("words"):
            wrect = fitz.Rect(w[:4])
            if wrect.x0 < keep.x0:
                page.add_redact_annot(wrect, fill=False)

        # graphics=2 removes any vector path that touches the stripped
        # regions at all (not just ones fully contained in them), which
        # clears template decorations (e.g. the ship-profile icon) that
        # otherwise poke a sliver across the boundary into the map crop.
        page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_REMOVE, graphics=2)

        page.set_cropbox(keep)
        page.set_mediabox(keep)

        slug = slugify(title)
        out_path = out_dir / f"{slug}.pdf"
        page_doc.save(out_path, garbage=4, deflate=True)
        page_doc.close()
        print(f"page {pno + 1:>2}: {title!r:45} -> {out_path.name}")

    src.close()


if __name__ == "__main__":
    src_path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_SRC
    out_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_OUT
    extract(src_path, out_dir)
