# map-extractor

Batch-extracts clean, map-only deck plan PDFs from Holland America deck-plan
PDFs. Strips the title header and legend column, fixes a few PDF-redaction
artifacts along the way, and crops every deck of a ship to one shared,
pixel-consistent box — producing one combined PDF per ship, one deck per
page.

Alongside that PDF it emits the assets a client app needs to point *at* a
location rather than merely open a deck: one rendered PNG per deck, and a
`ship.json` index of every label printed on every deck, with normalized
coordinates.

Inspired by The Kraken's deck map viewer, which displays a similar
map-only, per-ship PDF at runtime. Kraken gets room search for free from
PDFKit — it searches the bundled brochure's text layer at runtime and draws
an arrow at the hit. Tricordarr is React Native and has no equivalent, so
that index is built here, once, offline. See `docs/Kraken Deck Maps.md` in
the tricordarr repo for the full comparison.

## Usage

```
pip install -r requirements.txt
python3 extract_decks.py [input_dir] [output_dir]
```

- `input_dir` defaults to `./input` and should contain files named
  `hal-<code>-deckplan.pdf` (`ed` = Eurodam, `ko` = Koningsdam, `na` =
  Nieuw Amsterdam). Anything else is skipped.
- `output_dir` defaults to `./output`.

Flags: `--no-pdf`, `--no-png` and `--no-json` each drop one artifact;
`--zoom N` sets the PNG render scale (default 8, giving 838 × 5630 px per
deck on the Eurodam plan).

## Output

```
output/
  hal-ed-deckplan_extracted.pdf   one cleaned page per deck
  hal-ed/
    ship.json                     the label index
    deck1.png … deck11.png        one rendered map per deck
```

Each output PDF is named `<input-stem>_extracted.pdf`. All three artifacts
come from the same crop box, computed once per ship, so a coordinate in
`ship.json` addresses the PDF page and the PNG alike.

