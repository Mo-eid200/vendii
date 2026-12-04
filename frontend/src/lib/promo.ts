import type { ListingCard, Tone } from "./types";

/** Halo listings take two columns in grids and a wider slot in rails. Plain module so server components can call it. */
export function cardSpan(item: Pick<ListingCard, "promo">): string {
  return item.promo?.tier?.key === "halo" ? "sm:col-span-2" : "";
}

/** Gradient class for a level or add-on tag (see .tone-* in globals.css). Same in every theme. */
export const TONE_BG: Record<Tone, string> = {
  blue: "tone-blue", orange: "tone-orange", red: "tone-red", halo: "tone-halo",
  ink: "tone-ink", signal: "tone-signal", violet: "tone-violet", teal: "tone-teal", rose: "tone-rose",
};

/** Text colour that reads on each tone. */
export function onTone(tone: Tone): string {
  return tone === "signal" ? "text-[#1a1d24]" : "text-white";
}

