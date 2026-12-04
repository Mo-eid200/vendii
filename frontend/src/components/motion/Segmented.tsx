"use client";

import type { ReactNode } from "react";

/**
 * A row of options with a pill that slides to the chosen one. Works in Arabic (the pill moves the other way).
 * Equal-width segments keep the motion a single transform.
 */
export function Segmented<T extends string>({ value, options, onChange, label, size = "md" }: {
  value: T; options: readonly { value: T; label: ReactNode }[]; onChange(v: T): void; label?: string; size?: "sm" | "md";
}) {
  const i = Math.max(0, options.findIndex((o) => o.value === value));
  const h = size === "sm" ? "h-9" : "h-10";
  return (
    <div role="radiogroup" aria-label={label}
         className="relative grid rounded-[var(--radius-control)] bg-canvas p-1 text-sm font-semibold ring-1 ring-line"
         style={{ gridTemplateColumns: `repeat(${options.length}, minmax(0, 1fr))` }}>
      <span aria-hidden className={`absolute top-1 bottom-1 start-1 rounded-[11px] bg-surface shadow-[var(--shadow-card)] ring-1 ring-line transition-transform duration-[var(--d-slow)] ease-[var(--ease-spring)] rtl:[--seg-dir:-1]`}
            style={{ width: `calc((100% - 0.5rem) / ${options.length})`, transform: `translateX(calc(${i} * 100% * var(--seg-dir, 1)))` }} />
      {options.map((o) => (
        <button key={o.value} type="button" role="radio" aria-checked={o.value === value} onClick={() => onChange(o.value)}
                className={`relative z-10 ${h} rounded-[11px] px-4 transition-colors duration-[var(--d-base)] ${o.value === value ? "text-ink" : "text-ink-soft hover:text-ink"}`}>
          {o.label}
        </button>
      ))}
    </div>
  );
}
