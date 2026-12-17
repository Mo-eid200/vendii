import { describe, expect, it } from "vitest";
import { addDays, addMonths, diffDays, monthGrid, nextTaken, nightTaken, overlaps, unitPrice } from "./rentals";

describe("rental dates", () => {
  it("adds days and counts nights", () => {
    expect(addDays("2027-02-27", 2)).toBe("2027-03-01");
    expect(diffDays("2027-03-01", "2027-03-04")).toBe(3);
  });

  it("adds months like the server, clamping to the month's last day", () => {
    expect(addMonths("2027-01-31", 1)).toBe("2027-02-28");
    expect(addMonths("2028-01-31", 1)).toBe("2028-02-29");
    expect(addMonths("2026-11-15", 3)).toBe("2027-02-15");
  });

  it("treats the check-out day as free", () => {
    const busy = [{ start: "2027-03-05", end: "2027-03-08" }];
    expect(nightTaken("2027-03-05", busy)).toBe(true);
    expect(nightTaken("2027-03-08", busy)).toBe(false);
    expect(overlaps("2027-03-01", "2027-03-05", busy)).toBe(false);
    expect(overlaps("2027-03-01", "2027-03-06", busy)).toBe(true);
    expect(nextTaken("2027-03-01", busy)).toBe("2027-03-05");
    expect(nextTaken("2027-03-09", busy)).toBeNull();
  });

  it("lays a month out Monday first", () => {
    const weeks = monthGrid(2027, 1); // February 2027 starts on a Monday
    expect(weeks[0]![0]).toBe("2027-02-01");
    expect(weeks.flat().filter(Boolean)).toHaveLength(28);
    expect(weeks.every((w) => w.length === 7)).toBe(true);
  });

  it("reads a night or month price from the listing's price", () => {
    expect(unitPrice("daily", 7000, "week")).toBe(1000);
    expect(unitPrice("daily", 60000, "month")).toBeNull();
    expect(unitPrice("monthly", 1200000, "year")).toBe(100000);
  });
});
