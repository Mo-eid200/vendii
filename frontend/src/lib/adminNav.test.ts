import { describe, expect, it } from "vitest";
import type { DataSection } from "./adminNav";
import { filterSections, groupSections, normalize, sectionOfPath } from "./adminNav";

const res = (key: string, en: string, ar: string) => ({ key, title: { en, ar, sq: en, it: en } }) as unknown as DataSection["resources"][number];
const sec = (key: string, en: string, ar: string, resources: DataSection["resources"]): DataSection =>
  ({ key, title: { en, ar, sq: en, it: en }, resources });

const SECTIONS: DataSection[] = [
  sec("team", "Team & permissions", "الفريق والصلاحيات", [res("staff_members", "Staff members", "أعضاء الفريق"), res("audit_log", "Audit log", "سجل التدقيق")]),
  sec("people", "People & accounts", "الناس والحسابات", [res("users", "Users", "المستخدمون"), res("accounts", "Accounts", "الحسابات")]),
  sec("promotion", "Promotion & marketing", "الترويج والتسويق", [res("ad_orders", "Promotion orders", "طلبات الترويج")]),
  sec("brand_new", "Brand new", "جديد", [res("thing", "Thing", "حاجة")]),
];

describe("groupSections", () => {
  it("puts sections in their menu group, in the menu's order", () => {
    const g = groupSections(SECTIONS);
    expect(g.map((x) => x.key)).toEqual(["daily", "money", "setup"]);
    expect(g[0]!.sections.map((s) => s.key)).toEqual(["people"]);
    expect(g[1]!.sections.map((s) => s.key)).toEqual(["promotion"]);
  });
  it("never hides a section the menu doesn't know yet", () => {
    expect(groupSections(SECTIONS).at(-1)!.sections.map((s) => s.key)).toEqual(["team", "brand_new"]);
  });
  it("drops groups with nothing this staff member can read", () => {
    expect(groupSections([SECTIONS[0]!]).map((x) => x.key)).toEqual(["setup"]);
  });
});

describe("filterSections", () => {
  it("returns everything for an empty search", () => {
    expect(filterSections(SECTIONS, "  ", "ar")).toBe(SECTIONS);
  });
  it("matches table names in the reader's language, ignoring hamza and taa marbuta", () => {
    const out = filterSections(SECTIONS, "اعضاء", "ar");
    expect(out.map((s) => s.key)).toEqual(["team"]);
    expect(out[0]!.resources.map((r) => r.key)).toEqual(["staff_members"]);
  });
  it("matches English names and table keys too", () => {
    expect(filterSections(SECTIONS, "audit", "ar")[0]!.resources.map((r) => r.key)).toEqual(["audit_log"]);
    expect(filterSections(SECTIONS, "ad orders", "sq")[0]!.resources.map((r) => r.key)).toEqual(["ad_orders"]);
  });
  it("keeps every table of a section whose own name matches", () => {
    const out = filterSections(SECTIONS, "الناس", "ar");
    expect(out[0]!.resources).toHaveLength(2);
  });
  it("drops sections with no match", () => {
    expect(filterSections(SECTIONS, "zzz", "en")).toEqual([]);
  });
});

describe("normalize", () => {
  it("folds accents and Arabic letter forms", () => {
    expect(normalize("Përdoruesit")).toBe("perdoruesit");
    expect(normalize("إعلانات")).toBe("اعلانات");
    expect(normalize("الصفقةُ")).toBe("الصفقه");
  });
});

describe("sectionOfPath", () => {
  it("finds the section of the table on screen", () => {
    expect(sectionOfPath(SECTIONS, "/admin/r/audit_log")).toBe("team");
    expect(sectionOfPath(SECTIONS, "/admin/moderation")).toBeNull();
  });
});
