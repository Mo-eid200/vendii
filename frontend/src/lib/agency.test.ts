import { describe, expect, it } from "vitest";
import { errorCode, feedHealth, isManager, isSeller, leadHref } from "./agency";

const run = (status: "running" | "ok" | "partial" | "failed") => ({
  status, started_at: "", finished_at: null, items: 0, created: 0, updated: 0, unchanged: 0, removed: 0, failed: 0, error: null,
});

describe("roles", () => {
  it("matches the server's manager and seller lists", () => {
    expect(["owner", "admin", "manager"].every(isManager)).toBe(true);
    expect(isManager("agent")).toBe(false);
    expect(isSeller("agent")).toBe(true);
    expect(isSeller("member")).toBe(false);
    expect(isSeller(null)).toBe(false);
  });
});

describe("feedHealth", () => {
  it("puts a pause or a failure first, then waiting, then problems", () => {
    expect(feedHealth({ status: "paused", last_run: run("failed"), problems: 0 })).toBe("paused");
    expect(feedHealth({ status: "failing", last_run: run("ok"), problems: 0 })).toBe("failing");
    expect(feedHealth({ status: "active", last_run: run("failed"), problems: 0 })).toBe("failing");
    expect(feedHealth({ status: "active", last_run: null, problems: 0 })).toBe("waiting");
    expect(feedHealth({ status: "active", last_run: run("partial"), problems: 0 })).toBe("warn");
    expect(feedHealth({ status: "active", last_run: run("ok"), problems: 2 })).toBe("warn");
    expect(feedHealth({ status: "active", last_run: run("ok"), problems: 0 })).toBe("ok");
  });
});

describe("errorCode", () => {
  it("reads the code in front of a stored error line and nothing else", () => {
    expect(errorCode("import_unreachable: the site did not answer")).toBe("import_unreachable");
    expect(errorCode("Something: else")).toBeNull();
    expect(errorCode(null)).toBeNull();
  });
});

describe("leadHref", () => {
  it("opens the chat for a message and the calendar for a viewing", () => {
    expect(leadHref({ source: "conversation", source_id: "c1" })).toBe("/inbox?c=c1");
    expect(leadHref({ source: "viewing", source_id: "v1" })).toBe("/account/viewings");
  });
});
