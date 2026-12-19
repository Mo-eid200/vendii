"use client";

import { useMemo } from "react";
import { qrFits, qrMatrix } from "@/lib/qr";

const QUIET = 4;
const INK = "#111827";
const EYE = "#2337b8";

/** The three corner squares that scanners lock on to, which are drawn as rounded "eyes" instead of single dots. */
function inEye(x: number, y: number, n: number): boolean {
  return (x < 7 && y < 7) || (x >= n - 7 && y < 7) || (x < 7 && y >= n - 7);
}

/** Where the logo sits, in modules: a centred square about a quarter of the code wide, kept odd so it stays centred. */
export function logoBox(n: number): { start: number; size: number } {
  let size = Math.round(n * 0.24);
  if (size % 2 === 0) size += 1;
  return { start: (n - size) / 2, size };
}

/**
 * A VENDII-styled QR code, drawn here in the browser so the secret inside never leaves the page: rounded dots,
 * rounded corner eyes in VENDII blue, the VENDII mark in the middle, on a white card that phones read in dark mode
 * too. The mark is only added when the text fits at the highest error correction (H), which still reads with about
 * a third of the code covered; a longer text gets a plain code at level M.
 */
export function QrCode({ value, size = 240, label }: { value: string; size?: number; label: string }) {
  const art = useMemo(() => {
    const withLogo = qrFits(value, "H");
    const m = qrMatrix(value, withLogo ? "H" : "M");
    const n = m.length;
    const box = withLogo ? logoBox(n) : null;
    const covered = (x: number, y: number) => box !== null
      && x >= box.start - 1 && x < box.start + box.size + 1 && y >= box.start - 1 && y < box.start + box.size + 1;
    let dots = "";
    m.forEach((row, y) => row.forEach((dark, x) => {
      if (!dark || inEye(x, y, n) || covered(x, y)) return;
      const cx = x + QUIET + 0.5, cy = y + QUIET + 0.5, r = 0.46;
      dots += `M${cx - r} ${cy}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0z`;
    }));
    return { n, dim: n + QUIET * 2, dots, box };
  }, [value]);

  const eyes: [number, number][] = [[0, 0], [art.n - 7, 0], [0, art.n - 7]];
  // At least 4 screen pixels per square, so a long email (a bigger code) still scans from a laptop screen.
  const px = Math.max(size, art.dim * 4);
  return (
    <svg role="img" aria-label={label} width={px} height={px} viewBox={`0 0 ${art.dim} ${art.dim}`}
         className="shrink-0 rounded-2xl shadow-[var(--shadow-card)] ring-1 ring-line">
      <rect width={art.dim} height={art.dim} rx={3} fill="#ffffff" />
      <path d={art.dots} fill={INK} />
      {eyes.map(([x, y]) => (
        <g key={`${x}-${y}`} transform={`translate(${x + QUIET} ${y + QUIET})`}>
          <rect x={0.5} y={0.5} width={6} height={6} fill="none" stroke={EYE} strokeWidth={1} />
          <rect x={2} y={2} width={3} height={3} rx={0.9} fill={EYE} />
        </g>
      ))}
      {art.box && (
        <g transform={`translate(${art.box.start + QUIET} ${art.box.start + QUIET})`}>
          <rect x={-0.5} y={-0.5} width={art.box.size + 1} height={art.box.size + 1} rx={2.2} fill="#ffffff" />
          {/* The mark is the left part of the logo image; this crops it and fits it in the middle of the box. */}
          <svg x={0.6} y={0.6} width={art.box.size - 1.2} height={art.box.size - 1.2} viewBox="0 0 223 160"
               preserveAspectRatio="xMidYMid meet">
            <image href="/brand/vendii-logo-mark.png" width={461} height={160} />
          </svg>
        </g>
      )}
    </svg>
  );
}
