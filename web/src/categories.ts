import type {Label, Ship} from './ships';

// src/pricing/<year>.json are snapshots of https://jococruise.com/<year>pricing, made with
// scripts/pricing_from_html.py from a page saved in a browser. The page's own data source
// (book.jococruise.com/bfcust_api/graphql) sits behind a Cloudflare challenge, so refresh them by
// hand when pricing changes. Drop in a new year's file and its ship picks it up.
//
// Holland America reuses category letters with different meanings on different ships (A and B are
// Vista Suites on Koningsdam), so a pricing file's grouping only applies to its own ship.

interface PricingFile {
  voyage: string;
  ship: string;
  dates: string;
  groups: {
    name: string;
    size: string | null;
    /** The page's photo of this cabin type, relative to src/pricing. */
    image: string | null;
    categories: {code: string; perGuest: (number | null)[]; soldOut: boolean}[];
  }[];
}

const pricingFiles = Object.values(
  import.meta.glob<PricingFile>('./pricing/*.json', {eager: true, import: 'default'}),
);

const pricingImages = import.meta.glob<string>('./pricing/*/*.jpg', {eager: true, query: '?url', import: 'default'});

/** The newest JoCo sailing priced for each ship. */
const pricingByShip = new Map<string, PricingFile>();
for (const file of pricingFiles.sort((a, b) => a.voyage.localeCompare(b.voyage))) {
  pricingByShip.set(file.ship, file);
}

export const voyageFor = (shipId: string) => pricingByShip.get(shipId);

// Pages list the sections in different orders from year to year; show them in one order.
const GROUP_ORDER = [
  'Pinnacle Suite',
  'Neptune Suite',
  'Signature Suite',
  'Vista Suite',
  'Verandah',
  'Ocean View',
  'Interior',
];
const groupRank = (name: string) => {
  const i = GROUP_ORDER.indexOf(name);
  return i < 0 ? GROUP_ORDER.length : i;
};

export interface CabinCategory {
  code: string;
  /** Price per person for 1, 2, 3... guests (the sale price, if any); null when not offered. */
  perGuest?: (number | null)[];
  soldOut?: boolean;
  cabinCount: number;
}

export interface CategoryGroup {
  name: string;
  /** False for the catch-all group of codes the pricing doesn't name. */
  named: boolean;
  detail?: string;
  /** URL of a photo of this cabin type. */
  image?: string;
  categories: CabinCategory[];
}

export const categoryGroupsFor = (ship: Ship, shipId: string): CategoryGroup[] => {
  const counts = new Map<string, number>();
  for (const deck of ship.decks) {
    for (const label of deck.labels) {
      if (label.kind === 'cabin' && label.category) {
        counts.set(label.category, (counts.get(label.category) ?? 0) + 1);
      }
    }
  }

  const groups: CategoryGroup[] = [];
  const pricing = pricingByShip.get(shipId);
  if (pricing) {
    const ordered = [...pricing.groups].sort((a, b) => groupRank(a.name) - groupRank(b.name));
    for (const group of ordered) {
      const categories = group.categories
        .filter(c => counts.has(c.code))
        .map(c => ({
          code: c.code,
          perGuest: c.perGuest,
          soldOut: c.soldOut,
          cabinCount: counts.get(c.code)!,
        }));
      categories.forEach(c => counts.delete(c.code));
      if (categories.length) {
        groups.push({
          name: group.name,
          named: true,
          detail: group.size ?? undefined,
          image: group.image ? pricingImages[`./pricing/${group.image}`] : undefined,
          categories,
        });
      }
    }
  }

  // Whatever the pricing doesn't cover: every code on ships without pricing, and any code the
  // deck plan prints that the pricing page doesn't sell.
  if (counts.size) {
    groups.push({
      name: 'Other',
      named: false,
      categories: [...counts]
        .sort(([a], [b]) => a.localeCompare(b))
        .map(([code, cabinCount]) => ({code, cabinCount})),
    });
  }
  return groups;
};

/** The most guests any priced category takes on this ship, or 0 without pricing. */
export const maxGuests = (groups: CategoryGroup[]) =>
  Math.max(0, ...groups.flatMap(g => g.categories.map(c => c.perGuest?.length ?? 0)));

