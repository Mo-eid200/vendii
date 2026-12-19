import { describe, expect, it } from "vitest";
import { BUSINESS, PERSONAL, visibleNav } from "./accountNav";

const keys = (ctx: Parameters<typeof visibleNav>[1]) =>
  visibleNav(BUSINESS, ctx).map((g) => [g.key, g.items.map((i) => i.key)]);

describe("company menu", () => {
  it("groups the pages into listings, clients and deals, the company itself, and plan and settings", () => {
    expect(keys({ canManage: true, role: "owner", kind: "real_estate_agency" })).toEqual([
      [null, ["overview", "inbox"]],
      ["listings", ["companyListings", "projects", "feeds", "marketing"]],
      ["deals", ["leads", "deals", "viewings", "rentals", "mediation"]],
      ["company", ["company", "companyProfile", "team", "performance", "hiring", "workspace"]],
      ["account", ["businessPlan", "invoices", "assistant", "messenger"]],
    ]);
  });
  it("shows each person only the pages their role and company type allow", () => {
    const viewer = keys({ canManage: false, role: "viewer", kind: "store" });
    expect(viewer[1]).toEqual(["listings", ["companyListings", "marketing"]]);
    expect(viewer[2]).toEqual(["deals", ["deals", "viewings", "rentals", "mediation"]]);
    expect(viewer.at(-1)).toEqual(["account", ["assistant", "messenger"]]);
  });
  it("lists every page once, and keeps the personal menu as one list", () => {
    const all = BUSINESS.flatMap((g) => g.items.map((i) => i.key));
    expect(new Set(all).size).toBe(all.length);
    expect(visibleNav(PERSONAL, { canManage: false, role: null, kind: null })).toHaveLength(1);
  });
});
