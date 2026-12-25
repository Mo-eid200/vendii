import { describe, expect, it } from "vitest";
import { addDays, nightsBetween, readDay, readStay, scoreWord, stayParams, statusTone, todayIn, toggleIn } from "./stays";

describe("stay dates", () => {
  it("moves calendar days without a time zone", () => {
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
    expect(addDays("2027-03-01", -1)).toBe("2027-02-28");
    expect(nightsBetween("2026-12-30", "2027-01-02")).toBe(3);
  });
  it("reads today in the country's own calendar", () => {
    const late = new Date("2026-12-25T23:30:00Z");
    expect(todayIn("Europe/Tirane", late)).toBe("2026-12-26");
    expect(todayIn("America/New_York", late)).toBe("2026-12-25");
    expect(todayIn("Not/AZone", late)).toBe("2026-12-25");
  });
  it("drops days that passed or aren't days", () => {
    expect(readDay("2026-12-24", "2026-12-25")).toBeNull();
    expect(readDay("2026-13-40", "2026-12-25")).toBeNull();
    expect(readDay("tomorrow", "2026-12-25")).toBeNull();
    expect(readDay("2026-12-26", "2026-12-25")).toBe("2026-12-26");
  });
});

describe("the stay asked in the address", () => {
  it("falls back to tomorrow for two nights", () => {
    expect(readStay({}, "2026-12-25")).toEqual({ check_in: "2026-12-26", check_out: "2026-12-28", adults: 2, children: 0, rooms: 1, nights: 2 });
    expect(readStay({ check_in: "2027-01-05", check_out: "2027-01-03" }, "2026-12-25").nights).toBe(2);
    expect(readStay({ check_in: "2027-01-01", check_out: "2027-06-01" }, "2026-12-25").check_in).toBe("2026-12-26");
  });
  it("keeps guests within what a booking allows, with an adult in every room", () => {
    const s = readStay({ check_in: "2027-01-01", check_out: "2027-01-04", adults: "1", rooms: "3", children: "99" }, "2026-12-25");
    expect(s).toMatchObject({ nights: 3, adults: 3, rooms: 3, children: 10 });
  });
  it("writes only what differs from the defaults", () => {
    expect(stayParams({ check_in: "2027-01-01", check_out: "2027-01-03", adults: 2, children: 0, rooms: 1 }))
      .toEqual({ check_in: "2027-01-01", check_out: "2027-01-03", adults: "2" });
    expect(stayParams({ check_in: "2027-01-01", check_out: "2027-01-03", adults: 4, children: 1, rooms: 2 }))
      .toMatchObject({ children: "1", rooms: "2" });
  });
});

describe("labels", () => {
  it("names guest scores the way guests read them", () => {
    expect([9.4, 8, 7.2, 6.5, 4].map(scoreWord)).toEqual(["superb", "very_good", "good", "pleasant", "fair"]);
  });
  it("colours statuses by what they need", () => {
    expect(statusTone("confirmed")).toBe("trust");
    expect(statusTone("requested")).toBe("signal");
    expect(statusTone("cancelled")).toBe("quiet");
  });
  it("toggles a value in a comma list", () => {
    expect(toggleIn("pool,wifi", "wifi")).toBe("pool");
    expect(toggleIn(undefined, "spa")).toBe("spa");
  });
});
