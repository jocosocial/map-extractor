#!/usr/bin/env python3
"""
Deck-map metadata: everything extract_decks.py needs to emit alongside the
combined PDF so a client app can *point at* a location rather than merely
open a deck.

Two artifacts come out of here:

  * one PNG per deck, rendered from the same shared crop box the PDF uses,
    so image pixels and the coordinates below share a single transform;
  * ship.json, an index of every label printed on every deck, with
    normalized (0-1) boxes plus the deck/region/side each one falls in.

Normalized coordinates are the contract with the client: they apply
equally to the PDF crop and to the PNG at any zoom, so nothing downstream
ever has to know about PDF points or pixel counts.

Orientation invariants for these plans, verified against the rendered
pages (deck 9's Fitness Center is forward at y~65, its Sea View Pool aft
at y~612): forward is the top of the page, port is the left edge.
"""
import re
import unicodedata

import numpy as np
import pymupdf as fitz
from scipy import ndimage

# Deck title block on the *source* page, e.g.
#   "DECK 1—MAIN DECK  Staterooms 1001–1130"
# Em-dash after the number, en-dash in the stateroom range. The range is
# absent on public decks (2, 3, 9) that have no staterooms at all.
DECK_TITLE_RE = re.compile(
    r"DECK\s+(?P<number>\d+)\s*[—–-]\s*(?P<name>.+?)\s+DECK"
    r"(?:\s+Staterooms\s+(?P<start>\d+)\s*[–—-]\s*(?P<end>\d+))?",
    re.IGNORECASE,
)

# A stateroom label is a category prefix plus its number, optionally with a
# separator ("I-4072") or a trailing unit letter ("D7000D").
CABIN_RE = re.compile(r"^(?P<category>[A-Z]{1,2})[-\s]?(?P<number>\d{4,5})(?P<suffix>[A-Z])?$")
# Some staterooms print their category on its own, beside or above the
# number - the aft suites do this to fit a narrow box.
BARE_NUMBER_RE = re.compile(r"^\d{4,5}$")
CATEGORY_RE = re.compile(r"^[A-Z]{1,3}$")

# Single-letter icon labels stamped on the plans' fixtures.
FACILITY_LETTERS = {"E": ("elevator", "Elevator"),
                    "M": ("restroom_men", "Restroom (Men)"),
                    "W": ("restroom_women", "Restroom (Women)")}

# Venue-name clustering (PDF points). Venue names are set as several
# independent text runs - words on one line ("SPA" "&" "SALON"), or stacked
# over two lines to fit a narrow room ("OCEAN" over "BAR") - so a label has
# to be reassembled from its pieces before it can be indexed.
#
# Only words that aren't already complete labels take part. Stateroom
# numbers and fixture letters are printed in dense vertical runs down the
# hull, tighter than any of these thresholds, so clustering them by
# proximity would swallow a whole column of cabins into one "label".
SAME_LINE_DY = 1.5        # max difference in vertical centers to be one line
SAME_LINE_GAP = 3.0       # max horizontal gap between runs on that line
STACK_GAP = 2.5           # max vertical gap between stacked lines
STACK_OVERLAP = 0.4       # min horizontal overlap, as a fraction of the
                          # narrower run, for stacked lines to belong together

# How far a lone category prefix may sit from its number (pt) to be read as
# part of it: immediately to its left on the same line, or directly above.
# The stacked form is set tight enough that the two boxes usually overlap
# slightly, hence the negative lower bound.
CATEGORY_GAP = (-2.0, 3.0)

# Half-width of the centerline band, as a fraction of the hull's width.
# Venues that straddle the ship (the show lounge, the dining room) have
# their label centered on the keel and belong to neither side.
CENTER_BAND = 0.08

# A fill counts as a category's colored room block, rather than the grey
# corridors or white decking, when its RGB channels spread at least this much.
BLOCK_MIN_SATURATION = 0.04


def slugify(text: str) -> str:
    """Stable machine key for a venue: "EXPLORER'S LOUNGE" -> explorers_lounge.
    Apostrophes are dropped rather than turned into separators so the slug
    reads as the word does."""
    text = unicodedata.normalize("NFKD", text)
    text = re.sub(r"['\u2018\u2019]", "", text)
    text = re.sub(r"[^A-Za-z0-9]+", "_", text)
    return text.strip("_").lower()


