import type {Deck, Label, Rect, Ship} from './ships';

/** In image pixels. */
export interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

/**
 * Outline colors for highlighted categories, in pick order. Dark enough to read against the plans'
 * pastel room fills, and drawn over a white halo so they also read against the dimmed deck.
 */
export const HIGHLIGHT_COLORS = [
  'rgb(6, 57, 83)', // Twitarr blue
  'rgb(194, 24, 91)', // magenta
  'rgb(46, 125, 50)', // green
  'rgb(230, 81, 0)', // orange
  'rgb(94, 53, 177)', // purple
  'rgb(0, 121, 107)', // teal
  'rgb(121, 85, 72)', // brown
];

export const highlightColor = (index: number) => HIGHLIGHT_COLORS[index % HIGHLIGHT_COLORS.length];

export interface Cluster extends Box {
  /** The category this cluster belongs to, and the color it's outlined in. */
  code: string;
  color: string;
  /** The fills that make up the cluster. Drawn individually, since their union needn't be a rectangle. */
  blocks: Box[];
  cabins: Label[];
}

// Blocks closer than this (in PDF points) are one cluster. Rooms sharing a wall touch exactly;
// the narrowest corridor between blocks on these plans is about 3.5pt.
export const TOUCH_PT = 1.2;

/**
 * Groups one category's cabins on a deck into the blocks of rooms a person would point at.
 *
 * The deck plans paint each run of same-category rooms with a single colored fill, which
 * extract_decks.py records as every cabin's `block`. Cabins sharing a block are one cluster, and
 * blocks that touch (back-to-back interiors, a run drawn as two fills) merge into one.
 */
export const clustersFor = (ship: Ship, deck: Deck, category: string, color: string): Cluster[] => {
  const {w: W, h: H} = ship.geometry.imagePx;
  const gap = TOUCH_PT * ship.geometry.zoom;

  const byBlock = new Map<string, Cluster>();
  for (const label of deck.labels) {
    if (label.kind !== 'cabin' || label.category !== category) continue;
    const block: Rect = label.block ?? label;
    const key = `${block.x},${block.y},${block.w},${block.h}`;
    let cluster = byBlock.get(key);
    if (!cluster) {
      const box = {x: block.x * W, y: block.y * H, w: block.w * W, h: block.h * H};
      cluster = {...box, code: category, color, blocks: [box], cabins: []};
      byBlock.set(key, cluster);
    }
    cluster.cabins.push(label);
  }

  return mergeTouching([...byBlock.values()], gap);
};

/** Merges clusters whose boxes touch (within `gap` image pixels), sorted top to bottom. */
export const mergeTouching = (input: Cluster[], gap: number): Cluster[] => {
  const clusters = [...input];
  const boxesTouch = (a: Box, b: Box) =>
    a.x <= b.x + b.w + gap && b.x <= a.x + a.w + gap && a.y <= b.y + b.h + gap && b.y <= a.y + a.h + gap;
  const touches = (a: Cluster, b: Cluster) => a.blocks.some(p => b.blocks.some(q => boxesTouch(p, q)));

  // Merge until nothing touches; a deck has at most a few dozen blocks per category.
  for (let merged = true; merged; ) {
    merged = false;
    outer: for (let i = 0; i < clusters.length; i++) {
      for (let j = i + 1; j < clusters.length; j++) {
        const a = clusters[i];
        const b = clusters[j];
        if (!touches(a, b)) continue;
        const x = Math.min(a.x, b.x);
        const y = Math.min(a.y, b.y);
        clusters[i] = {
          ...a,
          x,
          y,
          w: Math.max(a.x + a.w, b.x + b.w) - x,
          h: Math.max(a.y + a.h, b.y + b.h) - y,
          blocks: [...a.blocks, ...b.blocks],
          cabins: [...a.cabins, ...b.cabins],
        };
        clusters.splice(j, 1);
        merged = true;
        break outer;
      }
    }
  }

  return clusters.sort((a, b) => a.y - b.y || a.x - b.x);
};

/**
 * SVG path data for the outline of a union of boxes: just its outer edges, not the walls between
 * the boxes inside it. Each box grows by `snap` first so the narrow gaps the plans leave between
 * neighbouring fills close up rather than showing as seams.
 */
export const outlinePath = (boxes: Box[], snap: number): string => {
  const grown = boxes.map(b => ({x0: b.x - snap, y0: b.y - snap, x1: b.x + b.w + snap, y1: b.y + b.h + snap}));
  const xs = [...new Set(grown.flatMap(b => [b.x0, b.x1]))].sort((a, b) => a - b);
  const ys = [...new Set(grown.flatMap(b => [b.y0, b.y1]))].sort((a, b) => a - b);
  // Which cells of the grid the box edges make are inside the union.
  const filled = ys.slice(1).map((_, j) =>
    xs.slice(1).map((_, i) => {
      const cx = (xs[i] + xs[i + 1]) / 2;
      const cy = (ys[j] + ys[j + 1]) / 2;
      return grown.some(b => cx > b.x0 && cx < b.x1 && cy > b.y0 && cy < b.y1);
    }),
  );
  const inside = (i: number, j: number) => Boolean(filled[j]?.[i]);

  // An edge is outline where it has filled on one side only; runs of them join into one segment.
  const parts: string[] = [];
  for (let j = 0; j < ys.length; j++) {
    let start: number | undefined;
    for (let i = 0; i <= xs.length - 1; i++) {
      const edge = i < xs.length - 1 && inside(i, j - 1) !== inside(i, j);
      if (edge && start === undefined) start = xs[i];
      if (!edge && start !== undefined) {
        parts.push(`M${start} ${ys[j]}H${xs[i]}`);
        start = undefined;
      }
    }
  }
  for (let i = 0; i < xs.length; i++) {
    let start: number | undefined;
    for (let j = 0; j <= ys.length - 1; j++) {
      const edge = j < ys.length - 1 && inside(i - 1, j) !== inside(i, j);
      if (edge && start === undefined) start = ys[j];
      if (!edge && start !== undefined) {
        parts.push(`M${xs[i]} ${start}V${ys[j]}`);
        start = undefined;
      }
    }
  }
  return parts.join('');
};

