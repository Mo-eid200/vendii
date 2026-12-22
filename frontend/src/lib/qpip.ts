/** Loads Q-pip's embed SDK (once per host) for the team workspace, the support chat and the messages dock. */

export interface QpipHandle {
  open(conversationId: string): void;
  setTheme(theme: string): void;
  setLanguage(lang: string): void;
  logout(): void;
  destroy(): void;
}
export type DockStatus = "auto" | "away" | "busy" | "invisible";
export interface QpipWidget { open(): void; close(): void; setLanguage(lang: string): void; setTheme(theme: string): void }
/** The floating messages bar (like LinkedIn's): VENDII's own space first, then each business team space. */
export interface QpipDock {
  /** `draft` goes in the composer only when it is empty (Q-pip 4.5.3+; older servers ignore it). */
  open(spaceId: string, conversationId: string, opts?: { draft?: string }): void;
  openSupport(team?: string): void;
  toggle(open?: boolean): void;
  setTheme(theme: string): void;
  /** Older Q-pip servers have no skins or status sync yet; the dock simply keeps its look then. */
  setSkin?(skin: string): void;
  setStatus?(status: DockStatus): void;
  /** The chime for new messages (Q-pip 4.6.1+): follows the person's Sounds setting. */
  setSound?(on: boolean): void;
  /** VENDII's own rows in the bar's gear (Q-pip 4.8.0+). */
  setSettings?(rows: DockSettingsRow[]): void;
  setLanguage(lang: string): void;
  logout(): void;
  destroy(): void;
}
/** A row of ours in the bar's gear; with `url`, a page of ours that opens inside the bar (Q-pip 4.9.0+). */
export interface DockSettingsRow { id: string; label: string; hint?: string; icon?: string; url?: string }
export interface QpipDockSpace {
  id: string; tenantId: string; label?: string; scope?: string;
  /** The company the person is acting for, so the bar shows it instead of the person (Q-pip 4.7.1+). */
  as?: { name: string; avatar?: string | null };
  getSsoToken: () => Promise<string>;
}
interface QpipSDK {
  mount(target: Element, opts: Record<string, unknown>): QpipHandle;
  widget(opts: Record<string, unknown>): QpipWidget;
  dock?(opts: {
    spaces: QpipDockSpace[]; title?: string; position?: "left" | "right"; theme?: string; skin?: string; sound?: boolean; lang?: string;
    onUnread?: (n: number) => void; onStatus?: (status: DockStatus) => void; onNavigate?: (t: { url: string; context?: { type: string; ref: string } }) => void;
    onReady?: (e: unknown) => void;
    /** The gear (Q-pip 4.8.0+): sound and look picked in the bar, and VENDII's own rows pressed there. */
    settings?: DockSettingsRow[]; onSound?: (on: boolean) => void; onSkin?: (skin: string) => void; onSettings?: (row: { id: string }) => void;
    /** Mark as sold in a listing chat (Q-pip 4.9.0+): the bar shows the button only when this is given. */
    onDealAction?: (a: { space: string; conversationId: string; action: "sold"; side: "buyer" | "seller" | string }) => void;
  }): QpipDock;
}

/** Where a listing chat or a message lives, so any page can open it in the dock (or on /messages). */
export const OPEN_CHAT_EVENT = "vendii:open-chat";
export interface OpenChatDetail { space: string; conversationId: string; draft?: string }
/** True when the messages bar is on this page, so a chat can open in it rather than on another page. */
export function dockLive(): boolean {
  return typeof window !== "undefined" && Boolean((window as unknown as { __vendiiDock?: boolean }).__vendiiDock);
}
/** The bar loads after the page: wait a moment for it instead of sending the person to another page. */
export async function whenDockLive(timeoutMs = 4000): Promise<boolean> {
  const until = Date.now() + timeoutMs;
  while (!dockLive() && Date.now() < until) await new Promise((r) => setTimeout(r, 150));
  return dockLive();
}

/** A notification's link to a hub chat ("/messages?c=…") opens in the bar when it is there. */
export function openChatFromLink(link: string | null | undefined): boolean {
  const m = link ? /^\/messages\?c=([A-Za-z0-9_-]+)$/.exec(link) : null;
  return Boolean(m?.[1] && openChat({ space: "vendii", conversationId: m[1] }));
}

/** Messages from a VENDII page shown inside the bar (its gear) to the page around the bar. */
export const EMBED_WIRE = "vendii-embed";

/** True when this page is shown inside the messages bar (framed by it), not as a page of its own. */
export function insideBar(): boolean {
  try { return typeof window !== "undefined" && window.top !== window; } catch { return true; }
}

export function openChat(detail: OpenChatDetail): boolean {
  if (dockLive()) {
    window.dispatchEvent(new CustomEvent<OpenChatDetail>(OPEN_CHAT_EVENT, { detail }));
    return true;
  }
  // A page inside the bar: the page around the bar opens the chat in it.
  if (insideBar() && window.top) {
    window.top.postMessage({ source: EMBED_WIRE, type: "open-chat", ...detail }, window.location.origin);
    return true;
  }
  return false;
}

const loading = new Map<string, Promise<QpipSDK>>();

export function loadQpip(base: string): Promise<QpipSDK> {
  const src = `${base.replace(/\/$/, "")}/embed.js`;
  const known = loading.get(src);
  if (known) return known;
  const p = new Promise<QpipSDK>((resolve, reject) => {
    const w = window as unknown as { Qpip?: QpipSDK };
    if (w.Qpip) return resolve(w.Qpip);
    const s = document.createElement("script");
    s.src = src;
    s.async = true;
    s.onload = () => (w.Qpip ? resolve(w.Qpip) : reject(new Error("Q-pip did not load")));
    s.onerror = () => { loading.delete(src); reject(new Error("Q-pip is not reachable")); };
    document.head.appendChild(s);
  });
  loading.set(src, p);
  return p;
}

/** VENDII theme → the closest Q-pip theme, so the embedded app does not flash another palette. */
export function qpipTheme(): string {
  const t = typeof document !== "undefined" ? document.documentElement.dataset.theme : undefined;
  if (t === "daylight" || t === "mist") return "ocean";
  if (t === "dusk") return "dusk";
  if (t === "system" && typeof matchMedia !== "undefined" && !matchMedia("(prefers-color-scheme: dark)").matches) return "ocean";
  return "midnight";
}
