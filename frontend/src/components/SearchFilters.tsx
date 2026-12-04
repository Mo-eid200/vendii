"use client";

import { useQuery } from "@tanstack/react-query";
import { useLocale, useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { useRouter } from "@/i18n/routing";
import { api } from "@/lib/api";
import { pick } from "@/lib/format";
import { useSiteConfig } from "@/lib/site";
import type { Category, CategorySchema, FilterField } from "@/lib/types";

/**
 * Filters are generated from the category's compiled ui_schema, so adding an attribute in the
 * Owner Dashboard adds its filter here with no frontend release.
 */
export function SearchFilters({ categories, current }: { categories: Category[]; current: Record<string, string> }) {
  const t = useTranslations("search");
  const tx = useTranslations("tx");
  const locale = useLocale();
  const router = useRouter();
  const [draft, setDraft] = useState<Record<string, string>>(current);
  const { flag } = useSiteConfig();

  const selected = categories.find((c) => c.path === draft.category);
  const leaf = selected?.is_leaf ? selected : undefined;
  const txType = draft.tx ?? leaf?.transaction_types[0];
  const schema = useQuery({
    queryKey: ["schema", leaf?.id, txType],
    queryFn: () => api<CategorySchema>(`/v1/catalog/categories/${leaf!.id}/schema`, { query: { transaction_type: txType }, locale }),
    enabled: Boolean(leaf && txType),
  });
  const filters: FilterField[] = useMemo(
    () => (txType ? schema.data?.ui_schema.by_transaction_type[txType]?.filters ?? [] : []),
    [schema.data, txType],
  );

  const set = (k: string, v: string | undefined) =>
    setDraft((d) => {
      const next = { ...d };
      if (v) next[k] = v;
      else delete next[k];
      return next;
    });
  const apply = () => {
    const { cursor: _c, ...q } = draft;
    router.push({ pathname: "/search", query: q });
  };

  const roots = categories.filter((c) => c.depth <= 2);
  const leaves = categories.filter((c) => c.is_leaf && (!draft.category || c.path.startsWith(draft.category.split(".").slice(0, 2).join("."))));

  return (
    <form
      className="card sticky top-20 space-y-5 p-5"
      onSubmit={(e) => {
        e.preventDefault();
        apply();
      }}
    >
      <h2 className="text-lg font-bold">{t("filters")}</h2>

      <div>
        <label className="label" htmlFor="f-cat">{t("category")}</label>
        <select id="f-cat" className="field" value={draft.category ?? ""} onChange={(e) => set("category", e.target.value || undefined)}>
          <option value="">{t("any")}</option>
          {roots.map((c) => (
            <option key={c.id} value={c.path}>{"— ".repeat(c.depth - 1)}{c.name}</option>
          ))}
          {leaves.filter((c) => c.depth > 2).map((c) => (
            <option key={c.id} value={c.path}>{"— ".repeat(c.depth - 1)}{c.name}</option>
          ))}
        </select>
      </div>

      <fieldset>
        <legend className="label">{t("price")}</legend>
        <div className="flex flex-wrap gap-1.5 pb-2">
          {(["sale", "rent_long", "rent_short"] as const).filter((k) => k !== "rent_short" || flag("short_term_booking")).map((k) => (
            <button type="button" key={k} onClick={() => set("tx", draft.tx === k ? undefined : k)}
                    className={`chip h-8 ${draft.tx === k ? "chip-on" : ""}`}>{tx(k)}</button>
          ))}
        </div>
        <div className="grid grid-cols-2 gap-2">
          <input className="field" inputMode="decimal" placeholder={t("min")} value={draft.price_min ?? ""}
                 onChange={(e) => set("price_min", e.target.value)} aria-label={`${t("price")} ${t("min")}`} />
          <input className="field" inputMode="decimal" placeholder={t("max")} value={draft.price_max ?? ""}
                 onChange={(e) => set("price_max", e.target.value)} aria-label={`${t("price")} ${t("max")}`} />
        </div>
      </fieldset>

      {filters.map((f) => (
        <DynamicFilter key={f.key} field={f} locale={locale} value={draft[`a.${f.key}`]} parentValue={f.depends_on ? draft[`a.${f.depends_on}`] : undefined}
                       onChange={(v) => set(`a.${f.key}`, v)} />
      ))}

      <div className="flex gap-2 pt-2">
        <button type="submit" className="btn-primary flex-1">{t("apply")}</button>
        <button type="button" className="btn-ghost" onClick={() => { setDraft({}); router.push("/search"); }}>{t("clear")}</button>
      </div>
    </form>
  );
}

function DynamicFilter({ field, value, parentValue, onChange, locale }: {
  field: FilterField; value?: string; parentValue?: string; onChange(v: string | undefined): void; locale: string;
}) {
  const label = pick(field.label, locale);
  if (field.widget === "range") {
    const [lo = "", hi = ""] = (value ?? "").split("..");
    const update = (a: string, b: string) => onChange(a || b ? `${a}..${b}` : undefined);
    return (
      <fieldset>
        <legend className="label">{label}{field.unit ? ` (${field.unit === "m2" ? "m²" : field.unit})` : ""}</legend>
        <div className="grid grid-cols-2 gap-2">
          <input className="field" inputMode="numeric" value={lo} placeholder="min" aria-label={`${label} min`} onChange={(e) => update(e.target.value, hi)} />
          <input className="field" inputMode="numeric" value={hi} placeholder="max" aria-label={`${label} max`} onChange={(e) => update(lo, e.target.value)} />
        </div>
      </fieldset>
    );
  }
  if (field.widget === "toggle") {
    return (
      <label className="flex items-center justify-between gap-3 text-sm font-medium">
        {label}
        <input type="checkbox" className="h-5 w-5 accent-[var(--color-brand)]" checked={value === "true"}
               onChange={(e) => onChange(e.target.checked ? "true" : undefined)} />
      </label>
    );
  }
  const options = (field.options ?? []).filter((o) => !field.depends_on || !parentValue || parentValue.split(",").includes(o.parent ?? ""));
  if (field.depends_on && !parentValue) return null; // e.g. pick a make before models appear
  const picked = new Set((value ?? "").split(",").filter(Boolean));
  const toggle = (v: string) => {
    if (field.widget === "select") return onChange(picked.has(v) ? undefined : v);
    picked.has(v) ? picked.delete(v) : picked.add(v);
    onChange(picked.size ? [...picked].join(",") : undefined);
  };
  return (
    <fieldset>
      <legend className="label">{label}</legend>
      <div className="flex flex-wrap gap-1.5">
        {options.map((o) => (
          <button type="button" key={o.value} onClick={() => toggle(o.value)} aria-pressed={picked.has(o.value)}
                  className={`chip h-8 ${picked.has(o.value) ? "chip-on" : ""}`}>{pick(o.label, locale)}</button>
        ))}
      </div>
    </fieldset>
  );
}
