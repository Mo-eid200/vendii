import { describe, expect, it } from "vitest";
import { contentWidth, planRow, uniqueById, type RowBox } from "./motionRow";

// A 1920px desktop: 320px cards, 20px gaps, the cards lined up with the 1200px page column.
const desktop: RowBox = { viewport: 1905, card: 320, gap: 20, padStart: 352, padEnd: 352 };
// A phone: cards 78% of the screen wide.
const phone: RowBox = { viewport: 390, card: 304, gap: 16, padStart: 16, padEnd: 16 };

describe("uniqueById", () => {
  it("keeps each listing once, in the order the API sent them", () => {
    const rows = [{ id: "a" }, { id: "b" }, { id: "a" }, { id: "c" }, { id: "b" }];
    expect(uniqueById(rows).map((r) => r.id)).toEqual(["a", "b", "c"]);
  });
  it("leaves a list with no repeats as it is", () => {
    expect(uniqueById([{ id: "x" }, { id: "y" }]).map((r) => r.id)).toEqual(["x", "y"]);
    expect(uniqueById([])).toEqual([]);
  });
});

describe("planRow", () => {
  it("shows two listings once each on a desktop, standing still, with room for the post tile", () => {
    expect(planRow(2, desktop)).toEqual({ overflow: false, loop: false, addTile: true });
  });
  it("never loops a row too short to fill the screen plus one card", () => {
    for (let n = 1; n <= 5; n++) expect(planRow(n, desktop).loop).toBe(false);
  });
  it("loops only once a set is wider than the screen plus a card, so a copy is never on screen with its original", () => {
    for (let n = 1; n <= 16; n++) {
      const plan = planRow(n, desktop);
      if (plan.loop) expect(n * (desktop.card + desktop.gap)).toBeGreaterThanOrEqual(desktop.viewport + desktop.card + desktop.gap);
    }
    expect(planRow(6, desktop).loop).toBe(false);   // 6 × 340 = 2040 < 1905 + 340
    expect(planRow(7, desktop).loop).toBe(true);    // 7 × 340 = 2380
    expect(planRow(16, desktop)).toEqual({ overflow: true, loop: true, addTile: false });
  });
  it("lets a phone scroll through two listings without repeating them", () => {
    expect(planRow(2, phone)).toEqual({ overflow: true, loop: false, addTile: false });
    expect(planRow(1, phone)).toEqual({ overflow: false, loop: false, addTile: false });
    expect(planRow(3, phone).loop).toBe(true);      // 3 × 320 = 960 ≥ 390 + 320
  });
  it("has nothing to plan for an empty row", () => {
    expect(planRow(0, desktop)).toEqual({ overflow: false, loop: false, addTile: false });
  });
  it("measures padding, cards and the gaps between them", () => {
    expect(contentWidth(2, desktop)).toBe(352 + 320 + 20 + 320 + 352);
    expect(contentWidth(0, desktop)).toBe(704);
  });
});
