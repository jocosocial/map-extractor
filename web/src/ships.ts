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
