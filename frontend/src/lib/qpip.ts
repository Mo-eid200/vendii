/** Loads Q-pip's embed SDK (once per host) for the team workspace and the support chat. */

export interface QpipHandle {
  open(conversationId: string): void;
  setTheme(theme: string): void;
  setLanguage(lang: string): void;
  logout(): void;
  destroy(): void;
}
export interface QpipWidget { open(): void; close(): void; setLanguage(lang: string): void; setTheme(theme: string): void }
interface QpipSDK {
  mount(target: Element, opts: Record<string, unknown>): QpipHandle;
  widget(opts: Record<string, unknown>): QpipWidget;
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
