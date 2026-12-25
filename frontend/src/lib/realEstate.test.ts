import { describe, expect, it } from "vitest";
import { crumbLabel, landingTitle } from "./landing";
import { daysBetween, perSquareMeter, pinPrice, recentDrop } from "./realEstate";

const DAY = 86_400_000;

describe("perSquareMeter", () => {
  const eur = (amount: number | null) => ({ amount, currency: "EUR" });
  it("divides the price by the floor or land area", () => {
    expect(perSquareMeter(eur(15_000_000), { area_m2: 100 }, "real_estate.residential.apartments", "sale")).toBe(150_000);
    expect(perSquareMeter(eur(5_000_000), { land_area_m2: "500" }, "real_estate.land", "sale")).toBe(10_000);
  });
  it("skips nightly stays, other sectors and missing data", () => {
    expect(perSquareMeter(eur(8_000), { area_m2: 40 }, "real_estate.residential.apartments", "rent_short")).toBeNull();
    expect(perSquareMeter(eur(900_000), { area_m2: 40 }, "vehicles.cars", "sale")).toBeNull();
    expect(perSquareMeter(eur(null), { area_m2: 40 }, "real_estate.residential.apartments", "sale")).toBeNull();
    expect(perSquareMeter(eur(100), {}, "real_estate.residential.apartments", "sale")).toBeNull();
  });
});

describe("recentDrop", () => {
  const now = Date.UTC(2026, 11, 16);
  it("flags a cut in the last 30 days", () => {
    expect(recentDrop({ from: 100_000, at: new Date(now - 3 * DAY).toISOString() }, now, 92_000)).toBe(8);
  });
  it("ignores old cuts, rises and tiny changes", () => {
    expect(recentDrop({ from: 100_000, at: new Date(now - 31 * DAY).toISOString() }, now, 90_000)).toBeNull();
    expect(recentDrop({ from: 90_000, at: new Date(now - DAY).toISOString() }, now, 100_000)).toBeNull();
    expect(recentDrop({ from: 100_000, at: new Date(now - DAY).toISOString() }, now, 99_800)).toBeNull();
    expect(recentDrop(null, now, 1)).toBeNull();
  });
});

describe("helpers", () => {
  it("formats short pin prices", () => {
    expect(pinPrice({ amount: 8_500_000, currency: "EUR" }, "en")).toMatch(/85k/i);
    expect(pinPrice({ amount: null, currency: "EUR" }, "en")).toBeNull();
  });
  it("counts whole days", () => {
    expect(daysBetween(new Date(Date.UTC(2026, 11, 1)).toISOString(), Date.UTC(2026, 11, 16, 5))).toBe(15);
  });
});

describe("landing titles", () => {
  const msgs: Record<string, string> = {
    all: "Property", group: "{name} property", title: "{type} {deal} in {place}", titleCountry: "{type} {deal} in {country}", titleAll: "{type} {deal}",
    "deal.for-rent": "for rent", "deal.for-sale": "for sale", dealCrumb: "Property {deal}",
  };
  const t = (k: string, v: Record<string, string | number> = {}) =>
    (msgs[k] ?? k).replace(/\{(\w+)\}/g, (_, n: string) => String(v[n] ?? ""));
  it("builds the H1 from deal, type and place", () => {
    expect(landingTitle(t, "for-rent", { name: "Apartments" }, "Tirana")).toBe("Apartments for rent in Tirana");
    expect(landingTitle(t, "for-sale", { name: "Residential", leaf: false }, null, "Albania")).toBe("Residential property for sale in Albania");
    expect(landingTitle(t, "for-sale", null, null, "Italy")).toBe("Property for sale in Italy");
    expect(landingTitle(t, "for-sale", null, null)).toBe("Property for sale");
  });
  it("labels breadcrumbs", () => {
    expect(crumbLabel(t, { kind: "deal", deal: "for-rent", path: "for-rent" })).toBe("Property for rent");
    expect(crumbLabel(t, { kind: "city", name: "Tirana", path: "for-rent/tirana" })).toBe("Tirana");
  });
});
