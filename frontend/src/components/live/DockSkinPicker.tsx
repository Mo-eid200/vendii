"use client";

import { Check } from "lucide-react";
import { useTranslations } from "next-intl";

export const DOCK_SKINS = ["neon", "aurora", "sunset", "ocean", "glass"] as const;
export type DockSkin = (typeof DOCK_SKINS)[number];

// A small picture of each look of the messages bar (the Q-pip dock skins): the panel, its gradient ring and the
// active tab. Fixed colours on purpose: they show the skin itself, not VENDII's theme.
const SWATCH: Record<DockSkin, { panel: string; ring: string; pill: string; line: string; ink: string }> = {
  neon: { panel: "#0c0f21", ring: "linear-gradient(135deg,#f97316,#ec4899 22%,#8b5cf6 45%,#3b82f6 66%,#22d3ee 84%,#22c55e)",
          pill: "linear-gradient(135deg,#9333ea,#6d28d9 45%,#2563eb)", line: "#ffffff22", ink: "#f4f5ff" },
  aurora: { panel: "#071816", ring: "linear-gradient(135deg,#a3e635,#22c55e 25%,#14b8a6 50%,#22d3ee 72%,#8b5cf6)",
            pill: "linear-gradient(135deg,#047857,#0e7490 50%,#6d28d9)", line: "#ffffff22", ink: "#effcf8" },
  sunset: { panel: "#170b14", ring: "linear-gradient(135deg,#fde047,#f59e0b 20%,#f97316 40%,#ef4444 58%,#ec4899 78%,#a855f7)",
            pill: "linear-gradient(135deg,#c2410c,#be185d 50%,#7e22ce)", line: "#ffffff22", ink: "#fff4f6" },
  ocean: { panel: "#06132a", ring: "linear-gradient(135deg,#67e8f9,#22d3ee 25%,#38bdf8 50%,#3b82f6 75%,#6366f1)",
           pill: "linear-gradient(135deg,#1d4ed8,#0369a1 55%,#0e7490)", line: "#ffffff22", ink: "#f0f7ff" },
  glass: { panel: "#fbfbff", ring: "linear-gradient(135deg,#fb923c,#f472b6 22%,#a78bfa 45%,#60a5fa 66%,#22d3ee 84%,#4ade80)",
           pill: "linear-gradient(135deg,#9333ea,#6d28d9 45%,#2563eb)", line: "#0b10201f", ink: "#0b1020" },
};

/**
 * Pick the look of the messages bar. With `siteDefault`, a first choice follows the site's look (what the owner
 * set), shown as `null`.
 */
export function DockSkinPicker({ value, onChange, siteDefault, disabled }: {
  value: DockSkin | null;
  onChange(v: DockSkin | null): void;
  siteDefault?: DockSkin;
  disabled?: boolean;
}) {
  const t = useTranslations("dockSkins");
  const options: (DockSkin | null)[] = siteDefault ? [null, ...DOCK_SKINS] : [...DOCK_SKINS];
  return (
    <div role="radiogroup" aria-label={t("title")} className="grid grid-cols-2 gap-3 sm:grid-cols-3">
      {options.map((o) => {
        const skin = o ?? siteDefault!;
        const on = value === o;
        const sw = SWATCH[skin];
        return (
          <button key={o ?? "site"} type="button" role="radio" aria-checked={on} disabled={disabled}
                  onClick={() => onChange(o)}
                  className={`group rounded-xl border p-2 text-start transition-colors disabled:opacity-60 ${on ? "border-cobalt ring-2 ring-cobalt/30" : "border-line hover:border-line-strong"}`}>
            <span className="block rounded-[12px] p-[1.5px]" style={{ background: sw.ring }} aria-hidden>
              <span className="flex h-[68px] flex-col gap-1.5 rounded-[10.5px] p-2" style={{ background: sw.panel }}>
                <span className="flex items-center gap-1.5">
                  <span className="h-3 w-3 rounded-full" style={{ background: sw.ring }} />
                  <span className="h-1.5 w-12 rounded-full" style={{ background: sw.ink, opacity: 0.9 }} />
                </span>
                <span className="h-3 rounded-full" style={{ border: `1px solid ${sw.line}` }} />
                <span className="flex gap-1">
                  <span className="h-3 w-10 rounded-full" style={{ background: sw.pill }} />
                  <span className="h-3 w-8 rounded-full" style={{ border: `1px solid ${sw.line}` }} />
                </span>
              </span>
            </span>
            <span className="mt-2 flex items-center gap-1.5 px-0.5 text-sm font-semibold">
              {on && <Check size={14} className="text-cobalt" />}
              <span className="truncate">{o === null ? t("siteDefault", { name: t(skin) }) : t(skin)}</span>
            </span>
          </button>
        );
      })}
    </div>
  );
}
