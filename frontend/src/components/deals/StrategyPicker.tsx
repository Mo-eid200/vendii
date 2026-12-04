"use client";

import { useTranslations } from "next-intl";
import type { Strategy } from "@/lib/types";

/** Firm / Balanced / Flexible, with a tiny curve that shows how fast the agent gives ground. */
export function StrategyPicker({ value, onChange }: { value: Strategy; onChange(s: Strategy): void }) {
  const t = useTranslations("deals");
  const CURVE: Record<Strategy, string> = {
    firm: "M2 4 C 22 4, 30 6, 38 22",
    balanced: "M2 4 L 38 22",
    flexible: "M2 4 C 8 18, 18 21, 38 22",
  };
  return (
    <div role="radiogroup" aria-label={t("strategy")} className="grid grid-cols-3 gap-2">
      {(["firm", "balanced", "flexible"] as const).map((k) => (
        <button key={k} type="button" role="radio" aria-checked={value === k} onClick={() => onChange(k)}
                className={`rounded-[var(--radius-control)] border-2 p-3 text-start transition ${value === k ? "border-cobalt bg-cobalt-tint" : "border-line hover:border-line-strong"}`}>
          <svg viewBox="0 0 40 26" className="mb-1.5 h-6 w-10 text-cobalt" aria-hidden>
            <path d={CURVE[k]} fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" />
          </svg>
          <span className="block text-sm font-semibold">{t(`strategyName.${k}`)}</span>
          <span className="block text-xs text-ink-soft">{t(`strategyHint.${k}`)}</span>
        </button>
      ))}
    </div>
  );
}
