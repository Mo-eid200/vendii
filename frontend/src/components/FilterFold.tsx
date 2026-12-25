"use client";

import { ChevronDown, SlidersHorizontal } from "lucide-react";
import { useState } from "react";

/**
 * Filters that stay out of the way on a phone. Below 1024px a single bar shows how many filters are on and opens the
 * panel on a tap, so the results come straight after the search box; from 1024px the panel is always shown in the
 * side column. The panel is rendered once, so what someone typed in it survives opening and closing.
 */
export function FilterFold({ label, active = 0, children }: { label: string; active?: number; children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open}
              className="panel flex w-full items-center gap-2.5 px-4 py-3.5 text-start font-semibold lg:hidden">
        <SlidersHorizontal size={18} aria-hidden />
        <span className="me-auto">{label}</span>
        {active > 0 && (
          <span className="grid h-6 min-w-6 place-items-center rounded-full bg-ink px-1.5 text-xs font-bold text-on-ink tabular">{active}</span>
        )}
        <ChevronDown size={18} aria-hidden className={`transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      <div className={`${open ? "mt-3 block" : "hidden"} lg:mt-0 lg:block`}>{children}</div>
    </>
  );
}
