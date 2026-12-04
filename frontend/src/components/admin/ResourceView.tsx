"use client";

import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Download, Plus, Search, Trash2 } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { downloadCsv, requestLabels, type AdminResource, type ListResponse, type WriteResponse } from "@/lib/admin";
import { pick } from "@/lib/format";
import { Cell } from "./Cell";
import { RefPicker } from "./FieldInput";
import { RecordDrawer } from "./RecordDrawer";
import { ConfirmDialog, useToast } from "./ui";

/** Any registered table: search, filters, sort, pagination, selection, bulk delete, CSV, edit drawer. */
export function ResourceView({ res, initialFilters = {}, preset }: {
  res: AdminResource; initialFilters?: Record<string, string>; preset?: Record<string, unknown>;
}) {
  const t = useTranslations("admin");
  const te = useTranslations("errors");
  const locale = useLocale();
  const toast = useToast();
  const qc = useQueryClient();
  const [q, setQ] = useState("");
  const [debounced, setDebounced] = useState("");
  const [filters, setFilters] = useState<Record<string, string>>(initialFilters);
  const [sort, setSort] = useState(res.default_sort);
  const [page, setPage] = useState(1);
  const [showDeleted, setShowDeleted] = useState(false);
  const [open, setOpen] = useState<string | null | undefined>(undefined); // undefined = closed, null = create
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [confirmBulk, setConfirmBulk] = useState(false);
  const pageSize = 50;

  useEffect(() => { const h = setTimeout(() => { setDebounced(q); setPage(1); }, 250); return () => clearTimeout(h); }, [q]);
  useEffect(() => { setSort(res.default_sort); setFilters(initialFilters); setPage(1); setSelected(new Set()); },
            // eslint-disable-next-line react-hooks/exhaustive-deps -- reset only when the table changes
            [res.key]);

  const query = useMemo(() => {
    const out: Record<string, string> = { sort, page: String(page), page_size: String(pageSize) };
    if (debounced) out.q = debounced;
    if (showDeleted) out.include_deleted = "true";
    for (const [k, v] of Object.entries(filters)) if (v !== "") out[`f.${k}`] = v;
    return out;
  }, [sort, page, debounced, showDeleted, filters]);

  const list = useQuery({
    queryKey: ["admin-list", res.key, query],
    queryFn: () => api<ListResponse>(`/v1/admin/r/${res.key}`, { query }),
    placeholderData: keepPreviousData,
  });

  // Prefetch reference labels for the whole page in one request per referenced table.
  const columns = res.fields.filter((f) => f.list);
  useEffect(() => {
    for (const f of columns.filter((c) => c.kind === "ref" && c.ref)) {
      const ids = (list.data?.items ?? []).map((r) => r[f.name]).filter(Boolean).map(String);
      if (ids.length) void requestLabels(f.ref!, ids);
    }
  }, [list.data, columns]);

  const filterFields = res.fields.filter((f) => f.filter);
  const pages = Math.max(1, Math.ceil((list.data?.total ?? 0) / pageSize));
  const toggleSort = (name: string) => setSort((s) => (s === name ? `-${name}` : name));

  async function bulkDelete() {
    setConfirmBulk(false);
    try {
      const out = await api<{ deleted: number; catalog: WriteResponse["catalog"] }>(`/v1/admin/r/${res.key}/bulk-delete`, {
        method: "POST", body: { keys: [...selected] },
      });
      toast(`${t("deleted")} (${out.deleted})`);
      setSelected(new Set());
      await qc.invalidateQueries({ queryKey: ["admin-list", res.key] });
    } catch (e) {
      toast(e instanceof ApiError ? e.problem.title : te("generic"), "error");
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <div className="me-auto">
          <h1 className="text-2xl font-extrabold">{pick(res.title, locale)}</h1>
          {res.description && <p className="mt-1 max-w-2xl text-sm text-ink-soft">{pick(res.description, locale)}</p>}
        </div>
        <button className="btn-outline h-10" onClick={() => void downloadCsv(res.key, query).catch(() => toast(te("generic"), "error"))}>
          <Download size={16} /> {t("export")}
        </button>
        {res.can_create && (
          <button className="btn-primary h-10" onClick={() => setOpen(null)}><Plus size={16} /> {t("new")}</button>
        )}
      </div>

      <div className="card flex flex-wrap items-center gap-2 p-3">
        <label className="relative min-w-56 flex-1">
          <Search size={16} className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-ink-faint" />
          <input className="field h-10 ps-9" placeholder={t("search")} value={q} onChange={(e) => setQ(e.target.value)} aria-label={t("search")} />
        </label>
        {filterFields.map((f) => (
          <div key={f.name} className="min-w-40">
            {f.kind === "ref" && f.ref ? (
              <div className="w-56"><RefPicker resource={f.ref} value={filters[f.name] || null}
                                               onChange={(v) => { setFilters((x) => ({ ...x, [f.name]: v ? String(v) : "" })); setPage(1); }} /></div>
            ) : (
              <select className="field h-10" aria-label={pick(f.label, locale)} value={filters[f.name] ?? ""}
                      onChange={(e) => { setFilters((x) => ({ ...x, [f.name]: e.target.value })); setPage(1); }}>
                <option value="">{pick(f.label, locale)}: {t("all")}</option>
                {f.kind === "bool"
                  ? [["true", t("yes")], ["false", t("no")]].map(([v, l]) => <option key={v} value={v}>{l}</option>)
                  : f.options.map((o) => <option key={o} value={o}>{o}</option>)}
                {f.kind !== "bool" && f.options.length === 0 && filters[f.name] && <option value={filters[f.name]}>{filters[f.name]}</option>}
              </select>
            )}
          </div>
        ))}
        {res.hide_deleted && (
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={showDeleted} onChange={(e) => setShowDeleted(e.target.checked)} /> {t("showDeleted")}
          </label>
        )}
      </div>

      {selected.size > 0 && res.can_delete && (
        <div className="flex items-center gap-3 rounded-xl bg-sun/20 px-4 py-2 text-sm">
          {t("selected", { n: selected.size })}
          <button className="btn-ghost h-8 text-danger" onClick={() => setConfirmBulk(true)}>
            <Trash2 size={15} /> {res.soft_delete ? t("deactivate") : t("delete")}
          </button>
        </div>
      )}

      <div className="card overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="border-b border-line bg-black/[0.02] text-start text-xs uppercase tracking-wide text-ink-soft">
            <tr>
              {res.can_delete && (
                <th className="w-10 px-3 py-2.5">
                  <input type="checkbox" aria-label="select all"
                         checked={!!list.data?.items.length && list.data.items.every((r) => selected.has(r._key))}
                         onChange={(e) => setSelected(e.target.checked ? new Set(list.data?.items.map((r) => r._key)) : new Set())} />
                </th>
              )}
              {columns.map((f) => (
                <th key={f.name} className="whitespace-nowrap px-3 py-2.5 text-start font-semibold">
                  {f.sort || f.name === res.default_sort.replace("-", "") ? (
                    <button className="inline-flex items-center gap-1 hover:text-ink" onClick={() => toggleSort(f.name)}>
                      {pick(f.label, locale)}
                      {sort === f.name && <ArrowUp size={12} />}{sort === `-${f.name}` && <ArrowDown size={12} />}
                    </button>
                  ) : pick(f.label, locale)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {list.data?.items.map((row) => (
              <tr key={row._key} className="cursor-pointer border-b border-line/70 last:border-0 hover:bg-brand-tint/40"
                  onClick={() => setOpen(row._key)}>
                {res.can_delete && (
                  <td className="px-3 py-2" onClick={(e) => e.stopPropagation()}>
                    <input type="checkbox" aria-label="select" checked={selected.has(row._key)}
                           onChange={(e) => setSelected((s) => { const n = new Set(s); e.target.checked ? n.add(row._key) : n.delete(row._key); return n; })} />
                  </td>
                )}
                {columns.map((f) => <td key={f.name} className="px-3 py-2 align-top"><Cell field={f} value={row[f.name]} locale={locale} /></td>)}
              </tr>
            ))}
          </tbody>
        </table>
        {list.data && list.data.items.length === 0 && <p className="p-8 text-center text-ink-soft">{t("empty")}</p>}
        {list.isError && <p className="p-6 text-center text-danger">{list.error instanceof ApiError ? list.error.problem.title : te("generic")}</p>}
      </div>

      <div className="flex items-center gap-3 text-sm text-ink-soft">
        <span className="me-auto">{t("total", { n: list.data?.total ?? 0 })}{list.data?.total_capped ? "+" : ""}</span>
        <button className="btn-ghost h-9" disabled={page <= 1} onClick={() => setPage(page - 1)}>‹</button>
        <span>{t("page", { page, pages })}</span>
        <button className="btn-ghost h-9" disabled={page >= pages} onClick={() => setPage(page + 1)}>›</button>
      </div>

      {open !== undefined && <RecordDrawer res={res} rowKey={open} preset={preset} onClose={() => setOpen(undefined)} />}
      <ConfirmDialog open={confirmBulk} title={res.soft_delete ? t("deactivate") : t("delete")}
                     body={t(res.soft_delete ? "deactivateConfirm" : "deleteConfirm", { n: selected.size })}
                     confirmLabel={t("confirm")} cancelLabel={t("cancel")} danger
                     onConfirm={() => void bulkDelete()} onClose={() => setConfirmBulk(false)} />
    </div>
  );
}
