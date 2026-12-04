"use client";

import { useEffect, useState } from "react";

/** Live hh:mm:ss (or "2d 05:10:44") until an ISO time; ticks once a second, stops at zero. */
export function Countdown({ until, className = "" }: { until: string; className?: string }) {
  const end = new Date(until).getTime();
  const [now, setNow] = useState<number | null>(null);
  useEffect(() => {
    setNow(Date.now());
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  if (now === null) return <span className={`tabular ${className}`}>--:--:--</span>;
  let s = Math.max(0, Math.floor((end - now) / 1000));
  const d = Math.floor(s / 86400);
  s -= d * 86400;
  const hh = String(Math.floor(s / 3600)).padStart(2, "0");
  const mm = String(Math.floor((s % 3600) / 60)).padStart(2, "0");
  const ss = String(s % 60).padStart(2, "0");
  return <span className={`tabular ${className}`} dir="ltr">{d > 0 ? `${d}d ` : ""}{hh}:{mm}:{ss}</span>;
}
