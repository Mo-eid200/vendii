import { describe, expect, it } from "vitest";
import { bedroomsLabel, handoverQuarter, planTotal, slugPreview } from "./projects";

describe("planTotal", () => {
  it("adds the steps and ignores a half-typed one", () => {
    expect(planTotal([{ label: "a", percent: 30 }, { label: "b", percent: 70 }])).toBe(100);
    expect(planTotal([{ label: "a", percent: 30 }, { label: "b", percent: Number.NaN }])).toBe(30);
    expect(planTotal([])).toBe(0);
  });
});

describe("handoverQuarter", () => {
  it("turns a date into a quarter", () => {
    expect(handoverQuarter("2028-06-30")).toEqual({ quarter: 2, year: 2028 });
    expect(handoverQuarter("2027-01-01")).toEqual({ quarter: 1, year: 2027 });
    expect(handoverQuarter("2027-12-31")).toEqual({ quarter: 4, year: 2027 });
    expect(handoverQuarter(null)).toBeNull();
    expect(handoverQuarter("soon")).toBeNull();
  });
});

describe("bedroomsLabel", () => {
  it("reads like a buyer would say it", () => {
    expect(bedroomsLabel([1, 3], "Studio")).toBe("1–3");
    expect(bedroomsLabel([2, 2], "Studio")).toBe("2");
    expect(bedroomsLabel([0, 2], "Studio")).toBe("Studio–2");
    expect(bedroomsLabel(null, "Studio")).toBeNull();
  });
});

describe("slugPreview", () => {
  it("matches the server's slug rules", () => {
    expect(slugPreview("Rezidenca Blloku, Faza 2")).toBe("rezidenca-blloku-faza-2");
    expect(slugPreview("Kompleksi Lumë & Diell")).toBe("kompleksi-lume-diell");
    expect(slugPreview("برج")).toBe("");
  });
});
