"use client";

import { useLocale, useTranslations } from "next-intl";
import { useState } from "react";
import { intlLocale } from "@/lib/format";

/**
 * Daily views, one series: cobalt bars with rounded tops on a shared baseline, 2px gaps, faint
 * gridlines, a tooltip per bar and a screen-reader table with the same numbers.
 */
export function ViewsChart({ data, title }: { data: { day: string; views: number }[]; title: string }) {
  const t = useTranslations("account");
  const locale = useLocale();
  const [hover, setHover] = useState<number | null>(null);
  const W = 640;
  const H = 180;
  const pad = { top: 12, bottom: 22, start: 36 };
  const max = Math.max(4, ...data.map((d) => d.views));
  const nice = niceMax(max);
  const plotW = W - pad.start;
  const plotH = H - pad.top - pad.bottom;
  const slot = plotW / Math.max(1, data.length);
  const barW = Math.max(3, slot - 2);
  const fmtDay = (iso: string) => new Date(iso).toLocaleDateString(intlLocale(locale), { day: "numeric", month: "short" });
  const total = data.reduce((s, d) => s + d.views, 0);
  const ticks = [0, nice / 2, nice];

  return (
    <figure className="panel p-5">
      <figcaption className="flex items-baseline gap-3">
        <span className="me-auto text-lg font-bold">{title}</span>
        <span className="text-sm text-ink-soft tabular">{t("viewsTotal", { count: total })}</span>
      </figcaption>
      <div className="relative mt-4">
        <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label={`${title}: ${t("viewsTotal", { count: total })}`}>
          {ticks.map((v) => {
            const y = pad.top + plotH - (v / nice) * plotH;
            return (
              <g key={v}>
                <line x1={pad.start} x2={W} y1={y} y2={y} stroke="var(--color-line)" strokeWidth={1} />
                <text x={pad.start - 8} y={y + 4} textAnchor="end" fontSize={11} fill="var(--color-ink-faint)">{v}</text>
              </g>
            );
          })}
          {data.map((d, i) => {
            const h = (d.views / nice) * plotH;
            const x = pad.start + i * slot + (slot - barW) / 2;
            const y = pad.top + plotH - h;
            const r = Math.min(4, barW / 2, h);
            return (
              <g key={d.day} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
                <rect x={pad.start + i * slot} y={pad.top} width={slot} height={plotH} fill="transparent" />
                {h > 0 && (
                  <path
                    d={`M${x},${pad.top + plotH} V${y + r} Q${x},${y} ${x + r},${y} H${x + barW - r} Q${x + barW},${y} ${x + barW},${y + r} V${pad.top + plotH} Z`}
                    fill="var(--color-cobalt)" opacity={hover === null || hover === i ? 1 : 0.45}
                  />
                )}
              </g>
            );
          })}
          {[0, Math.floor(data.length / 2), data.length - 1].filter((i) => data[i]).map((i) => (
            <text key={i} x={pad.start + i * slot + slot / 2} y={H - 4} fontSize={11} fill="var(--color-ink-faint)"
                  textAnchor={i === 0 ? "start" : i === data.length - 1 ? "end" : "middle"}>{fmtDay(data[i]!.day)}</text>
          ))}
        </svg>
        {hover !== null && data[hover] && (
          <div className="pointer-events-none absolute -top-2 rounded-lg bg-ink px-2.5 py-1.5 text-xs text-on-ink shadow-lg"
               style={{ left: `${((pad.start + hover * slot + slot / 2) / W) * 100}%`, transform: "translate(-50%, -100%)" }}>
            <span className="font-semibold tabular">{data[hover]!.views}</span> {t("views")} <span className="text-white/70">{fmtDay(data[hover]!.day)}</span>
          </div>
        )}
      </div>
      <table className="sr-only">
        <caption>{title}</caption>
        <tbody>{data.map((d) => <tr key={d.day}><th scope="row">{fmtDay(d.day)}</th><td>{d.views}</td></tr>)}</tbody>
      </table>
    </figure>
  );
}

function niceMax(v: number): number {
  const p = 10 ** Math.floor(Math.log10(v));
  for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= v) return m * p;
  return 10 * p;
}
