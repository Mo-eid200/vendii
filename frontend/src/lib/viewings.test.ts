import { describe, expect, it } from "vitest";
import { utcToZonedInput, zonedToUtc } from "./viewings";

describe("zonedToUtc", () => {
  it("reads the clock time in the property's zone, not the browser's", () => {
    expect(zonedToUtc("2026-12-18T10:30", "Europe/Tirane")).toBe("2026-12-18T09:30:00.000Z");
    expect(zonedToUtc("2026-07-18T10:30", "Europe/Tirane")).toBe("2026-07-18T08:30:00.000Z");
    expect(zonedToUtc("2026-12-18T10:30", "UTC")).toBe("2026-12-18T10:30:00.000Z");
  });
  it("handles the hours around a clock change", () => {
    // Clocks go back on 25 Oct 2026 at 03:00 in Tirana: 02:30 happens twice; we take the first.
    expect(zonedToUtc("2026-10-25T02:30", "Europe/Tirane")).toBe("2026-10-25T00:30:00.000Z");
    // Clocks go forward on 29 Mar 2026 at 02:00: 02:30 does not exist and moves to 03:30.
    expect(zonedToUtc("2026-03-29T02:30", "Europe/Tirane")).toBe("2026-03-29T01:30:00.000Z");
  });
  it("rejects what is not a datetime-local value", () => {
    expect(zonedToUtc("18/12/2026 10:30", "Europe/Tirane")).toBeNull();
    expect(zonedToUtc("", "Europe/Tirane")).toBeNull();
  });
});

describe("utcToZonedInput", () => {
  it("is the inverse for ordinary times", () => {
    expect(utcToZonedInput("2026-12-18T09:30:00.000Z", "Europe/Tirane")).toBe("2026-12-18T10:30");
    expect(zonedToUtc(utcToZonedInput("2026-07-01T15:05:00Z", "Asia/Dubai"), "Asia/Dubai")).toBe("2026-07-01T15:05:00.000Z");
  });
});
