import { describe, expect, it } from "vitest";
import { qrMatrix } from "./qr";

const finderAt = (m: boolean[][], x0: number, y0: number) => {
  for (let y = 0; y < 7; y++) for (let x = 0; x < 7; x++) {
    const ring = Math.max(Math.abs(x - 3), Math.abs(y - 3));
    if (m[y0 + y]![x0 + x] !== (ring !== 2)) return false;
  }
  return true;
};

describe("qrMatrix", () => {
  it("picks the smallest version that fits, with the three finder patterns in place", () => {
    const uri = "otpauth://totp/VENDII:admin%40vendii.net?secret=JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP&issuer=VENDII";
    const m = qrMatrix(uri);
    expect(m.length).toBe(41); // version 6
    expect(finderAt(m, 0, 0) && finderAt(m, m.length - 7, 0) && finderAt(m, 0, m.length - 7)).toBe(true);
    expect(m[m.length - 8]![8]).toBe(true); // the dark module
    expect(qrMatrix("hello").length).toBe(21);
  });
  it("is the same every time and refuses text it cannot hold", () => {
    expect(qrMatrix("VENDII")).toEqual(qrMatrix("VENDII"));
    expect(qrMatrix("s".repeat(213)).length).toBe(57);
    expect(() => qrMatrix("s".repeat(214))).toThrow();
  });
});
