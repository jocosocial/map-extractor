import type {Deck, Label, Rect} from './ships';

/**
 * Each cabin's own room on the plan, in fractions of the image, for pointing at and tapping.
 *
 * The extractor records the colored fill behind each run of same-category rooms (a cabin's
 * `block`), not each room's walls. A run is one column of rooms down a side, or a row of them
 * across the bow, or a grid of interiors two wide. So a room is its block, cut halfway between
 * its label and each neighbour's: the one beside it on the same line, or above or below it in
 * the same column. Labels sit in the middle of their rooms, so halfway between two is the wall.
 */
export const roomBoxes = (deck: Deck): Map<Label, Rect> => {
  const byBlock = new Map<string, Label[]>();
  for (const label of deck.labels) {
    if (label.kind !== 'cabin') continue;
    const b = label.block;
    const key = b ? `${b.x},${b.y},${b.w},${b.h}` : `label:${label.x},${label.y}`;
    byBlock.set(key, [...(byBlock.get(key) ?? []), label]);
  }

  const rooms = new Map<Label, Rect>();
  for (const group of byBlock.values()) {
    for (const label of group) {
      const block = label.block ?? label;
      let x0 = block.x;
      let x1 = block.x + block.w;
      let y0 = block.y;
      let y1 = block.y + block.h;
      const cx = label.x + label.w / 2;
      const cy = label.y + label.h / 2;
      for (const other of group) {
        if (other === label) continue;
        const ox = other.x + other.w / 2;
        const oy = other.y + other.h / 2;
        // On the same line: their labels overlap top to bottom. In the same column: they overlap
        // side to side.
        const sameLine = Math.abs(oy - cy) < (label.h + other.h) / 2;
        const sameColumn = Math.abs(ox - cx) < (label.w + other.w) / 2;
        if (sameLine && !sameColumn) {
          if (ox < cx) x0 = Math.max(x0, (ox + cx) / 2);
          else x1 = Math.min(x1, (ox + cx) / 2);
        } else if (sameColumn && !sameLine) {
          if (oy < cy) y0 = Math.max(y0, (oy + cy) / 2);
          else y1 = Math.min(y1, (oy + cy) / 2);
        }
      }
      rooms.set(label, {x: x0, y: y0, w: x1 - x0, h: y1 - y0});
    }
  }
  return rooms;
};
