import { ChevronsUp, Gem, Sparkles, Star } from "lucide-react";
import type { ReactNode } from "react";
import { onTone, TONE_BG } from "@/lib/promo";
import type { Tone } from "@/lib/types";

const TIER_ICON: Record<string, ReactNode> = {
  featured: <Star size={11} strokeWidth={2.6} fill="currentColor" />,
  premium: <Gem size={11} strokeWidth={2.6} />,
  top: <ChevronsUp size={13} strokeWidth={2.8} />,
  halo: <Sparkles size={11} strokeWidth={2.6} />,
};

/** Level pill: frosted glass with a gradient icon chip. Sits on photos and on any surface. */
export function TierPill({ tierKey, tone, label, size = "sm" }: { tierKey: string; tone: Tone; label: string; size?: "sm" | "md" }) {
  const chip = size === "md" ? "h-6 w-6" : "h-5 w-5";
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full bg-[#0b0d12]/60 py-1 ps-1 pe-3 font-bold text-white ring-1 ring-white/15 backdrop-blur-md ${size === "md" ? "text-sm" : "text-xs"}`}>
      <span className={`inline-flex ${chip} items-center justify-center rounded-full tone-glow ${TONE_BG[tone]} ${onTone(tone)}`}>
        {TIER_ICON[tierKey] ?? <Star size={11} />}
      </span>
      {tierKey === "halo" ? <span className="halo-text-on-dark">{label}</span> : label}
    </span>
  );
}

/** Add-on tag: a short gradient label with a soft glow in its own colour. */
export function RibbonTag({ tone, label }: { tone: Tone; label: string }) {
  return (
    <span className={`inline-flex items-center rounded-full px-2.5 py-1 text-[11.5px] font-bold leading-none tone-glow ${TONE_BG[tone]} ${onTone(tone)}`}>
      {label}
    </span>
  );
}

/** Thin light-rail along the top edge of a promoted card. */
export function ToneRail({ tone }: { tone: Tone }) {
  return <span aria-hidden className={`pointer-events-none absolute inset-x-0 top-0 z-10 h-[3px] ${TONE_BG[tone]}`} />;
}
