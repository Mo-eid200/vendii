import { describe, expect, it } from "vitest";
import { formatPercent } from "./format";

describe("formatPercent", () => {
  it("shows the percentage the dashboard holds, with at most two decimals", () => {
    expect(formatPercent(2.5, "en")).toBe("2.5%");
    expect(formatPercent(3, "en")).toBe("3%");
    expect(formatPercent(1.75, "en")).toBe("1.75%");
  });
});
