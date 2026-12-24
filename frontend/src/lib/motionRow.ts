/**
 * Layout rules for the homepage's moving rows (components/home/MotionRow.tsx), kept pure so they can be tested.
 *
 * Each listing shows once. A row only runs as an endless loop when it holds enough different listings that a card
 * and its looping copy can never be on screen together; a shorter row stays as it is, with room for a "post a
 * listing" tile when there is space left.
 */

/** Drops repeats of the same listing, keeping the first one (the API's order puts paid listings first). */
export function uniqueById<T extends { id: string }>(items: readonly T[]): T[] {
  const seen = new Set<string>();
  const out: T[] = [];
  for (const it of items) {
    if (seen.has(it.id)) continue;
    seen.add(it.id);
    out.push(it);
  }
  return out;
}

export interface RowBox {
  /** The row's visible width in px. */
  viewport: number;
  /** One card's width in px. */
  card: number;
  /** The gap between cards in px. */
  gap: number;
  /** Padding before the first card and after the last one, in px. */
  padStart: number;
  padEnd: number;
}

/** Width the row's content needs for `count` cards, padding included. */
export function contentWidth(count: number, b: RowBox): number {
  if (count <= 0) return b.padStart + b.padEnd;
  return b.padStart + count * b.card + (count - 1) * b.gap + b.padEnd;
}

export interface RowPlan {
  /** The cards don't all fit, so the row can be moved (arrows, drift, mouse steering). */
  overflow: boolean;
  /** The row has enough listings to loop forever without a listing showing twice at once. */
  loop: boolean;
  /** There is room after the last card for the "post a listing" tile. */
  addTile: boolean;
}

/**
 * Decides how a row of `count` different listings is shown in the given box.
 * Looping needs one full set to be at least a screen plus a card wide: the copy of any card is then a full
 * set further on, past the screen's far edge, so the same listing is never seen twice at the same time.
 */
export function planRow(count: number, b: RowBox): RowPlan {
  const step = b.card + b.gap;
  const overflow = count > 0 && contentWidth(count, b) > b.viewport + 1;
  const loop = count >= 2 && step > 0 && count * step >= b.viewport + step;
  const addTile = count > 0 && contentWidth(count + 1, b) <= b.viewport + 1;
  return { overflow, loop, addTile };
}
