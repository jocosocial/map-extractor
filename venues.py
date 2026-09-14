#!/usr/bin/env python3
"""
Hand-maintained product knowledge layered onto the extracted deck index.

The PDF only knows what Holland America printed on it. It does not know
that JoCo calls the Portrait Studio the Crafting Room, or which Sched
location string the schedule feed will hand the app for a given venue.
That knowledge lives in venues.json, keyed by ship code and venue slug, so
it survives re-running the extractor against a revised HAL plan.

Every field is an optional overlay on an extracted label:

  name         override the display name derived from the printed caps
  aliases      additional names the client should match on
  matches      Sched-style location strings ("World Stage, Deck 2, Forward")
  collapseWith the slug this venue should be reported as, for venues the
               plan prints under more than one caption

Keys beginning with an underscore are commentary and are ignored.
"""
import json
from pathlib import Path

DEFAULT_VENUES_PATH = Path(__file__).parent / "venues.json"


def load_venues(path: Path = DEFAULT_VENUES_PATH) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text())


def apply_overlays(ship_code: str, decks: list[dict], venues: dict, warn) -> None:
    """Merge this ship's overlays into its decks' labels, in place."""
    overlays = {k: v for k, v in venues.get(ship_code, {}).items() if not k.startswith("_")}
    if not overlays:
        if venues:
            warn(f"venues.json has no section for ship {ship_code!r}")
        return

    unused = set(overlays)
    for deck in decks:
        for label in deck["labels"]:
            overlay = overlays.get(label["slug"])
            if overlay is None:
                continue
            unused.discard(label["slug"])
            # collapseWith first: a venue printed under two captions should
            # carry the canonical slug before its own overlay is looked up.
            if "collapseWith" in overlay:
                label["slug"] = overlay["collapseWith"]
                merged = overlays.get(label["slug"], {})
                overlay = {**merged, **{k: v for k, v in overlay.items() if k != "collapseWith"}}
                unused.discard(label["slug"])
            if "name" in overlay:
                label["name"] = overlay["name"]
            for field in ("aliases", "matches"):
                for value in overlay.get(field, []):
                    if value not in label[field]:
                        label[field].append(value)

    for slug in sorted(unused):
        warn(f"venues.json: {ship_code}.{slug} matched no label on any deck")
