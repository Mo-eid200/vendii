"use client";

import { useQueries } from "@tanstack/react-query";
import { ChevronDown } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { useRouter } from "@/i18n/routing";
import { api } from "@/lib/api";
import { SUPERSEDED } from "@/lib/attributes";
import { pick } from "@/lib/format";
import { useSiteConfig } from "@/lib/site";
import type { Category, CategorySchema, FieldOption, FilterField, FormField } from "@/lib/types";

/** Form widgets that make sense as a search filter, and the filter they become. */
const AS_FILTER: Partial<Record<FormField["widget"], FilterField["widget"]>> = {
  number: "range", measure: "range", year: "range", switch: "toggle", select: "multi_select", chips: "multi_select",
};
const MAX_SECTOR_SCHEMAS = 12;

interface Group { key: string; filters: FilterField[] }

/**
 * Filters mirror the listing form: the same fields, in the same groups and order, built from the category's
 * compiled ui_schema (so a field added in the Owner Dashboard shows up here with no release). With only a
 * sector picked, the fields most of its types share are offered (rooms, area, year, fuel…).
 */
/** Who is offering it, as buyers filter it (search/query.py SELLER_ROLES). */
const SELLER_GROUPS = ["owner", "broker", "company"] as const;

export function SearchFilters({ categories, current }: { categories: Category[]; current: Record<string, string> }) {
  const t = useTranslations("search");
  const tx = useTranslations("tx");
  const ts = useTranslations("sectors");
  const tg = useTranslations("groups");
  const locale = useLocale();
  const router = useRouter();
  const [draft, setDraft] = useState<Record<string, string>>(current);
  const { flag } = useSiteConfig();

  const selected = categories.find((c) => c.path === draft.category);
  const leaf = selected?.is_leaf ? selected : undefined;
  const sector = draft.sector ?? draft.category?.split(".")[0];
  const typeChoices = categories.filter((c) => c.is_leaf && c.sector_key === sector);

  // Which schemas to read: the chosen type, or (sector only) every type of the sector.
  const sources = useMemo(() => {
    const leaves = leaf ? [leaf] : typeChoices.slice(0, MAX_SECTOR_SCHEMAS);
    return leaves
      .map((c) => ({ id: c.id, tx: draft.tx && c.transaction_types.includes(draft.tx) ? draft.tx : c.transaction_types[0] }))
      .filter((s): s is { id: string; tx: string } => Boolean(s.tx));
  }, [leaf, typeChoices, draft.tx]);

  const schemas = useQueries({
    queries: sources.map((s) => ({
      queryKey: ["schema", s.id, s.tx],
      queryFn: () => api<CategorySchema>(`/v1/catalog/categories/${s.id}/schema`, { query: { transaction_type: s.tx }, locale }),
      staleTime: 300_000,
    })),
  });
  const loaded = schemas.map((q, i) => (q.data ? q.data.ui_schema.by_transaction_type[sources[i]!.tx] : undefined));

  const groups: Group[] = useMemo(() => {
    const uis = loaded.filter((u): u is NonNullable<typeof u> => Boolean(u));
    if (uis.length === 0) return [];
    const seen = new Map<string, { filter: FilterField; group: string; count: number; options: Map<string, FieldOption> }>();
    const order: string[] = [];
    for (const ui of uis) {
      const explicit = new Map(ui.filters.map((f) => [f.key, f]));
      const keys = new Set(ui.groups.flatMap((g) => g.fields.map((f) => f.key)));
      for (const g of ui.groups) {
        for (const f of g.fields) {
          const widget = explicit.get(f.key)?.widget ?? AS_FILTER[f.widget];
          if (!widget || widget === "text" || f.pii) continue;
          if (SUPERSEDED[f.key] && keys.has(SUPERSEDED[f.key]!)) continue;
          const prev = seen.get(f.key);
          if (prev) {
            prev.count += 1;
            for (const o of f.options ?? []) if (!prev.options.has(o.value)) prev.options.set(o.value, o);
            continue;
          }
          seen.set(f.key, {
            filter: { key: f.key, widget, label: f.label, data_type: f.widget, depends_on: f.depends_on, unit: f.unit },
            group: g.key === "legacy" ? "more" : g.key,
            count: 1,
            options: new Map((f.options ?? []).map((o) => [o.value, o])),
          });
          order.push(f.key);
        }
      }
    }
    // Sector view: keep what at least half the types share, so the list stays relevant.
    const need = uis.length > 1 ? Math.ceil(uis.length / 2) : 1;
    const out: Group[] = [];
    for (const key of order) {
      const s = seen.get(key)!;
      if (s.count < need) continue;
      const filter = s.options.size ? { ...s.filter, options: [...s.options.values()] } : s.filter;
      const g = out.find((x) => x.key === s.group) ?? out[out.push({ key: s.group, filters: [] }) - 1]!;
      g.filters.push(filter);
    }
    return out;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [schemas.map((q) => q.dataUpdatedAt).join(",")]);
  const loading = schemas.some((q) => q.isLoading);

  const set = (k: string, v: string | undefined) =>
    setDraft((d) => {
      const next = { ...d };
      if (v) next[k] = v;
      else delete next[k];
      return next;
    });
  const apply = () => {
    const q = { ...draft };
    delete q.cursor;
    delete q.page;
    router.push({ pathname: "/search", query: q });
  };

  const deals = (sector === "jobs" ? [] : ["sale", "rent_long", "rent_short"])
    .filter((k) => k !== "rent_short" || sector === "vehicles" || flag("short_term_booking"))
    .filter((k) => !leaf || leaf.transaction_types.includes(k));
  const pickSector = (k: string) => setDraft((): Record<string, string> => (sector === k ? {} : { sector: k }));
  const pickType = (path: string) => setDraft((d) => {
    const next: Record<string, string> = Object.fromEntries(Object.entries(d).filter(([k]) => !k.startsWith("a.")));
    if (d.category === path) delete next.category; else next.category = path;
    if (sector) next.sector = sector;
    return next;
  });
  const active = (g: Group) => g.filters.filter((f) => draft[`a.${f.key}`]).length;
  const groupLabel = (k: string) => (tg.has(k) ? tg(k) : tg("legacy"));

  return (
    <form
      className="card sticky top-20 max-h-[calc(100dvh-6rem)] space-y-5 overflow-y-auto p-5"
      onSubmit={(e) => {
        e.preventDefault();
        apply();
      }}
    >
      <h2 className="text-lg font-bold">{t("filters")}</h2>

      <fieldset>
        <legend className="label">{t("what")}</legend>
        <div className="grid grid-cols-3 gap-1.5">
          {(["real_estate", "vehicles", "jobs"] as const).map((k) => (
            <button type="button" key={k} onClick={() => pickSector(k)} aria-pressed={sector === k}
                    className={`chip h-10 justify-center px-2 text-[13px] ${sector === k ? "chip-on" : ""}`}>{ts(k)}</button>
          ))}
        </div>
      </fieldset>

      {typeChoices.length > 0 && (
        <fieldset>
          <legend className="label">{sector === "jobs" ? t("field") : t("type")}</legend>
          {typeChoices.length > 10 ? (
            <select className="field" value={draft.category ?? ""} onChange={(e) => e.target.value ? pickType(e.target.value) : set("category", undefined)}>
              <option value="">{t("any")}</option>
              {typeChoices.map((c) => <option key={c.id} value={c.path}>{c.name}</option>)}
            </select>
          ) : (
            <div className="flex flex-wrap gap-1.5">
              {typeChoices.map((c) => (
                <button type="button" key={c.id} onClick={() => pickType(c.path)} aria-pressed={draft.category === c.path}
                        className={`chip h-8 ${draft.category === c.path ? "chip-on" : ""}`}>{c.name}</button>
              ))}
            </div>
          )}
        </fieldset>
      )}

      <fieldset>
        <legend className="label">{sector === "jobs" ? t("salary") : t("price")}</legend>
        {deals.length > 0 && (
          <div className="flex flex-wrap gap-1.5 pb-2">
            {deals.map((k) => (
              <button type="button" key={k} onClick={() => set("tx", draft.tx === k ? undefined : k)}
                      className={`chip h-8 ${draft.tx === k ? "chip-on" : ""}`}>{tx(k)}</button>
            ))}
          </div>
        )}
        <div className="grid grid-cols-2 gap-2">
          <input className="field" inputMode="decimal" placeholder={t("min")} value={draft.price_min ?? ""}
                 onChange={(e) => set("price_min", e.target.value)} aria-label={`${t("price")} ${t("min")}`} />
          <input className="field" inputMode="decimal" placeholder={t("max")} value={draft.price_max ?? ""}
                 onChange={(e) => set("price_max", e.target.value)} aria-label={`${t("price")} ${t("max")}`} />
        </div>
      </fieldset>

      {sector !== "jobs" && (
        <fieldset>
          <legend className="label">{t("seller.title")}</legend>
          <div className="flex flex-wrap gap-1.5">
            {SELLER_GROUPS.map((k) => {
              const picked = (draft.seller ?? "").split(",").filter(Boolean);
              const on = picked.includes(k);
              const next = on ? picked.filter((x) => x !== k) : [...picked, k];
              // All three is the same as none: no filter.
              const value = next.length && next.length < SELLER_GROUPS.length
                ? SELLER_GROUPS.filter((g) => next.includes(g)).join(",") : undefined;
              return (
                <button type="button" key={k} aria-pressed={on} onClick={() => set("seller", value)}
                        className={`chip h-8 ${on ? "chip-on" : ""}`}>{t(`seller.${k}`)}</button>
              );
            })}
          </div>
        </fieldset>
      )}

      {(sector === "real_estate" || sector === "vehicles") && (
        <label className="flex cursor-pointer items-start gap-2.5 text-sm">
          <input type="checkbox" className="mt-0.5 h-4 w-4 accent-[var(--trust)]" checked={draft.verified === "true"}
                 onChange={(e) => set("verified", e.target.checked ? "true" : undefined)} />
          <span><span className="font-semibold">{t("verifiedOnly")}</span>
            <span className="block text-xs text-ink-soft">{t("verifiedOnlyHint")}</span></span>
        </label>
      )}

      {!sector && <p className="text-sm text-ink-soft">{t("pickSectorForMore")}</p>}
      {sector && !leaf && groups.length > 0 && <p className="text-xs text-ink-soft">{t("pickTypeForMore")}</p>}
      {loading && groups.length === 0 && sector ? <div className="skeleton h-24" /> : null}

      {groups.map((g, gi) => {
        const n = active(g);
        return (
          <details key={g.key} open={gi === 0 || n > 0} className="group border-t border-line pt-4">
            <summary className="flex cursor-pointer list-none items-center justify-between gap-2 text-sm font-semibold [&::-webkit-details-marker]:hidden">
              <span>{groupLabel(g.key)}{n > 0 ? <span className="ms-1.5 rounded-full bg-ink px-1.5 text-[11px] text-on-ink">{n}</span> : null}</span>
              <ChevronDown size={16} className="text-ink-soft transition group-open:rotate-180" />
            </summary>
            <div className="mt-3 space-y-4">
              {g.filters.map((f) => (
                <DynamicFilter key={f.key} field={f} locale={locale} value={draft[`a.${f.key}`]}
                               parentValue={f.depends_on ? draft[`a.${f.depends_on}`] : undefined}
                               onChange={(v) => set(`a.${f.key}`, v)} />
              ))}
            </div>
          </details>
        );
      })}

      <div className="sticky bottom-0 -mx-5 -mb-5 flex gap-2 border-t border-line bg-surface p-4">
        <button type="submit" className="btn-primary flex-1">{t("apply")}</button>
        <button type="button" className="btn-ghost" onClick={() => { setDraft({}); router.push("/search"); }}>{t("clear")}</button>
      </div>
    </form>
  );
}

function DynamicFilter({ field, value, parentValue, onChange, locale }: {
  field: FilterField; value?: string; parentValue?: string; onChange(v: string | undefined): void; locale: string;
}) {
  const t = useTranslations("search");
  const label = pick(field.label, locale);
  if (field.widget === "range") {
    const [lo = "", hi = ""] = (value ?? "").split("..");
    const update = (a: string, b: string) => onChange(a || b ? `${a}..${b}` : undefined);
    return (
      <fieldset>
        <legend className="label">{label}{field.unit ? ` (${field.unit === "m2" ? "m²" : field.unit})` : ""}</legend>
        <div className="grid grid-cols-2 gap-2">
          <input className="field" inputMode="numeric" value={lo} placeholder={t("min")} aria-label={`${label} ${t("min")}`} onChange={(e) => update(e.target.value, hi)} />
          <input className="field" inputMode="numeric" value={hi} placeholder={t("max")} aria-label={`${label} ${t("max")}`} onChange={(e) => update(lo, e.target.value)} />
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
  if (field.depends_on && !parentValue) return null; // e.g. pick a make before models appear
  const options = (field.options ?? []).filter((o) => !field.depends_on || parentValue!.split(",").includes(o.parent ?? ""));
  if (options.length === 0) return null;
  const picked = new Set((value ?? "").split(",").filter(Boolean));
  if (options.length > 12) {
    // Long lists (makes, models) read better as a list than as a wall of chips.
    return (
      <label className="block">
        <span className="label">{label}</span>
        <select className="field" value={[...picked][0] ?? ""} onChange={(e) => onChange(e.target.value || undefined)}>
          <option value="">{t("any")}</option>
          {options.map((o) => <option key={o.value} value={o.value}>{pick(o.label, locale)}</option>)}
        </select>
      </label>
    );
  }
  const toggle = (v: string) => {
    if (field.widget === "select") return onChange(picked.has(v) ? undefined : v);
    if (picked.has(v)) picked.delete(v); else picked.add(v);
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
