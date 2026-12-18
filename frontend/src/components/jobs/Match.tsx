"use client";

import { AlertCircle, CheckCircle2, CircleSlash } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { LEVEL_TONE, levelOf, reasonLines, type JobMatch } from "@/lib/career";

/** "86% fit" in the colour of its band. */
export function MatchBadge({ score, className = "" }: { score: number; className?: string }) {
  const t = useTranslations("match");
  const level = levelOf(score);
  return (
    <span className={`badge h-7 shrink-0 px-2.5 text-xs font-semibold tabular ${LEVEL_TONE[level]} ${className}`} title={t(`level.${level}`)}>
      {t("percent", { n: score })}
    </span>
  );
}

/** Why a job fits or doesn't: what fits first, then what to know. */
export function MatchReasons({ match, max }: { match: JobMatch; max?: number }) {
  const t = useTranslations("match");
  const locale = useLocale();
  const names = typeof Intl.DisplayNames === "function" ? new Intl.DisplayNames([locale], { type: "language" }) : null;
  const lines = reasonLines(match.reasons, (c) => names?.of(c) ?? c).slice(0, max);
  if (!lines.length) return null;
  return (
    <ul className="space-y-1 text-sm">
      {lines.map((l) => (
        <li key={l.key} className="flex items-start gap-1.5">
          {l.tone === "good" ? <CheckCircle2 size={15} className="mt-0.5 shrink-0 text-trust" />
            : l.tone === "bad" ? <CircleSlash size={15} className="mt-0.5 shrink-0 text-danger" />
              : <AlertCircle size={15} className="mt-0.5 shrink-0 text-ink-faint" />}
          <span className={l.tone === "good" ? "" : "text-ink-soft"} dir="auto">{t(`reason.${l.key}`, l.values)}</span>
        </li>
      ))}
    </ul>
  );
}
