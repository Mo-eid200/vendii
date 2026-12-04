"use client";

import { usePathname, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";

/**
 * A thin bar at the top that starts the moment a link is pressed and finishes when the new page is on screen,
 * so every click gets an answer within one frame even while the server is still working.
 */
export function NavProgress() {
  const pathname = usePathname();
  const search = useSearchParams();
  const [p, setP] = useState(0);          // 0 = hidden, 0..1 = progress
  const [done, setDone] = useState(false);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);
  const started = useRef(false);

  useEffect(() => {
    function start() {
      if (started.current) return;
      started.current = true;
      setDone(false);
      setP(0.12);
      timer.current = setInterval(() => setP((v) => (v < 0.9 ? v + (0.9 - v) * 0.12 : v)), 180);
    }
    function onClick(e: MouseEvent) {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      const a = (e.target as Element | null)?.closest?.("a");
      if (!a || a.target === "_blank" || a.hasAttribute("download")) return;
      const href = a.getAttribute("href");
      if (!href || href.startsWith("#") || href.startsWith("mailto:") || href.startsWith("tel:")) return;
      const url = new URL(a.href, location.href);
      if (url.origin !== location.origin) return;
      if (url.pathname === location.pathname && url.search === location.search) return;
      start();
    }
    document.addEventListener("click", onClick, true);
    window.addEventListener("vendii:navigate", start);
    return () => {
      document.removeEventListener("click", onClick, true);
      window.removeEventListener("vendii:navigate", start);
    };
  }, []);

  useEffect(() => {
    if (!started.current) return;
    started.current = false;
    if (timer.current) clearInterval(timer.current);
    setP(1);
    setDone(true);
    const t = setTimeout(() => { setP(0); setDone(false); }, 380);
    return () => clearTimeout(t);
  }, [pathname, search]);

  if (p === 0) return null;
  return <div aria-hidden className="nav-progress" style={{ transform: `scaleX(${p})`, opacity: done ? 0 : 1 }} />;
}
