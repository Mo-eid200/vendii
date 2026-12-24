import { describe, expect, it } from "vitest";
import { fromSearch } from "./carRental";
import { defaultTimes, omit, readTime, toggleIn } from "./rentQuery";

describe("rental search address", () => {
  it("defaults to tomorrow 10:00 in the country's time zone for three days", () => {
    // 20:00 UTC on a winter day is 21:00 in Tirana (UTC+1): tomorrow 10:00 there is 09:00 UTC.
    const winter = defaultTimes(new Date("2027-01-15T20:00:00Z"), "Europe/Tirane");
    expect(winter.start).toBe("2027-01-16T09:00:00.000Z");
    expect(winter.end).toBe("2027-01-19T09:00:00.000Z");
    // In summer Tirana is UTC+2, and 23:30 UTC is already the next day there.
    expect(defaultTimes(new Date("2027-07-10T23:30:00Z"), "Europe/Tirane").start).toBe("2027-07-12T08:00:00.000Z");
    // Other countries: Dubai (UTC+4), New York (UTC-5 in winter), and a half-hour zone (India, UTC+5:30).
    expect(defaultTimes(new Date("2027-01-15T20:00:00Z"), "Asia/Dubai").start).toBe("2027-01-17T06:00:00.000Z");
    expect(defaultTimes(new Date("2027-01-15T20:00:00Z"), "America/New_York").start).toBe("2027-01-16T15:00:00.000Z");
    expect(defaultTimes(new Date("2027-01-15T20:00:00Z"), "Asia/Kolkata").start).toBe("2027-01-17T04:30:00.000Z");
  });
  it("reads times and drops past or broken ones", () => {
    const now = Date.parse("2027-01-15T12:00:00Z");
    expect(readTime("2027-01-20T09:00:00Z", now)).toBe("2027-01-20T09:00:00.000Z");
    expect(readTime("2027-01-10T09:00:00Z", now)).toBeNull();
    expect(readTime("soon", now)).toBeNull();
    expect(readTime(undefined, now)).toBeNull();
  });
  it("switches comma list values and omits keys", () => {
    expect(toggleIn(undefined, "manual")).toBe("manual");
    expect(toggleIn("manual,automatic", "manual")).toBe("automatic");
    expect(toggleIn("automatic", "manual")).toBe("automatic,manual");
    expect(omit({ a: "1", page: "2", bbox: "x" }, "page", "bbox")).toEqual({ a: "1" });
  });
  it("carries the searched times into the listing", () => {
    const now = Date.parse("2027-01-15T12:00:00Z");
    const got = fromSearch("?start=2027-01-20T09:00:00Z&end=2027-01-23T09:00:00Z&driver=true", now);
    expect(got?.driver).toBe(true);
    expect(got?.start.toISOString()).toBe("2027-01-20T09:00:00.000Z");
    expect(fromSearch("?start=2027-01-23T09:00:00Z&end=2027-01-20T09:00:00Z", now)).toBeNull();
    expect(fromSearch("?start=2027-01-10T09:00:00Z&end=2027-01-12T09:00:00Z", now)).toBeNull();
    expect(fromSearch("", now)).toBeNull();
  });
});
