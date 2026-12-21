import { afterEach, describe, expect, it, vi } from "vitest";
import { dockLive, OPEN_CHAT_EVENT, openChat, type OpenChatDetail } from "./qpip";

type W = { __vendiiDock?: boolean; dispatchEvent: (e: Event) => boolean };

describe("opening a chat in the messages bar", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("says no when the bar is not on the page, so the caller uses the page instead", () => {
    vi.stubGlobal("window", { dispatchEvent: vi.fn() } as W);
    expect(dockLive()).toBe(false);
    expect(openChat({ space: "vendii", conversationId: "c_1" })).toBe(false);
  });

  it("hands the bar the chat and the ready first line", () => {
    const seen: OpenChatDetail[] = [];
    const w: W = { __vendiiDock: true, dispatchEvent: (e: Event) => { if (e.type === OPEN_CHAT_EVENT) seen.push((e as CustomEvent<OpenChatDetail>).detail); return true; } };
    vi.stubGlobal("window", w);
    expect(dockLive()).toBe(true);
    expect(openChat({ space: "vendii", conversationId: "c_1", draft: "Hi! Is it still available?" })).toBe(true);
    expect(seen).toEqual([{ space: "vendii", conversationId: "c_1", draft: "Hi! Is it still available?" }]);
  });
});
