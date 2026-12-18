import { describe, expect, it } from "vitest";
import { levelOf, mergeProfile, reasonLines, splitList, toInput, type CareerProfile } from "./career";

describe("career helpers", () => {
  it("bands a score like the server", () => {
    expect([90, 75, 74, 55, 54, 35, 34, 0].map(levelOf)).toEqual(["strong", "strong", "good", "good", "fair", "fair", "low", "low"]);
  });

  it("lists what fits first, then what doesn't", () => {
    const lines = reasonLines({
      skills: ["Python", "SQL"], role: true, experience: "close", years_needed: 5, languages_missing: ["it"],
      place: false, visa: "citizens_only",
    }, (c) => ({ it: "Italian" })[c] ?? c);
    expect(lines.map((l) => l.key)).toEqual(["skills", "role", "experienceClose", "languagesMissing", "placeOff", "visaCitizens"]);
    expect(lines[0]?.values).toEqual({ list: "Python, SQL" });
    expect(lines[3]?.values).toEqual({ list: "Italian" });
    expect(lines[5]?.tone).toBe("bad");
  });

  it("says nothing about a part the job or the person left out", () => {
    expect(reasonLines({})).toEqual([]);
    expect(reasonLines({ remote: true, place: true }).map((l) => l.key)).toEqual(["remote"]);
    expect(reasonLines({ languages_missing: [] }).map((l) => l.key)).toEqual(["languages"]);
  });

  it("tidies a comma list", () => {
    expect(splitList(" Python, SQL ,  python ,, Node.js ")).toEqual(["Python", "SQL", "Node.js"]);
    expect(splitList("")).toEqual([]);
  });

  it("keeps what was typed over what the CV read", () => {
    expect(mergeProfile({ full_name: "From CV", headline: "Dev", skills: ["A"] }, { full_name: "Typed", headline: "", skills: [] }))
      .toEqual({ full_name: "Typed", headline: "Dev", skills: ["A"] });
  });

  it("sends the saved profile back whole", () => {
    const c: CareerProfile = {
      profile: { full_name: "Ana" }, cv_asset_id: "cv", cv_name: "cv.pdf", target_roles: ["Dev"],
      locations: [{ id: "l1", name: "Tirana" }], work_modes: ["remote"], employment_types: ["full_time"], needs_visa: true,
      updated_at: "2026-12-18T10:00:00Z",
    };
    expect(toInput(c)).toEqual({
      profile: { full_name: "Ana" }, cv_asset_id: "cv", cv_name: "cv.pdf", target_roles: ["Dev"], location_ids: ["l1"],
      work_modes: ["remote"], employment_types: ["full_time"], needs_visa: true,
    });
  });
});
