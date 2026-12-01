#!/usr/bin/env python3
"""Turn a saved jococruise.com pricing page into the JSON the deck map app reads.

    python3 scripts/pricing_from_html.py "2027 Pricing _ JoCo Cruise.html" src/pricing/2027.json

Pages for sold-out sailings can have empty price tables, which list no categories at all. For those,
pass --codes-from with another year's JSON for a sister ship (same category lettering); empty
sections borrow that file's codes for the same section, all marked sold out:

    python3 scripts/pricing_from_html.py "2026 Pricing _ JoCo Cruise.html" src/pricing/2026.json \
        --codes-from src/pricing/2027.json

Each cabin type's photo is copied out of the saved page's "_files" folder into a folder named for
the year beside the JSON (src/pricing/2027/verandah.jpg), and the JSON names it.

The page gets its tables from https://book.jococruise.com/bfcust_api/graphql
(pricingTable(onVoyage: "<year>", filterByClasses: [...])), but that API sits behind a
Cloudflare challenge, so save the page from a browser ("Save Page As...") and run this on it.

Standard library only, so it runs without the extractor's virtualenv.
"""

import json
import re
import shutil
import sys
from pathlib import Path
from urllib.parse import unquote
from html.parser import HTMLParser

# Section headings on the page, in whatever case the page uses, mapped to display names.
GROUPS = {
    "pinnacle suite": "Pinnacle Suite",
    "neptune suite": "Neptune Suite",
    "signature suite": "Signature Suite",
    "vista suite": "Vista Suite",
    "verandah": "Verandah",
    "ocean view": "Ocean View",
    "interior": "Interior",
}

# Ship names as the page prints them, mapped to extract_decks.py's output folder names.
SHIPS = {"eurodam": "hal-ed", "koningsdam": "hal-ko", "nieuw amsterdam": "hal-na"}

MONEY = re.compile(r"\$([\d,]+\.\d\d)")


class PricingPage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.texts = []      # every visible text run, in order, for headings and the sailing
        self.events = []     # ("text", str) | ("row", [cells]) | ("table_end",), in page order
        self.row = None
        self.cell = None
        self.skip = 0
        self.image_depth = 0  # >0 while inside a cabin type's photo container

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "div" and (self.image_depth or "et_pb_team_member_image" in (attrs.get("class") or "")):
            self.image_depth += 1
        elif tag == "img" and self.image_depth:
            self.events.append(("image", attrs.get("src")))
        if tag in ("script", "style"):
            self.skip += 1
        elif tag == "tr":
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = {"tag": tag, "class": attrs.get("class") or "", "text": ""}

    def handle_endtag(self, tag):
        if tag == "div" and self.image_depth:
            self.image_depth -= 1
        if tag in ("script", "style"):
            self.skip -= 1
        elif tag in ("td", "th") and self.cell is not None:
            self.row.append(self.cell)
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.events.append(("row", self.row))
            self.row = None
        elif tag == "table":
            self.events.append(("table_end",))

    def handle_data(self, data):
        if self.skip:
            return
        if self.cell is not None:
            self.cell["text"] += data
            return
        text = " ".join(data.split())
        if text:
            self.texts.append(text)
            self.events.append(("text", text))


def best_price(cell_text):
    """A cell holds the retail price, then the discounted one when there's a sale; the last
    price is what a booking pays. None for "n/a"."""
    prices = MONEY.findall(cell_text)
    return float(prices[-1].replace(",", "")) if prices else None


