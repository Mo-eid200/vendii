import { describe, expect, it } from "vitest";
import { detectImportKind } from "./importKind";

describe("import kind from a link or an ad", () => {
  it("reads common ad links", () => {
    expect(detectImportKind("https://www.merrjep.al/njoftim/shitet-golf-7-automjete-makina/123")).toBe("vehicles");
    expect(detectImportKind("https://www.merrjep.al/njoftim/apartament-2-1-ne-shitje-tirane/987")).toBe("real_estate");
    expect(detectImportKind("https://duapune.com/jobs/12/punesim-kamarier")).toBe("jobs");
  });
  it("reads pasted text in other languages", () => {
    expect(detectImportKind("شقة للبيع في تيرانا 120 m2")).toBe("real_estate");
    expect(detectImportKind("Vendo BMW X5 2019, 90.000 km, automatico")).toBe("vehicles");
  });
  it("says nothing when unsure", () => {
    expect(detectImportKind("https://example.com/item/42")).toBeNull();
    expect(detectImportKind("")).toBeNull();
    expect(detectImportKind("https://x.al/%E0%A4%A")).toBeNull();
  });
});
