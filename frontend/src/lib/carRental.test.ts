import { describe, expect, it } from "vitest";
import { fromZoneInput, fuelLabel, nextHour, rentalDays, toLocalInput, toZoneInput } from "./carRental";

describe("car rental helpers", () => {
  it("counts started days like the API", () => {
    const a = new Date("2027-03-01T10:00:00Z");
    expect(rentalDays(a, new Date("2027-03-02T10:00:00Z"))).toBe(1);
    expect(rentalDays(a, new Date("2027-03-02T11:00:00Z"))).toBe(2);
    expect(rentalDays(a, a)).toBe(0);
  });
  it("rounds to the next hour and formats inputs", () => {
    const d = nextHour(2, new Date(2027, 2, 1, 9, 20));
    expect([d.getHours(), d.getMinutes()]).toEqual([12, 0]);
    expect(toLocalInput(new Date(2027, 0, 5, 7, 3))).toBe("2027-01-05T07:03");
    expect(fuelLabel(6)).toBe("6/8");
    expect(fuelLabel(9)).toBe("8/8");
  });
});
describe("times on the clock of the place of the rental", () => {
  it("shows an instant on the zone's wall clock and reads it back", () => {
    const at = new Date("2026-12-26T09:00:00Z");
    expect(toZoneInput(at, "Europe/Tirane")).toBe("2026-12-26T10:00");
    expect(fromZoneInput("2026-12-26T10:00", "Europe/Tirane").toISOString()).toBe(at.toISOString());
    expect(fromZoneInput("2026-07-01T10:00", "Europe/Tirane").toISOString()).toBe("2026-07-01T08:00:00.000Z");
    expect(Number.isNaN(fromZoneInput("", "UTC").getTime())).toBe(true);
  });
});