/** The most guests a category is sold for. */
const capacity = (category: CabinCategory) =>
  (category.perGuest ?? []).reduce<number>((most, price, i) => (price != null ? i + 1 : most), 0);

/** Standard cabins top out at four; anything bigger is what the pricing pages call family. */
const STANDARD_MAX_GUESTS = 4;

const bookable = (groups: CategoryGroup[]) => groups.flatMap(g => g.categories).filter(c => !c.soldOut);

/** Categories sold for one guest only (OO on Koningsdam). */
export const soloCodes = (groups: CategoryGroup[]) =>
  bookable(groups)
    .filter(c => capacity(c) === 1)
    .map(c => c.code);

/** Family cabins (FA and FB on Koningsdam), and the fewest guests all of them take. */
export const familyCabins = (groups: CategoryGroup[]) => {
  const family = bookable(groups).filter(c => capacity(c) > STANDARD_MAX_GUESTS);
  return {codes: family.map(c => c.code), guests: Math.min(...family.map(capacity))};
};

// Fully aft cabins are the row across the very stern, looking straight back off the ship, plus the
// corner suites that wrap around each end of it. On the plans the row is a run of at least three
// cabins packed edge to edge at one height, near the end of the hull, with no cabins behind it. (A
// normal cross-section near the stern also lines up, but has corridors between its cabins; an
// interior row just inside the stern row has cabins behind it.) A corner suite sits beyond an end
// of the row with its room block touching or overlapping the row's, and nothing behind it either.
const AFT_BAND = 0.08; // of the hull's length
const SAME_ROW = 0.003; // of the image height
const PACKED_GAP = 0.02; // of the image width
const TOUCHING = 0.01; // of the image width
const MIN_ROW = 3;

/** Codes of categories with at least one cabin facing straight aft, in deck order. */
export const fullyAftCodes = (ship: Ship) => {
  const codes = new Set<string>();
  const middle = (label: Label) => label.y + label.h / 2;
  const block = (label: Label) => label.block ?? label;

  for (const deck of ship.decks) {
    const cabins = deck.labels.filter(label => label.kind === 'cabin');
    const end = deck.hull.y + deck.hull.h;
    const near = cabins.filter(label => middle(label) > end - AFT_BAND * deck.hull.h);
    const anythingBehind = (x0: number, x1: number, y: number) =>
      cabins.some(m => middle(m) > y + SAME_ROW && m.x < x1 && m.x + m.w > x0);

    for (const label of near) {
      const row = near.filter(m => Math.abs(middle(m) - middle(label)) < SAME_ROW).sort((a, b) => a.x - b.x);
      // The packed run this label belongs to.
      let start = row.indexOf(label);
      let stop = start;
      while (start > 0 && row[start].x - (row[start - 1].x + row[start - 1].w) < PACKED_GAP) start--;
      while (stop < row.length - 1 && row[stop + 1].x - (row[stop].x + row[stop].w) < PACKED_GAP) stop++;
      const run = row.slice(start, stop + 1);
      const x0 = run[0].x;
      const x1 = run.at(-1)!.x + run.at(-1)!.w;
      if (run.length < MIN_ROW || anythingBehind(x0, x1, middle(label))) continue;

      const blocks = run.map(block);
      const bx0 = Math.min(...blocks.map(b => b.x));
      const bx1 = Math.max(...blocks.map(b => b.x + b.w));
      const by0 = Math.min(...blocks.map(b => b.y));
      const by1 = Math.max(...blocks.map(b => b.y + b.h));
      const corners = near.filter(c => {
        const b = block(c);
        return (
          (c.x + c.w <= x0 || c.x >= x1) &&
          b.x <= bx1 + TOUCHING &&
          b.x + b.w >= bx0 - TOUCHING &&
          b.y < by1 &&
          b.y + b.h > by0 &&
          !anythingBehind(c.x, c.x + c.w, middle(c))
        );
      });
      for (const cabin of [...run, ...corners]) if (cabin.category) codes.add(cabin.category);
    }
  }
  return [...codes];
};

export const findCategory = (groups: CategoryGroup[], code: string | undefined) => {
  for (const group of groups) {
    const category = group.categories.find(c => c.code === code);
    if (category) return {group, category};
  }
  return undefined;
};
