import { describe, expect, it } from "vitest";
import { fitLines, hiresAbroad, neighbours, stageCount, type HiringJob } from "./hiring";

describe("hiring helpers", () => {
  it("knows when a job is open to people who need a visa", () => {
    expect(hiresAbroad(["visa_sponsorship"])).toBe(true);
    expect(hiresAbroad(["work_permit_support"])).toBe(true);
    expect(hiresAbroad(["citizens_only"])).toBe(false);
    expect(hiresAbroad([])).toBe(false);
  });

  it("moves one stage at a time on the board", () => {
    expect(neighbours("applied")).toEqual({ prev: null, next: "shortlisted" });
    expect(neighbours("interview")).toEqual({ prev: "shortlisted", next: "offer" });
    expect(neighbours("hired")).toEqual({ prev: "offer", next: null });
    expect(neighbours("rejected")).toEqual({ prev: null, next: null });
  });

  it("explains the fit, good news first", () => {
    const lines = fitLines({
      fit: { skills: ["Python"], role: true, experience: "close", years_needed: 5, languages_missing: ["it"] },
      matches: 1, mismatches: 1, must_missed: ["licence"],
    }, (c) => (c === "it" ? "Italian" : c));
    expect(lines.map((l) => l.key)).toEqual(["whyRole", "whySkills", "whyMust", "whyExpClose", "whyLangMissing", "whyScreening"]);
    expect(lines.find((l) => l.key === "whyLangMissing")?.values).toEqual({ list: "Italian" });
    expect(lines.find((l) => l.key === "whyMust")?.tone).toBe("bad");
  });

  it("says nothing it doesn't know", () => {
    expect(fitLines({ fit: null, matches: 0, mismatches: 0, must_missed: [] }, (c) => c)).toEqual([]);
    expect(fitLines({ fit: { skills: [] }, matches: 2, mismatches: 0, must_missed: [] }, (c) => c).map((l) => [l.key, l.tone]))
      .toEqual([["whyScreening", "good"], ["whyNoSkills", "warn"]]);
  });

  it("counts the applied stage from the new column", () => {
    const job = { new: 3, shortlisted: 1, interview: 0, offer: 0, hired: 2 } as unknown as HiringJob;
    expect(stageCount(job, "applied")).toBe(3);
    expect(stageCount(job, "hired")).toBe(2);
  });
});
