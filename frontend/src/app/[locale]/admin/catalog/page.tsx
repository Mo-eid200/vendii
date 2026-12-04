"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronRight, Eye, Pencil, Plus, RefreshCw, SlidersHorizontal } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { DynamicForm } from "@/components/DynamicForm";
import { RecordDrawer } from "@/components/admin/RecordDrawer";
import { Badge, useToast } from "@/components/admin/ui";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { findResource, useAdminMeta, type Row } from "@/lib/admin";
import { pick } from "@/lib/format";
import type { I18nLabel, UiSchemaForTx } from "@/lib/types";

interface Node extends Row {
  id: string; sector_key: string; parent_id: string | null; slug: string; path: string; depth: number; name_i18n: I18nLabel;
  is_active: boolean; is_leaf: boolean; current_schema_version: number | null; own_attributes: number;
  active_listings: number; transaction_types: string[];
}

/** The category tree with everything a category needs one click away: edit, add child, attributes,
 *  transaction types, live preview of the seller form, publish. */
export default function CatalogPage() {
  const t = useTranslations("admin");
  const locale = useLocale();
  const toast = useToast();
  const qc = useQueryClient();
  const meta = useAdminMeta();
  const tree = useQuery({ queryKey: ["admin-tree"], queryFn: () => api<Node[]>("/v1/admin/catalog/tree") });
  const [openKey, setOpenKey] = useState<string | null | undefined>(undefined);
  const [preset, setPreset] = useState<Record<string, unknown> | undefined>();
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [preview, setPreview] = useState<{ node: Node; ui: Record<string, UiSchemaForTx> | null; error?: string } | null>(null);
  const categories = findResource(meta.data, "categories");

  const visible = useMemo(() => (tree.data ?? []).filter((n) => {
    for (const c of collapsed) if (n.path.startsWith(c + ".")) return false;
    return true;
  }), [tree.data, collapsed]);
  const hasChildren = (n: Node) => (tree.data ?? []).some((x) => x.parent_id === n.id);

  async function publishAll() {
    try {
      const out = await api<{ published: Record<string, number>; errors: Record<string, string> }>(
        "/v1/admin/catalog/publish-all", { method: "POST" });
      const pub = Object.entries(out.published);
      toast(pub.length ? t("published", { list: pub.map(([p, v]) => `${p} v${v}`).join(", ") }) : t("saved"), "info");
      const err = Object.entries(out.errors);
      if (err.length) toast(t("publishErrors", { list: err.map(([p, e]) => `${p}: ${e}`).join("\n") }), "error");
      await qc.invalidateQueries({ queryKey: ["admin-tree"] });
    } catch (e) {
      toast(e instanceof ApiError ? e.problem.title : "error", "error");
    }
  }

  async function showPreview(node: Node) {
    const out = await api<{ ok: boolean; error?: string; ui_schema?: { by_transaction_type: Record<string, UiSchemaForTx> } }>(
      `/v1/admin/catalog/categories/${node.id}/preview`);
    setPreview({ node, ui: out.ok ? out.ui_schema!.by_transaction_type : null, error: out.error });
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="me-auto text-2xl font-extrabold">{t("catalogTree")}</h1>
        {categories?.can_create && (
          <button className="btn-outline h-10" onClick={() => { setPreset(undefined); setOpenKey(null); }}><Plus size={16} /> {t("new")}</button>
        )}
        {categories?.can_update && <button className="btn-primary h-10" onClick={() => void publishAll()}><RefreshCw size={16} /> {t("publishAll")}</button>}
      </div>

      <div className="card divide-y divide-line">
        {visible.map((n) => (
          <div key={n.id} className={`flex flex-wrap items-center gap-2 px-3 py-2 ${n.is_active ? "" : "opacity-50"}`}
               style={{ paddingInlineStart: `${0.75 + (n.depth - 1) * 1.5}rem` }}>
            <button className={`h-6 w-6 ${hasChildren(n) ? "" : "invisible"}`} aria-label="toggle"
                    onClick={() => setCollapsed((c) => { const x = new Set(c); x.has(n.path) ? x.delete(n.path) : x.add(n.path); return x; })}>
              <ChevronRight size={16} className={`transition ${collapsed.has(n.path) ? "rtl:rotate-180" : "rotate-90"}`} />
            </button>
            <span className="font-semibold">{pick(n.name_i18n, locale)}</span>
            <code className="text-xs text-ink-faint" dir="ltr">{n.path}</code>
            {n.is_leaf && <Badge tone="ok">leaf</Badge>}
            {n.transaction_types.map((tx) => <Badge key={tx}>{tx}</Badge>)}
            {n.current_schema_version && <Badge>v{n.current_schema_version}</Badge>}
            <span className="me-auto text-xs text-ink-faint">{n.active_listings} {t("listings")}</span>
            <Link href={`/admin/r/category_attributes?f.category_id=${n.id}`} className="chip h-8" title={t("attributes")}>
              <SlidersHorizontal size={14} /> {t("attributes")} ({n.own_attributes})
            </Link>
            {n.is_leaf && (
              <Link href={`/admin/r/category_transaction_types?f.category_id=${n.id}`} className="chip h-8">tx</Link>
            )}
            {n.is_leaf && <button className="chip h-8" onClick={() => void showPreview(n)}><Eye size={14} /> {t("preview")}</button>}
            {categories?.can_create && (
              <button className="chip h-8" title={t("addChild")}
                      onClick={() => { setPreset({ sector_key: n.sector_key, parent_id: n.id, is_leaf: true }); setOpenKey(null); }}>
                <Plus size={14} />
              </button>
            )}
            <button className="chip h-8" onClick={() => { setPreset(undefined); setOpenKey(n._key); }} aria-label={t("edit")}><Pencil size={14} /></button>
          </div>
        ))}
      </div>

      {categories && openKey !== undefined && (
        <RecordDrawer res={categories} rowKey={openKey} preset={preset}
                      onClose={() => { setOpenKey(undefined); void qc.invalidateQueries({ queryKey: ["admin-tree"] }); }} />
      )}

      {preview && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" onMouseDown={(e) => e.target === e.currentTarget && setPreview(null)}>
          <div className="card max-h-[90vh] w-[min(760px,100%)] overflow-y-auto p-6">
            <div className="mb-4 flex items-center">
              <h2 className="me-auto text-xl font-bold">{t("preview")}: {pick(preview.node.name_i18n, locale)}</h2>
              <button className="btn-ghost" onClick={() => setPreview(null)}>×</button>
            </div>
            {preview.error && <p className="rounded-xl bg-danger-tint p-3 text-danger">{preview.error}</p>}
            {preview.ui && Object.entries(preview.ui).map(([tx, ui]) => (
              <section key={tx} className="mb-8">
                <Badge tone="ok">{tx}</Badge>
                <div className="mt-3"><DynamicForm ui={ui} values={{}} onChange={() => undefined} errors={{}} locale={locale} /></div>
              </section>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
