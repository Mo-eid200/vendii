"use client";

import { SUPERSEDED } from "@/lib/attributes";
import { useTranslations } from "next-intl";
import { useEffect } from "react";
import { ListPicker } from "@/components/ListPicker";
import { pick } from "@/lib/format";
import type { FormField, UiSchemaForTx } from "@/lib/types";

type Values = Record<string, unknown>;

/**
 * Renders any category's form from its compiled ui_schema. Validation lives on the server (the
 * same JSON Schema validates the listing); `errors` are the field codes the API returns.
 */
export function DynamicForm({ ui, values, onChange, errors, locale, groups }: {
  ui: UiSchemaForTx;
  values: Values;
  onChange(next: Values): void;
  errors: Record<string, string>;
  locale: string;
  groups?: string[];
}) {
  const te = useTranslations("errors");
  const ts = useTranslations("groups");
  // A date typed by hand before the calendar existed ("1") can't be shown or sent: drop it.
  const badDates = ui.groups.flatMap((g) => g.fields)
    .filter((f) => f.widget === "date" && values[f.key] !== undefined && !/^\d{4}-\d{2}-\d{2}/.test(String(values[f.key])))
    .map((f) => f.key);
  useEffect(() => {
    if (!badDates.length) return;
    const next = { ...values };
    for (const k of badDates) delete next[k];
    onChange(next);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [badDates.join(",")]);
  const set = (key: string, v: unknown) => {
    const next = { ...values };
    if (v === undefined || v === "" || (Array.isArray(v) && v.length === 0)) delete next[key];
    else next[key] = v;
    // Changing a parent (make) clears children (model) that no longer fit.
    for (const f of ui.groups.flatMap((g) => g.fields)) {
      if (f.depends_on === key && next[f.key] && !f.options?.some((o) => o.value === next[f.key] && o.parent === v)) delete next[f.key];
    }
    onChange(next);
  };

  const keys = new Set(ui.groups.flatMap((g) => g.fields.map((f) => f.key)));
  return (
    <div className="space-y-8">
      {ui.groups.filter((g) => g.key !== "legacy" && (!groups || groups.includes(g.key))).map((g) => (
        <section key={g.key}>
          <h3 className="mb-4 text-lg font-bold">{ts.has(g.key) ? ts(g.key) : g.key}</h3>
          <div className="grid gap-4 sm:grid-cols-2">
            {g.fields.filter((f) => !(SUPERSEDED[f.key] && keys.has(SUPERSEDED[f.key]!))).map((f) => (
              <Field key={f.key} field={f} value={values[f.key]} parentValue={f.depends_on ? values[f.depends_on] : undefined}
                     onChange={(v) => set(f.key, v)} error={errors[f.key] ? (te.has(errors[f.key]!) ? te(errors[f.key]!) : errors[f.key]) : undefined}
                     locale={locale} />
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}

function Field({ field, value, parentValue, onChange, error, locale }: {
  field: FormField; value: unknown; parentValue: unknown; onChange(v: unknown): void; error?: string; locale: string;
}) {
  const id = `f-${field.key}`;
  const label = (
    <label htmlFor={id} className="label">
      {pick(field.label, locale)}{field.required && <span className="text-danger"> *</span>}
      {field.unit && <span className="text-ink-faint"> ({field.unit === "m2" ? "m²" : field.unit})</span>}
    </label>
  );
  const describedBy = error ? `${id}-err` : undefined;
  const errorEl = error && <p id={`${id}-err`} className="mt-1 text-sm text-danger">{error}</p>;
  const cls = `field ${error ? "border-danger" : ""}`;

  switch (field.widget) {
    case "switch":
      return (
        <label className="flex h-11 items-center justify-between gap-3 rounded-xl border border-line bg-card px-3.5 text-[15px]">
          {pick(field.label, locale)}
          <input id={id} type="checkbox" className="h-5 w-5 accent-[var(--color-brand)]" checked={value === true}
                 onChange={(e) => onChange(e.target.checked)} />
        </label>
      );
    case "select": {
      const opts = (field.options ?? []).filter((o) => !field.depends_on || o.parent === parentValue);
      if (opts.length > 12 || field.key === "make") {
        // Long lists (makes, models) get a list you can search; makes show their logo at the row's end.
        return (
          <div>
            {label}
            <ListPicker id={id} title={pick(field.label, locale)} value={typeof value === "string" ? value : undefined}
                        onChange={onChange} emptyLabel={field.required ? undefined : "—"} invalid={Boolean(error)}
                        describedBy={describedBy} disabled={Boolean(field.depends_on && !parentValue)} logos={field.key === "make"}
                        options={opts.map((o) => ({ value: o.value, label: pick(o.label, locale) }))} />
            {errorEl}
          </div>
        );
      }
      return (
        <div>
          {label}
          <select id={id} className={cls} value={typeof value === "string" ? value : ""} aria-describedby={describedBy}
                  disabled={Boolean(field.depends_on && !parentValue)} onChange={(e) => onChange(e.target.value || undefined)}>
            <option value="">—</option>
            {opts.map((o) => <option key={o.value} value={o.value}>{pick(o.label, locale)}</option>)}
          </select>
          {errorEl}
        </div>
      );
    }
    case "chips": {
      const picked = new Set(Array.isArray(value) ? (value as string[]) : []);
      return (
        <fieldset className="sm:col-span-2">
          <legend className="label">{pick(field.label, locale)}</legend>
          <div className="flex flex-wrap gap-1.5">
            {(field.options ?? []).map((o) => (
              <button type="button" key={o.value} aria-pressed={picked.has(o.value)}
                      className={`chip ${picked.has(o.value) ? "chip-on" : ""}`}
                      onClick={() => {
                        const next = new Set(picked);
                        next.has(o.value) ? next.delete(o.value) : next.add(o.value);
                        onChange([...next]);
                      }}>
                {pick(o.label, locale)}
              </button>
            ))}
          </div>
          {errorEl}
        </fieldset>
      );
    }
    case "textarea":
      return (
        <div className="sm:col-span-2">
          {label}
          <textarea id={id} className={`${cls} h-32 py-3`} value={typeof value === "string" ? value : ""} onChange={(e) => onChange(e.target.value)} />
          {errorEl}
        </div>
      );
    case "year": {
      // Every year from the newest allowed down to the oldest: picking beats typing on phones.
      const hi = field.max ?? new Date().getFullYear() + 1;
      const lo = field.min ?? 1950;
      const years = Array.from({ length: Math.max(hi - lo + 1, 0) }, (_, i) => hi - i);
      return (
        <div>
          {label}
          <select id={id} className={cls} aria-describedby={describedBy} value={typeof value === "number" ? String(value) : ""}
                  onChange={(e) => onChange(e.target.value === "" ? undefined : Number(e.target.value))}>
            <option value="">—</option>
            {years.map((y) => <option key={y} value={y}>{y}</option>)}
          </select>
          {errorEl}
        </div>
      );
    }
    case "date":
      // A calendar, never a free-text box: the value is stored as YYYY-MM-DD.
      return (
        <div>
          {label}
          <input id={id} className={cls} type="date" aria-describedby={describedBy}
                 value={typeof value === "string" ? value.slice(0, 10) : ""}
                 onChange={(e) => onChange(e.target.value || undefined)} />
          {errorEl}
        </div>
      );
    case "number":
    case "measure":
      return (
        <div>
          {label}
          <input id={id} className={cls} inputMode="decimal" type="number" min={field.min} max={field.max}
                 step={field.widget === "measure" ? "any" : 1} aria-describedby={describedBy}
                 value={typeof value === "number" ? value : ""}
                 onChange={(e) => onChange(e.target.value === "" ? undefined : Number(e.target.value))} />
          {errorEl}
        </div>
      );
    default:
      return (
        <div>
          {label}
          <input id={id} className={cls} value={typeof value === "string" ? value : ""} aria-describedby={describedBy}
                 autoComplete={field.pii ? "off" : undefined} onChange={(e) => onChange(e.target.value)} />
          {errorEl}
        </div>
      );
  }
}
