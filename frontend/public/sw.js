/* VENDII service worker: push notifications only (no offline caching, so pages are always fresh). */
const STRINGS_URL = "/push-strings.json";
let strings = null;

async function loadStrings() {
  if (strings) return strings;
  try {
    const r = await fetch(STRINGS_URL, { cache: "no-cache" });
    strings = await r.json();
  } catch {
    strings = {};
  }
  return strings;
}

// Enough ICU for notification texts: {name}, and plural/select choosing "other" (# = the number).
function format(template, params) {
  const p = params || {};
  let s = template.replace(/\{(\w+),\s*(?:plural|select),[^]*?other\s*\{([^{}]*)\}\s*\}/g,
    (_, key, other) => other.replace(/#/g, p[key] != null ? String(p[key]) : ""));
  s = s.replace(/\{(\w+)\}/g, (_, key) => (p[key] != null ? String(p[key]) : ""));
  return s.trim();
}

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));

self.addEventListener("push", (event) => {
  event.waitUntil((async () => {
    let data = {};
    try { data = event.data ? event.data.json() : {}; } catch { data = {}; }
    const all = await loadStrings();
    const locale = data.locale && all[data.locale] ? data.locale : "en";
    const table = all[locale] || {};
    const key = String(data.title_key || "").replace(/^notify\./, "");
    const body = format(table[key] || table._generic || "", data.params);
    const link = data.link ? `/${locale}${data.link.startsWith("/") ? data.link : `/${data.link}`}` : `/${locale}`;
    await self.registration.showNotification("VENDII", {
      body,
      icon: "/icon-192.png",
      badge: "/icon-192.png",
      tag: data.id || undefined,
      lang: locale,
      dir: locale === "ar" ? "rtl" : "ltr",
      data: { link },
    });
  })());
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const link = (event.notification.data && event.notification.data.link) || "/";
  event.waitUntil((async () => {
    const wins = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    for (const w of wins) {
      if (new URL(w.url).origin === self.location.origin && "focus" in w) {
        await w.navigate(link).catch(() => undefined);
        return w.focus();
      }
    }
    return self.clients.openWindow(link);
  })());
});
