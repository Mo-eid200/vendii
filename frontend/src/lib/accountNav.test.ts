import { describe, expect, it } from "vitest";
import { BUSINESS, PERSONAL, visibleNav } from "./accountNav";

const keys = (groups: typeof BUSINESS, role: string | null, kind: string | null = "real_estate_agency") =>
  visibleNav(groups, { role, kind }).map((g) => [g.key, g.items.map((i) => i.key)]);

describe("company menu", () => {
  it("gives the owner and admins every page, in four groups", () => {
    const owner = keys(BUSINESS, "owner");
    expect(owner).toEqual([
      [null, ["overview", "inbox", "communications"]],
      ["listings", ["companyListings", "projects", "feeds", "marketing"]],
      ["deals", ["leads", "deals", "viewings", "rentals", "carRentals", "stays", "mediation"]],
      ["company", ["company", "companyProfile", "team", "performance", "hiring", "workspace"]],
      ["account", ["businessPlan", "invoices", "payments", "assistant", "security"]],
    ]);
    expect(keys(BUSINESS, "admin")).toEqual(owner);
  });
  it("gives managers the team's work, without the company's details, money or ads", () => {
    expect(keys(BUSINESS, "manager")).toEqual([
      [null, ["overview", "inbox", "communications"]],
      ["listings", ["companyListings", "projects", "feeds"]],
      ["deals", ["leads", "deals", "viewings", "rentals", "carRentals", "stays", "mediation"]],
      ["company", ["companyProfile", "team", "performance", "hiring", "workspace"]],
      ["account", ["assistant", "security"]],
    ]);
  });
  it("gives agents and members the daily work only", () => {
    expect(keys(BUSINESS, "agent")).toEqual([
      [null, ["overview", "inbox", "communications"]],
      ["listings", ["companyListings"]],
      ["deals", ["leads", "deals", "viewings", "rentals", "carRentals", "stays", "mediation"]],
      ["company", ["team", "performance", "workspace"]],
      ["account", ["security"]],
    ]);
    expect(keys(BUSINESS, "member")[2]).toEqual(["deals", ["deals", "viewings", "rentals", "carRentals", "stays", "mediation"]]);
  });
  it("shows projects only to companies that build or manage homes", () => {
    expect(keys(BUSINESS, "owner", "store")[1]).toEqual(["listings", ["companyListings", "feeds", "marketing"]]);
  });
});

describe("personal menu", () => {
  it("is its own menu, grouped, with no company pages", () => {
    const groups = keys(PERSONAL, null, null);
    expect(groups.map((g) => g[0])).toEqual([null, "buySell", "saved", "jobs", "settings"]);
    const all = groups.flatMap((g) => g[1] as string[]);
    expect(all).not.toContain("team");
    expect(all).toContain("career");
  });
  it("lists every page once in each menu", () => {
    for (const menu of [PERSONAL, BUSINESS]) {
      const all = menu.flatMap((g) => g.items.map((i) => i.key));
      expect(new Set(all).size).toBe(all.length);
    }
  });
});
