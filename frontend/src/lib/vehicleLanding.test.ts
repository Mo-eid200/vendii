import { describe, expect, it } from "vitest";
import en from "../../messages/en.json";
import sq from "../../messages/sq.json";
import { VEHICLE_DEAL_SLUGS, vehicleCrumbLabel, vehicleLandingTitle } from "./landing";

/** A tiny stand-in for next-intl's t() over one namespace. */
function tOf(ns: Record<string, unknown>) {
  return (key: string, values: Record<string, string | number> = {}) => {
    const raw = key.split(".").reduce<unknown>((o, k) => (o as Record<string, unknown>)?.[k], ns);
    return String(raw).replace(/\{(\w+)\}/g, (_, k: string) => String(values[k] ?? ""));
  };
}

describe("vehicle landing titles", () => {
  const t = tOf(en.vehicleLanding);
  it("reads naturally with and without a make and a place", () => {
    expect(vehicleLandingTitle(t, "for-sale", { name: "Cars" }, "BMW", "Tirana")).toBe("BMW Cars for sale in Tirana");
    expect(vehicleLandingTitle(t, "for-rent", null, null, null, "Albania")).toBe("Vehicles to rent by the day in Albania");
    expect(vehicleLandingTitle(t, "for-sale", null, null, null)).toBe("Vehicles for sale");
  });
  it("keeps each language's own word order", () => {
    expect(vehicleLandingTitle(tOf(sq.vehicleLanding), "for-sale", { name: "Makina" }, "BMW", "Tiranë"))
      .toBe("Makina BMW në shitje në Tiranë");
  });
  it("labels breadcrumbs and has a title for every deal", () => {
    expect(vehicleCrumbLabel(t, { kind: "deal", deal: "long-term-rent", path: "long-term-rent" })).toBe("Vehicles for long-term rent");
    expect(vehicleCrumbLabel(t, { kind: "make", name: "Audi", path: "for-sale/audi" })).toBe("Audi");
    for (const d of VEHICLE_DEAL_SLUGS) expect(t(`deal.${d}`)).not.toBe("undefined");
  });
});

describe("new strings exist in every language", () => {
  it("has the vehicle keys everywhere", async () => {
    for (const lang of ["en", "sq", "ar", "it"]) {
      const m = (await import(`../../messages/${lang}.json`)).default;
      expect(m.vehicleLanding.hubTitle).toBeTruthy();
      expect(m.carLoan.title).toBeTruthy();
      expect(m.viewings.car.book).toBeTruthy();
      expect(m.showcaseEdit.car.viewings).toBeTruthy();
      expect(m.verifyListing.car.methodHint.documents).toBeTruthy();
      expect(m.business.kinds.car_rental).toBeTruthy();
      expect(m.footer.vehiclesHub).toBeTruthy();
    }
  });
});