Each PNG's alpha channel is transparent outside the ship's hull silhouette
and fully opaque inside it (flood-filled from the image border, so an
enclosed white area — a room fill, a gap between corridors — stays opaque
even though it's the same color as the exterior). Client apps can composite
the deck straight onto any background without carrying the brochure's white
page along with it.

## ship.json

Top level carries the ship, the source PDF and its SHA-256, and `geometry`
(crop size in points, image size in pixels, and the orientation the rest of
the file assumes: **forward is the top of the image, port is the left
edge**).

Each deck carries its name and stateroom range as printed on the brochure's
title block, its `hull` (that deck's own ink bounds — shorter decks don't
fill the shared crop), `regions` (the forward/midship/aft thirds of that
hull, as y-ranges), and its `labels`.

Each label is one printed caption:

```json
{
  "kind": "venue",
  "slug": "world_stage",
  "name": "World Stage",
  "raw": "WORLD STAGE",
  "number": null,
  "category": null,
  "suffix": null,
  "x": 0.394, "y": 0.126, "w": 0.222, "h": 0.010,
  "side": "center",
  "region": "forward",
  "aliases": ["Main Stage"],
  "matches": ["World Stage, Deck 2, Forward"]
}
```

`x`/`y`/`w`/`h` are fractions of the image, so they survive any zoom.

Cabins also carry a `block`: the colored fill the plan paints behind the
cabin, in the same fractional units. HAL draws one fill per run of
same-category rooms rather than one per room, and no fill mixes categories,
so cabins sharing a `block` are one contiguous group of rooms. That's what
the web viewer highlights.
`kind` is `venue` (a named space), `cabin` (a stateroom, with `number`,
`category` and an optional trailing-letter `suffix`), or `facility` (the
plans' E/M/W elevator and restroom icons). `side` and `region` are derived
from where the caption sits inside that deck's hull, not from anything
printed.

A `suffix` means the room's printed number ends in a letter (deck 7 has
several: D7000A, D7000D, D7000H, D7000L, D7000N). These are independent
staterooms - the shared leading number is just this ship's numbering
scheme for them, not a sign they're variants, sub-units, or otherwise
related to one another.

A venue can legitimately appear more than once: the Lido Market is
captioned port and starboard, the World Stage spans decks 1 through 3.
Every occurrence is its own entry.

### Stateroom details

Before the legend and category columns are stripped, `cabininfo.py` reads
them, along with the symbols stamped beside individual rooms on the map.

Top-level `staterooms` holds the following:

- `intro`: what every room has ("All staterooms are equipped with…").
- `features`: the symbol legend. Each entry has a stable `key`
  (`triple_sofa`, `connecting`, `partial_view`, `accessible_full`, …),
  the printed `label` and `detail`, and its `group` (`stateroom` or
  `accessibility`).
- `categories`: keyed by code. Each has the brochure's `section`, `name`,
  `description` and `area` (`min`/`max` sq ft plus an "including verandah"
  `note`).
  - A category's `notes` hold whole-category statements, which the brochure
    sometimes prints under a different category's entry: "All VH-category
    staterooms have partially obstructed views."
  - These descriptions are gathered across all pages, because each page
    describes only the categories on its own deck.

Each cabin label adds the following:

- `features`: legend keys for the symbols printed on that room.
- `connectsTo`: the room numbers it connects to.
- `featureNotes`: per-feature detail for that room, from the accessibility
  legend ("Roll-in shower only").
- `notes`: room-specific sentences lifted out of a category description
  ("Stateroom FB1172 is triple capacity only.").

Symbols are matched as pictures. The legend and the map draw the same
symbol differently, and some (the connecting crosses) sit inside form
XObjects, so path data alone can't be compared. The steps are:

1. Render the page with its text removed.
2. Draw each small vector shape on its own, so a symbol touching a wall
   doesn't merge with it.
3. Compare it against the legend's symbols, giving a bonus when it's built
   from the same path operators.
4. Use the rendered page to fill in the crosses that don't show up as paths.

Guards against false matches:

- Every symbol on a ship is printed at one size, so matches off that size
  are dropped.
- A vector match must have ink where its path says it is. PyMuPDF misplaces
  some form-XObject paths, even off the page.

The accessibility legend also lists its rooms by number, which gives an
independent check. The run warns about any room that is in the list but
not marked on the map, or the reverse. All three current ships agree
exactly.

## Web viewer

`web/` is a small React + MUI app (same stack and theme as
[landarr](https://github.com/jocosocial/landarr)) for browsing the output:
pick a ship, scroll through its decks, and highlight where a cabin category
is. It reads `output/` directly, so rerunning the extractor is all it takes
to update it. See [web/README.md](web/README.md).

## Adding a venue alias

`venues.json` holds the knowledge the brochure doesn't: that JoCo calls the
Portrait Studio the Crafting Room, and which Sched location string the
schedule feed will hand the app. Keyed by ship code, then by the slug the
extractor derived from the printed caption:

```json
"ed": {
  "portrait_studio": {
    "aliases": ["Crafting Room"],
    "matches": ["Crafting Room, Deck 2, Midship"]
  }
}
```

`name` overrides the display name, `aliases` and `matches` are appended, and
`collapseWith` re-points a slug at a canonical one. A slug listed here that
matches no label is reported at the end of the run — that's the signal HAL
renamed or dropped something. Keys beginning with `_` are commentary;
`ed._gaps` records the locations Tricordarr suggests that this plan simply
doesn't caption.

## Invariants worth not breaking

- **One crop box per ship.** Every deck is cropped identically so the client
  can switch decks without re-deriving scale, and so one set of normalized
  coordinates works everywhere.
- **Forward is up, port is left.** Everything in `ship.json` that names a
  side or a region is computed from that.
- **A stateroom's number starts with its deck number.** Labels printed in
  stateroom form that fail this are cross-references from elsewhere in the
  brochure, and are dropped with a warning.