def parse(path, image_dir: Path):
    page = PricingPage()
    page.feed(open(path, encoding="utf-8", errors="replace").read())

    title = next(t for t in page.texts if re.fullmatch(r"JoCo Cruise \d{4} PRICING", t, re.I))
    voyage = re.search(r"\d{4}", title).group()
    after = page.texts[page.texts.index(title) + 1:]
    dates = after[0].title() if after[0].isupper() else after[0]  # 2027 shouts, 2028 doesn't
    ship_line = next(t for t in after[:4] if any(name in t.lower() for name in SHIPS))
    ship = next(code for name, code in SHIPS.items() if name in ship_line.lower())

    # Each section's photo comes just before its heading.
    groups, group, expect_size, pending_image = [], None, False, None
    for event in page.events:
        if event[0] == "image":
            pending_image = event[1]
        elif event[0] == "text":
            text = event[1]
            if text.lower() in GROUPS:
                group = {"name": GROUPS[text.lower()], "size": None, "soldOut": False,
                         "image": copy_image(path, pending_image, image_dir, GROUPS[text.lower()]),
                         "categories": []}
                groups.append(group)
                pending_image = None
                expect_size = True
            elif expect_size and text.upper().startswith("APPROXIMATELY"):
                size = text[len("APPROXIMATELY"):].strip().replace("SQ. FT.", "sq ft")
                group["size"] = re.sub(r"\(?INCLUDING VERANDAH\)?\.?", "incl. verandah", size).strip()
                expect_size = False
            elif group and (m := re.match(r"^([A-Z]{1,2})(?: and ([A-Z]{1,2}))? staterooms feature", text)):
                # "SQ staterooms feature spa amenities..." names a category even when the table is empty.
                group.setdefault("mentioned", []).extend(c for c in m.groups() if c)
            elif group and text.lower() == "sold out":
                group["soldOut"] = True
            elif group and text.lower() == "contact us":
                group["contactUs"] = True
        elif event[0] == "row" and group:
            cells = event[1]
            if not cells or cells[0]["tag"] != "td":
                continue  # header row
            code = cells[0]["text"].strip()
            if not re.fullmatch(r"[A-Z]{1,2}", code):
                continue
            group["categories"].append({
                "code": code,
                "perGuest": [best_price(c["text"]) for c in cells[1:]],
                "soldOut": "sold-out" in cells[0]["class"],
            })

    # Sections without a table (Pinnacle Suite is "contact us" or "sold out") still name their
    # only category so the app can find it on the plan.
    for group in groups:
        if group["name"] == "Pinnacle Suite" and not group["categories"]:
            group["categories"].append({"code": "PS", "perGuest": [], "soldOut": group["soldOut"]})

    return {
        "voyage": voyage,
        "ship": ship,
        "dates": dates,
        "source": f"https://jococruise.com/{voyage}pricing",
        "note": "perGuest[n] is the price per person for n+1 guests (the sale price when there is one); "
                "null means that occupancy isn't offered.",
        "groups": groups,
    }


def copy_image(page_path, src, image_dir: Path, group_name):
    """Copy a section photo saved with the page; returns its path relative to the JSON's folder."""
    if not src:
        return None
    source = Path(page_path).parent / unquote(src)
    if not source.is_file():
        print(f"warning: {group_name}: photo {src} wasn't saved with the page", file=sys.stderr)
        return None
    image_dir.mkdir(parents=True, exist_ok=True)
    target = image_dir / (re.sub(r"[^a-z0-9]+", "-", group_name.lower()).strip("-") + source.suffix.lower())
    shutil.copyfile(source, target)
    return f"{image_dir.name}/{target.name}"


def borrow_codes(data, other_path):
    """Fill sections whose tables were empty with the same section's codes from another year."""
    other = json.load(open(other_path))
    by_name = {g["name"]: g for g in other["groups"]}
    for group in data["groups"]:
        mentioned = group.pop("mentioned", [])
        if group["categories"]:
            continue
        codes = [c["code"] for c in by_name.get(group["name"], {}).get("categories", [])]
        codes += [c for c in mentioned if c not in codes]
        group["categories"] = [{"code": c, "perGuest": [], "soldOut": True} for c in codes]
    data["codesFrom"] = f"{other['voyage']} ({other['ship']}) for sections with no price table"


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--codes-from"]
    codes_from = sys.argv[sys.argv.index("--codes-from") + 1] if "--codes-from" in sys.argv else None
    if codes_from:
        args.remove(codes_from)
    if len(args) != 2:
        sys.exit(__doc__)
    out = Path(args[1])
    data = parse(args[0], out.with_suffix(""))
    if codes_from:
        borrow_codes(data, codes_from)
    else:
        for group in data["groups"]:
            group.pop("mentioned", None)
    with open(sys.argv[2], "w") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    for g in data["groups"]:
        print(f"{data['voyage']} {data['ship']}  {g['name']:16} {g['image'] or '-':28} "
              f"{' '.join(c['code'] for c in g['categories'])}")
