import { describe, expect, it } from "vitest";
import {
  bookmarkletCode, CAPTURE, CLIPBOARD_MARK, MAX_CAPTURE_CHARS, readCapture, readClipboardCapture, savedPageUrl, slimPage,
} from "./importCapture";

const PAGE = "<html><head><title>Ad</title></head><body>" + "x".repeat(300) + "</body></html>";

describe("the VENDII button", () => {
  it("is a valid bookmarklet bound to this site and language", () => {
    const code = bookmarkletCode("https://vendii.net", "sq");
    expect(code.startsWith("javascript:")).toBe(true);
    const src = decodeURIComponent(code.slice("javascript:".length));
    expect(() => new Function(src)).not.toThrow();
    expect(src).toContain('"https://vendii.net"');
    expect(src).toContain('"/sq/sell?import=capture"');
    expect(src).toContain("e.origin!==V||e.source!==w");   // only VENDII's own window is answered
    expect(src).toContain('credentials:"omit"');           // photos are fetched without the site's cookies
    expect(src).not.toMatch(/\n/);
    expect(src).toContain("/ld\\+json/i");                 // structured data stays in the copy
    expect(src).toContain("/^image\\//");                  // only images are handed back
  });
});

describe("reading what the button sends", () => {
  it("takes a well-formed capture", () => {
    expect(readCapture({ type: CAPTURE, url: "https://www.merrjep.al/njoftim/a/1", html: PAGE }))
      .toEqual({ url: "https://www.merrjep.al/njoftim/a/1", html: PAGE });
  });
  it("refuses anything else", () => {
    expect(readCapture(null)).toBeNull();
    expect(readCapture({ type: "other", url: "https://a.al/1", html: PAGE })).toBeNull();
    expect(readCapture({ type: CAPTURE, url: "javascript:alert(1)", html: PAGE })).toBeNull();
    expect(readCapture({ type: CAPTURE, url: "https://a.al/1", html: "tiny" })).toBeNull();
    expect(readCapture({ type: CAPTURE, url: "https://a.al/1", html: "y".repeat(MAX_CAPTURE_CHARS + 50) })!.html.length)
      .toBe(MAX_CAPTURE_CHARS);
  });
  it("reads the copy left on the clipboard", () => {
    expect(readClipboardCapture(`${CLIPBOARD_MARK}\nhttps://www.merrjep.al/njoftim/a/1\n${PAGE}`)?.url)
      .toBe("https://www.merrjep.al/njoftim/a/1");
    expect(readClipboardCapture("just some text")).toBeNull();
  });
});

describe("a saved page", () => {
  it("finds where it came from", () => {
    expect(savedPageUrl('<link rel="canonical" href="https://www.merrjep.al/njoftim/a/1">')).toBe("https://www.merrjep.al/njoftim/a/1");
    expect(savedPageUrl('<meta property="og:url" content="https://x.al/ad/9">')).toBe("https://x.al/ad/9");
    expect(savedPageUrl("<!-- saved from url=(0035)https://www.merrjep.al/njoftim/a/1 -->")).toBe("https://www.merrjep.al/njoftim/a/1");
    expect(savedPageUrl("<html></html>")).toBeNull();
  });
  it("drops scripts and styles but keeps structured data", () => {
    const out = slimPage('<script>evil()</script><script type="application/ld+json">{"a":1}</script><style>p{}</style><p>ad</p>');
    expect(out).not.toContain("evil");
    expect(out).toContain("ld+json");
    expect(out).not.toContain("<style");
  });
});