def titlecase(text: str) -> str:
    """The plans set every label in caps. Lower all but the first letter of
    each word, rather than str.title(), which would capitalize after an
    apostrophe or hyphen ("Explorer'S", "Dive-In")."""
    return " ".join(w[:1].upper() + w[1:].lower() for w in text.split())


def parse_deck_title(page: fitz.Page, map_x0: float, title_y1: float = 60) -> dict:
    """Read the deck's name and stateroom range off the title block above
    the map. Must run before strip_to_map(), which removes it along with
    the rest of the page chrome.

    Returns {} if this page has no recognizable title (the first page also
    carries an accessibility notice in the same band)."""
    words = [w for w in page.get_text("words") if w[1] < title_y1 and w[0] > map_x0]
    words.sort(key=lambda w: (round(w[1], 1), w[0]))
    m = DECK_TITLE_RE.search(" ".join(w[4] for w in words))
    if not m:
        return {}
    name = titlecase(m.group("name"))
    return {
        "number": int(m.group("number")),
        "name": name,
        "title": f"{name} Deck",
        "roomStart": int(m.group("start")) if m.group("start") else None,
        "roomEnd": int(m.group("end")) if m.group("end") else None,
    }


def _words(page: fitz.Page) -> list[dict]:
    """Every printed word with its own box. Words rather than spans: the
    plans set a whole row of staterooms as one text run ("CQ10004 CQ10002
    CQ10001 CQ10003"), and each of those is its own room."""
    return [{"text": w[4].strip(), "bbox": fitz.Rect(w[:4])}
            for w in page.get_text("words") if w[4].strip()]


def _cabin_number_valid(number: int, deck_number: int) -> bool:
    """Kraken's load-bearing rule: a stateroom's number begins with its own
    deck number (1002 on deck 1, 10008 on deck 10). Anything else printed
    in stateroom form is a cross-reference from elsewhere in the brochure
    and must not be indexed as a room on this deck."""
    text = str(number)
    width = 5 if deck_number >= 10 else 4
    return len(text) == width and text[:len(str(deck_number))] == str(deck_number)


def _attach_categories(items: list[dict]) -> None:
    """Give each bare stateroom number the category printed beside or above
    it ("SU" + "10006"), and mark that prefix as consumed."""
    for item in items:
        if item["kind"] != "cabin" or item["category"] is not None:
            continue
        box = item["bbox"]
        for other in items:
            if other is item or other["kind"] != "unclassified":
                continue
            if not CATEGORY_RE.match(other["text"]):
                continue
            obox = other["bbox"]
            lo, hi = CATEGORY_GAP
            same_line = (abs((obox.y0 + obox.y1) / 2 - (box.y0 + box.y1) / 2) < SAME_LINE_DY
                         and lo <= box.x0 - obox.x1 < hi)
            stacked = (min(obox.x1, box.x1) - max(obox.x0, box.x0) > 0
                       and lo <= box.y0 - obox.y1 < hi)
            if same_line or stacked:
                item["category"] = other["text"]
                item["text"] = f"{other['text']}{item['text']}"
                item["bbox"] = box | obox
                other["kind"] = "consumed"
                break


