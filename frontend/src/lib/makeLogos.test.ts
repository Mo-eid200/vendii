import { describe, expect, it } from "vitest";
import { foldForSearch, makeInitials, makeLogoUrl } from "./makeLogos";

describe("make logos", () => {
  it("points to a logo only for makes that have one", () => {
    expect(makeLogoUrl("bmw")).toBe("/makes/bmw.webp");
    expect(makeLogoUrl("ducati")).toBe("/makes/ducati.svg");
    expect(makeLogoUrl("mercedes_benz")).toBe("/makes/mercedes_benz.webp");
    expect(makeLogoUrl("kymco")).toBeNull();
  });
  it("gives a letter tile to makes without a logo", () => {
    expect(makeInitials("Mercedes-Benz")).toBe("MB");
    expect(makeInitials("Land Rover")).toBe("LR");
    expect(makeInitials("Lynk & Co")).toBe("LC");
    expect(makeInitials("BYD")).toBe("BYD");
    expect(makeInitials("Lexus")).toBe("L");
  });
  it("finds names whatever their accents", () => {
    expect(foldForSearch("Škoda")).toBe("skoda");
    expect(foldForSearch("Citroën")).toContain("citroen");
  });
});
