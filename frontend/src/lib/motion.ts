"use client";

import { useEffect, useState } from "react";

export type PresenceState = "open" | "closed";

/**
 * Keep something mounted long enough to animate out.
 *   const { mounted, state } = usePresence(open);
 *   {mounted && <div className="motion-pop" data-state={state}>…</div>}
 * Closing flips data-state to "closed" (exit animation), then unmounts after `exitMs`.
 */
export function usePresence(open: boolean, exitMs = 160): { mounted: boolean; state: PresenceState } {
  const [mounted, setMounted] = useState(open);
  useEffect(() => {
    if (open) {
      setMounted(true);
      return;
    }
    if (!mounted) return;
    const reduce = typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const t = setTimeout(() => setMounted(false), reduce ? 0 : exitMs);
    return () => clearTimeout(t);
  }, [open, mounted, exitMs]);
  return { mounted: open || mounted, state: open ? "open" : "closed" };
}