def _classify_words(items: list[dict], deck_number: int, warn) -> None:
    """Tag every word that is a complete label on its own. What's left is
    venue wording, to be reassembled by _cluster."""
    for item in items:
        text = item["text"]
        item.update({"kind": "unclassified", "category": None,
                     "number": None, "suffix": None})

        m = CABIN_RE.match(text)
        if m:
            number, suffix = int(m.group("number")), m.group("suffix")
            # Deck 7 has several staterooms numbered with a trailing letter
            # (D7000A, D7000D, D7000H, D7000L, D7000N) - independent rooms,
            # not variants of one another, that happen to share a leading
            # number under this ship's numbering scheme for them. In this
            # typeface a trailing "O" is indistinguishable from a zero, so
            # one of them reads out of the text layer as "D70000" rather
            # than "D7000O". If the number as parsed isn't a room on this
            # deck but the number minus its last character is, that
            # character is the letter, not part of the number.
            if not _cabin_number_valid(number, deck_number) and suffix is None:
                if _cabin_number_valid(number // 10, deck_number):
                    number, suffix = number // 10, m.group("number")[-1]
            if _cabin_number_valid(number, deck_number):
                item.update(kind="cabin", category=m.group("category"),
                            number=number, suffix=suffix)
            else:
                warn(f"deck {deck_number}: ignoring out-of-deck stateroom {text!r}")
                item["kind"] = "rejected"
        elif BARE_NUMBER_RE.match(text):
            number = int(text)
            if _cabin_number_valid(number, deck_number):
                item.update(kind="cabin", number=number)
            else:
                warn(f"deck {deck_number}: ignoring out-of-deck number {text!r}")
                item["kind"] = "rejected"
        elif text in FACILITY_LETTERS:
            item["kind"] = "facility"

    _attach_categories(items)


def _belong_together(a: dict, b: dict) -> bool:
    ra, rb = a["bbox"], b["bbox"]
    if abs((ra.y0 + ra.y1) / 2 - (rb.y0 + rb.y1) / 2) < SAME_LINE_DY:
        return max(ra.x0, rb.x0) - min(ra.x1, rb.x1) < SAME_LINE_GAP
    overlap = min(ra.x1, rb.x1) - max(ra.x0, rb.x0)
    if overlap <= 0:
        return False
    if overlap / min(ra.width, rb.width) < STACK_OVERLAP:
        return False
    return max(ra.y0, rb.y0) - min(ra.y1, rb.y1) < STACK_GAP


def _cluster(items: list[dict]) -> list[list[dict]]:
    """Union-find over the leftover words, merging any pair that reads as
    one venue name."""
    parent = list(range(len(items)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            if _belong_together(items[i], items[j]):
                ri, rj = find(i), find(j)
                if ri != rj:
                    parent[ri] = rj

    groups: dict[int, list[dict]] = {}
    for i, item in enumerate(items):
        groups.setdefault(find(i), []).append(item)
    return list(groups.values())


def _cluster_text(group: list[dict]) -> tuple[str, fitz.Rect]:
    """Reassemble a cluster in reading order: words joined by a space
    within a line, lines joined by a newline (the stacked-label form Kraken
    has to search for: "FUTURE\\nCRUISES")."""
    lines: list[list[dict]] = []
    for item in sorted(group, key=lambda i: ((i["bbox"].y0 + i["bbox"].y1) / 2, i["bbox"].x0)):
        cy = (item["bbox"].y0 + item["bbox"].y1) / 2
        head = lines[-1][0]["bbox"] if lines else None
        if head is not None and abs(cy - (head.y0 + head.y1) / 2) < SAME_LINE_DY:
            lines[-1].append(item)
        else:
            lines.append([item])

    text = "\n".join(
        " ".join(i["text"] for i in sorted(line, key=lambda i: i["bbox"].x0))
        for line in lines
    )
    box = fitz.Rect(group[0]["bbox"])
    for item in group[1:]:
        box |= item["bbox"]
    return text, box


def deck_geometry(tight: fitz.Rect, crop: fitz.Rect) -> dict:
    """The deck's own hull bounds (from its rendered ink) expressed inside
    the shared crop box, plus the fore/mid/aft bands.

    The bands are thirds of the *hull*, not of the crop: the crop is sized
    to decks 1-3, so a short deck like 11 would otherwise have its "aft"
    band land in empty page margin."""
    hull = fitz.Rect(tight) - (crop.x0, crop.y0, crop.x0, crop.y0)
    x0 = max(0.0, hull.x0 / crop.width)
    y0 = max(0.0, hull.y0 / crop.height)
    x1 = min(1.0, hull.x1 / crop.width)
    y1 = min(1.0, hull.y1 / crop.height)
    third = (y1 - y0) / 3
    return {
        "hull": {"x": round(x0, 5), "y": round(y0, 5),
                 "w": round(x1 - x0, 5), "h": round(y1 - y0, 5)},
        "regions": {
            "forward": [round(y0, 5), round(y0 + third, 5)],
            "midship": [round(y0 + third, 5), round(y0 + 2 * third, 5)],
            "aft": [round(y0 + 2 * third, 5), round(y1, 5)],
        },
    }


def _room_blocks(page: fitz.Page) -> list[fitz.Rect]:
    """The colored fills the plans paint behind staterooms. HAL draws one
    fill per run of same-category rooms (not one per room), and every fill
    holds a single category, so a cabin's block is the fill under its label."""
    return [d["rect"] for d in page.get_drawings()
            if d.get("fill") and max(d["fill"]) - min(d["fill"]) >= BLOCK_MIN_SATURATION]


def _block_for(blocks: list[fitz.Rect], box: fitz.Rect) -> fitz.Rect | None:
    center = (box.tl + box.br) / 2
    hits = [b for b in blocks if b.contains(center)]
    return min(hits, key=lambda b: b.width * b.height) if hits else None


def harvest_labels(page: fitz.Page, deck_number: int, geometry: dict, warn) -> list[dict]:
    """Index every label printed on this deck. Must run after every
    redaction pass and after the final crop, so the text is fully repaired
    and get_text() already reports crop-relative coordinates."""
    hull, regions = geometry["hull"], geometry["regions"]
    hull_mid = hull["x"] + hull["w"] / 2

    items = _words(page)
    _classify_words(items, deck_number, warn)

    entries = []
    for item in items:
        if item["kind"] == "cabin":
            entries.append((item["bbox"], item["text"], {
                "kind": "cabin", "slug": None,
                "name": f"Stateroom {item['number']}{item['suffix'] or ''}",
                "number": item["number"], "category": item["category"],
                "suffix": item["suffix"]}))
        elif item["kind"] == "facility":
            slug, name = FACILITY_LETTERS[item["text"]]
            entries.append((item["bbox"], item["text"], {
                "kind": "facility", "slug": slug, "name": name,
                "number": None, "category": None, "suffix": None}))

    for group in _cluster([i for i in items if i["kind"] == "unclassified"]):
        raw, box = _cluster_text(group)
        flat = " ".join(raw.split())
        if len(flat) < 2:
            warn(f"deck {deck_number}: ignoring stray single-character label {flat!r}")
            continue
        entries.append((box, raw, {
            "kind": "venue", "slug": slugify(flat), "name": titlecase(flat),
            "number": None, "category": None, "suffix": None}))

    blocks = _room_blocks(page)

    def normalized(r: fitz.Rect) -> dict:
        return {"x": round(r.x0 / page.rect.width, 5), "y": round(r.y0 / page.rect.height, 5),
                "w": round(r.width / page.rect.width, 5), "h": round(r.height / page.rect.height, 5)}

    labels = []
    for box, raw, entry in entries:
        x = box.x0 / page.rect.width
        y = box.y0 / page.rect.height
        w = box.width / page.rect.width
        h = box.height / page.rect.height
        cx, cy = x + w / 2, y + h / 2

        if abs(cx - hull_mid) < CENTER_BAND * hull["w"]:
            side = "center"
        else:
            side = "port" if cx < hull_mid else "starboard"

        region = "aft"
        for candidate in ("forward", "midship"):
            if cy < regions[candidate][1]:
                region = candidate
                break

        entry.update({
            "raw": raw,
            "x": round(x, 5), "y": round(y, 5), "w": round(w, 5), "h": round(h, 5),
            "side": side, "region": region,
            "aliases": [], "matches": [],
        })
        if entry["kind"] == "cabin":
            block = _block_for(blocks, box)
            if block is None:
                warn(f"deck {deck_number}: no room block behind {raw!r}")
            entry["block"] = normalized(block) if block else None
        labels.append(entry)

    labels.sort(key=lambda e: (e["y"], e["x"]))
    return labels


# Whiteness cutoff for the background flood fill below. Matches ink_bbox's
# own threshold, which already tunes for this renderer's anti-aliasing.
PNG_WHITE_THRESHOLD = 250

# Some ships' source PDFs (e.g. Koningsdam decks 1-2) don't draw the hull
# outline as one contiguous stroke - there's a short real break in the line
# right around midship (confirmed in the pristine, unprocessed page - not
# something our own redactions introduce). Left alone, the background flood
# fill pours straight through that break and out the other side, eating the
# whole interior. Bridged below by locally closing small vertical gaps in a
# narrow band around each side of the hull (the deck's own ink bbox edges)
# before flood-filling, rather than a global morphological closing, which
# would just as happily fuse together unrelated interior walls/room fills
# anywhere they happen to sit this close together.
HULL_GAP_BAND_PT = 3.0    # pt each side of the hull edge column searched for ink
HULL_GAP_MAX_PT = 20.0    # pt, largest vertical break bridged (observed breaks are ~7-13pt)


def _close_hull_gaps(ink: np.ndarray, hull_x_px: tuple[float, float], zoom: float) -> np.ndarray:
    """Patch `ink` in place: within a narrow column band around each of the
    two given hull-edge x positions, fill any vertical run of non-ink
    shorter than HULL_GAP_MAX_PT so a short break in the hull stroke there
    can't connect the interior to the outside. Never removes ink, so this
    can only shrink the eventual background region, not grow it."""
    margin = max(1, round(HULL_GAP_BAND_PT * zoom))
    vsize = max(1, round(HULL_GAP_MAX_PT * zoom))
    width = ink.shape[1]
    for x_px in hull_x_px:
        lo = max(0, int(round(x_px)) - margin)
        hi = min(width, int(round(x_px)) + margin + 1)
        if lo >= hi:
            continue
        band = ink[:, lo:hi]
        # Binary closing (dilate then erode) along the vertical axis only,
        # so a gap gets bridged without the band bleeding sideways into
        # whatever interior wall or room fill happens to sit next to it.
        closed = ndimage.binary_closing(band, structure=np.ones((vsize, 1)))
        ink[:, lo:hi] |= closed
    return ink


def _background_mask(rgb: np.ndarray, white_threshold: int,
                     hull_x_px: tuple[float, float] | None = None,
                     zoom: float | None = None) -> np.ndarray:
    """Boolean mask of pixels connected to the image border through
    white-ish pixels: the true outside of the ship silhouette, not any
    white area merely enclosed by it (room fills, gaps between corridors).
    Flood fill rather than a bounding box because the hull is not
    rectangular - it narrows at the bow and stern within the shared crop."""
    white = np.all(rgb >= white_threshold, axis=2)
    if hull_x_px is not None:
        ink = _close_hull_gaps(~white, hull_x_px, zoom)
        white = ~ink
    labeled, _ = ndimage.label(white, structure=np.ones((3, 3)))
    border_labels = (
        set(labeled[0, :].tolist())
        | set(labeled[-1, :].tolist())
        | set(labeled[:, 0].tolist())
        | set(labeled[:, -1].tolist())
    )
    border_labels.discard(0)  # 0 is "not white", never a real label
    return np.isin(labeled, list(border_labels))


def render_deck_png(page: fitz.Page, out_path, zoom: float,
                    hull_x_pt: tuple[float, float] | None = None) -> tuple[int, int]:
    """Render this deck to a PNG with the area outside the ship's hull made
    fully transparent, so client apps can composite it over anything rather
    than being stuck with the brochure's white page. Everything inside the
    hull stays exactly as printed (opaque white background, black linework) -
    only the flood-filled exterior loses its alpha, not every white pixel
    incidentally above the whiteness threshold.

    `hull_x_pt`, if given, is this deck's own (left, right) hull-edge x in
    points relative to the page's current crop - see _close_hull_gaps."""
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
    rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    hull_x_px = tuple(x * zoom for x in hull_x_pt) if hull_x_pt else None
    background = _background_mask(rgb, PNG_WHITE_THRESHOLD, hull_x_px, zoom)
    alpha = np.where(background, 0, 255).astype(np.uint8)
    rgba = np.dstack([rgb, alpha])
    transparent_pix = fitz.Pixmap(fitz.csRGB, pix.width, pix.height, rgba.tobytes(), 1)
    transparent_pix.save(out_path)
    return pix.width, pix.height
