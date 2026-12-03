import {aftFacingCabins} from './categories';
import {mergeTouching, TOUCH_PT, type Cluster} from './clusters';
import {roomBoxes} from './rooms';
import type {Deck, Label, Ship} from './ships';

/**
 * Quick picks that highlight individual cabins rather than whole categories: only some rooms in a
 * category are accessible, connect to a neighbour, or face aft. Kept in the URL alongside the
 * picked category codes, as lowercase keys (#/hal-ko/VD,accessible), which no category code is.
 */
export interface CabinFilter {
  key: string;
  name: string;
  /** Shown in the chip on the selection rail. */
  short: string;
  description: string;
  cabins: (ship: Ship) => Set<Label>;
}

const cabinsWhere = (ship: Ship, test: (cabin: Label) => boolean) =>
  new Set(ship.decks.flatMap(deck => deck.labels.filter(label => label.kind === 'cabin' && test(label))));

export const CABIN_FILTERS: CabinFilter[] = [
  {
    key: 'accessible',
    name: 'Accessible Cabins',
    short: 'Accessible',
    description: 'fully or ambulatory accessible',
    cabins: ship => cabinsWhere(ship, cabin => Boolean(cabin.features?.some(key => key.startsWith('accessible')))),
  },
  {
    key: 'connecting',
    name: 'Connecting Cabins',
    short: 'Connecting',
    description: 'with a door through to the next cabin',
    cabins: ship => cabinsWhere(ship, cabin => Boolean(cabin.connectsTo?.length)),
  },
  {
    key: 'aft',
    name: 'Aft Facing Cabins',
    short: 'Aft facing',
    description: 'facing straight off the stern',
    cabins: aftFacingCabins,
  },
];

export const findFilter = (key: string) => CABIN_FILTERS.find(filter => filter.key === key);

/** The matching cabins on this deck, rooms that touch grouped into one outlined block. */
export const filterClusters = (ship: Ship, deck: Deck, filter: string, cabins: Set<Label>, color: string): Cluster[] => {
  const {w: W, h: H} = ship.geometry.imagePx;
  const rooms = [...roomBoxes(deck)]
    .filter(([label]) => cabins.has(label))
    .map(([label, room]) => {
      const box = {x: room.x * W, y: room.y * H, w: room.w * W, h: room.h * H};
      return {...box, code: filter, color, blocks: [box], cabins: [label]};
    });
  return mergeTouching(rooms, TOUCH_PT * ship.geometry.zoom);
};
