import shipIndex from 'virtual:ship-index';

// Everything here is read from ../output, which extract_decks.py writes. Rerun the extractor
// and the browser picks up new ships and decks with no code changes.

export interface Rect {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface Label extends Rect {
  kind: 'cabin' | 'venue' | 'facility';
  name: string;
  number: number | null;
  category: string | null;
  raw: string;
  /** Cabins only: the colored fill behind this cabin's run of same-category rooms. */
  block?: Rect | null;
  side: 'port' | 'starboard' | 'center';
  region: 'forward' | 'midship' | 'aft';
  /** Cabins only: a trailing letter in the printed number (7000A). */
  suffix?: string | null;
  /** Other names for a venue, from venues.json. */
  aliases?: string[];
  /** Cabins only: keys into the ship's `staterooms.features`, from the symbols printed on the room. */
  features?: string[];
  /** Cabins only: per-feature detail for this room ("Roll-in shower only"). */
  featureNotes?: Record<string, string>;
  /** Cabins only: the rooms this one connects to, as number plus suffix ("7044"). */
  connectsTo?: string[];
  /** Cabins only: things the brochure says about this room alone. */
  notes?: string[];
}

/** One of the deck plans' stateroom symbols, from the legend beside the map. */
export interface StateroomFeature {
  key: string;
  label: string;
  /** The legend's full text after the label (the accessibility entries list their rooms here). */
  detail: string | null;
  group: 'stateroom' | 'accessibility';
}

/** What the deck plans say about every room in one category. */
export interface StateroomCategory {
  code: string;
  /** The brochure's heading ("Verandah Suites"). */
  section: string | null;
  name: string;
  description: string;
  area: {min: number; max: number; note: string | null} | null;
  /** Statements about the whole category ("All VH-category staterooms have partially obstructed views."). */
  notes: string[];
}

export interface Deck {
  number: number;
  name: string;
  title: string;
  image: string;
  /** This deck's own outline within the shared image, in fractions of it. */
  hull: Rect;
  labels: Label[];
}

export interface Ship {
  ship: string;
  shipName: string;
  geometry: {imagePx: {w: number; h: number}; zoom: number};
  staterooms: {
    /** What every stateroom has. */
    intro: string | null;
    features: StateroomFeature[];
    categories: Record<string, StateroomCategory>;
  };
  decks: Deck[];
}

// Each ship's full label index loads only when that ship is opened.
const shipLoaders = import.meta.glob<Ship>('../../output/*/ship.json', {import: 'default'});
const deckImages = import.meta.glob<string>('../../output/*/*.png', {
  eager: true,
  query: '?url',
  import: 'default',
});

export interface ShipSummary {
  id: string;
  name: string;
}

export const ships: ShipSummary[] = [...shipIndex].sort((a, b) => a.name.localeCompare(b.name));

export const loadShip = (id: string): Promise<Ship> | undefined =>
  shipLoaders[`../../output/${id}/ship.json`]?.();

export const deckImageUrl = (shipId: string, deck: Deck) => deckImages[`../../output/${shipId}/${deck.image}`];

/** A cabin's stateroom number as printed, with any trailing letter ("7000A"). */
export const cabinId = (label: Label) => `${label.number}${label.suffix ?? ''}`;
