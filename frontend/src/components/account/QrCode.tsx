"use client";

import { useMemo } from "react";
import { qrMatrix } from "@/lib/qr";

/** A QR code drawn as one SVG path, black on white with the standard quiet zone, so phones read it in dark mode too. */
export function QrCode({ value, size = 208, label }: { value: string; size?: number; label: string }) {
  const { path, dim } = useMemo(() => {
    const m = qrMatrix(value);
    const quiet = 4;
    let d = "";
    m.forEach((row, y) => row.forEach((dark, x) => { if (dark) d += `M${x + quiet} ${y + quiet}h1v1h-1z`; }));
    return { path: d, dim: m.length + quiet * 2 };
  }, [value]);
  return (
    <svg role="img" aria-label={label} width={size} height={size} viewBox={`0 0 ${dim} ${dim}`} shapeRendering="crispEdges"
         className="rounded-lg ring-1 ring-line">
      <rect width={dim} height={dim} fill="#ffffff" />
      <path d={path} fill="#000000" />
    </svg>
  );
}
