// Copies the "notify" texts of every language into public/push-strings.json, so the service worker can
// word a push notification in the reader's language without loading the app. Runs before every build.
import { readFileSync, writeFileSync } from "node:fs";

const out = {};
for (const locale of ["en", "sq", "it", "ar"]) {
  const m = JSON.parse(readFileSync(new URL(`../messages/${locale}.json`, import.meta.url), "utf8"));
  const flat = {};
  const walk = (obj, prefix) => {
    for (const [k, v] of Object.entries(obj)) {
      if (typeof v === "string") flat[prefix + k] = v;
      else if (v && typeof v === "object") walk(v, `${prefix}${k}.`);
    }
  };
  walk(m.notify ?? {}, "");
  flat._generic = m.header?.notificationGeneric ?? "You have a new notification";
  out[locale] = flat;
}
writeFileSync(new URL("../public/push-strings.json", import.meta.url), JSON.stringify(out));
console.log("push-strings.json written");
