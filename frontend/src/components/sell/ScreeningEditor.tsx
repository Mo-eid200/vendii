"use client";

import { ListChecks, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";

export interface ScreeningQuestion {
  id: string;
  text: string;
  kind: "yes_no" | "choice";
  options: string[];
  required: boolean;
  preferred: string | null;
  /** The preferred answer is a must: anyone who answers otherwise goes to the end of the list. */
  must?: boolean;
}

const MAX = 10;
const newId = () => Math.random().toString(36).slice(2, 10);

/** Only complete questions are sent: text, and two options for a choice question. */
export function cleanScreening(qs: ScreeningQuestion[]): ScreeningQuestion[] {
  return qs
    .map((q) => ({ ...q, text: q.text.trim(), options: q.kind === "choice" ? q.options.map((o) => o.trim()).filter(Boolean) : [] }))
    .filter((q) => q.text.length >= 3 && (q.kind === "yes_no" || q.options.length >= 2))
    .map((q) => ({ ...q, preferred: q.preferred && (q.kind === "yes_no" ? ["yes", "no"] : q.options).includes(q.preferred) ? q.preferred : null }))
    .map((q) => ({ ...q, must: Boolean(q.must && q.preferred) }));
}

/**
 * Questions every applicant answers (yes/no or one choice). The employer can mark the answer they hope
 * for, and make it a must; applicants never see either, and the applicants list puts the best matches first.
 */
export function ScreeningEditor({ value, onChange }: { value: ScreeningQuestion[]; onChange(v: ScreeningQuestion[]): void }) {
  const t = useTranslations("sell.screening");
  const set = (i: number, patch: Partial<ScreeningQuestion>) => onChange(value.map((q, j) => (j === i ? { ...q, ...patch } : q)));
  const add = (kind: ScreeningQuestion["kind"]) =>
    onChange([...value, { id: newId(), text: "", kind, options: kind === "choice" ? ["", ""] : [], required: true, preferred: null, must: false }]);

  return (
    <section className="space-y-3 rounded-[var(--radius-card)] border border-line p-4 sm:p-5">
      <div className="flex items-start gap-3">
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-cobalt-tint text-cobalt"><ListChecks size={18} /></span>
        <div>
          <h3 className="font-bold">{t("title")}</h3>
          <p className="text-sm text-ink-soft">{t("intro")}</p>
        </div>
      </div>

      {value.map((q, i) => (
        <div key={q.id} className="space-y-2 rounded-[var(--radius-control)] bg-canvas p-3">
          <div className="flex gap-2">
            <input className="field flex-1" value={q.text} maxLength={200} placeholder={q.kind === "yes_no" ? t("yesNoPlaceholder") : t("choicePlaceholder")}
                   onChange={(e) => set(i, { text: e.target.value })} aria-label={t("question", { n: i + 1 })} />
            <button type="button" className="btn-ghost h-11 w-11 p-0" aria-label={t("remove")} onClick={() => onChange(value.filter((_, j) => j !== i))}>
              <Trash2 size={16} />
            </button>
          </div>
          {q.kind === "choice" && (
            <div className="grid gap-2 sm:grid-cols-2">
              {q.options.map((o, k) => (
                <input key={k} className="field" value={o} maxLength={80} placeholder={t("option", { n: k + 1 })}
                       onChange={(e) => set(i, { options: q.options.map((x, m) => (m === k ? e.target.value : x)) })} />
              ))}
              {q.options.length < 6 && (
                <button type="button" className="btn-ghost h-11 justify-start text-sm" onClick={() => set(i, { options: [...q.options, ""] })}>
                  <Plus size={15} /> {t("addOption")}
                </button>
              )}
            </div>
          )}
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
            <label className="inline-flex items-center gap-2">
              <input type="checkbox" checked={q.required} onChange={(e) => set(i, { required: e.target.checked })} /> {t("required")}
            </label>
            <label className="inline-flex items-center gap-2">
              <span className="text-ink-soft">{t("preferred")}</span>
              <select className="field h-9 w-auto py-0" value={q.preferred ?? ""} onChange={(e) => set(i, { preferred: e.target.value || null })}>
                <option value="">{t("noPreference")}</option>
                {(q.kind === "yes_no" ? ["yes", "no"] : q.options.filter((o) => o.trim())).map((o) => (
                  <option key={o} value={o}>{q.kind === "yes_no" ? t(o as "yes" | "no") : o}</option>
                ))}
              </select>
            </label>
            <label className={`inline-flex items-center gap-2 ${q.preferred ? "" : "opacity-50"}`} title={t("mustHint")}>
              <input type="checkbox" disabled={!q.preferred} checked={Boolean(q.must && q.preferred)}
                     onChange={(e) => set(i, { must: e.target.checked })} /> {t("must")}
            </label>
          </div>
        </div>
      ))}

      {value.length < MAX && (
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn-outline h-10 px-4 text-sm" onClick={() => add("yes_no")}><Plus size={15} /> {t("addYesNo")}</button>
          <button type="button" className="btn-outline h-10 px-4 text-sm" onClick={() => add("choice")}><Plus size={15} /> {t("addChoice")}</button>
        </div>
      )}
    </section>
  );
}
