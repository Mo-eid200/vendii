"use client";

import { Plane } from "lucide-react";
import { useTranslations } from "next-intl";
import { pick } from "@/lib/format";
import type { FormField } from "@/lib/types";

/** The job field that says who can apply: anyone, citizens only, or help with a permit or visa. */
export const WORK_AUTH_KEY = "work_authorization";

/**
 * "Do you hire from abroad?" asked plainly on a job post. It sets the job's "who can apply" field, so people
 * abroad who need a visa or a work permit find the jobs that sponsor one, and applicants answer whether they need one.
 */
export function HireAbroad({ field, value, onChange, locale }: {
  field: FormField; value: unknown; onChange(v: string | undefined): void; locale: string;
}) {
  const t = useTranslations("sell.abroad");
  const current = typeof value === "string" ? value : Array.isArray(value) ? String(value[0] ?? "") : "";
  return (
    <section className="space-y-3 rounded-[var(--radius-card)] border border-line p-4 sm:p-5">
      <div className="flex items-start gap-3">
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-trust/10 text-trust"><Plane size={18} /></span>
        <div>
          <h3 className="font-bold">{t("title")}</h3>
          <p className="text-sm text-ink-soft">{t("intro")}</p>
        </div>
      </div>
      <div className="grid gap-2 sm:grid-cols-2" role="radiogroup" aria-label={t("title")}>
        {(field.options ?? []).map((o) => (
          <button key={o.value} type="button" role="radio" aria-checked={current === o.value}
                  onClick={() => onChange(current === o.value ? undefined : o.value)}
                  className={`chip h-auto min-h-11 justify-start px-4 py-2 text-start ${current === o.value ? "chip-on" : ""}`}>
            {pick(o.label, locale)}
          </button>
        ))}
      </div>
    </section>
  );
}
