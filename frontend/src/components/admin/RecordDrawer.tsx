"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Trash2, X } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { AdminAction, AdminResource, Row, WriteResponse } from "@/lib/admin";
import { pick } from "@/lib/format";
import { Cell } from "./Cell";
import { FieldInput } from "./FieldInput";
import { ConfirmDialog, useToast } from "./ui";

/** Side panel for one record: create, edit, run actions, delete. Sends only changed fields. */
export function RecordDrawer({ res, rowKey, preset, onClose: close }: {
  res: AdminResource; rowKey: string | null; preset?: Record<string, unknown>; onClose(): void;
}) {
  // Slide out before unmounting: the parent's onClose runs once the exit animation has finished.
  const [leaving, setLeaving] = useState(false);
  const onClose = () => {
    if (leaving) return;
    setLeaving(true);
    setTimeout(close, window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 220);
  };
  const state = leaving ? "closed" : "open";
  const t = useTranslations("admin");
  const te = useTranslations("errors");
  const locale = useLocale();
  const toast = useToast();
  const qc = useQueryClient();
  const creating = rowKey === null;
  const record = useQuery({
    queryKey: ["admin-row", res.key, rowKey],
    queryFn: () => api<Row>(`/v1/admin/r/${res.key}/${rowKey}`),
    enabled: !creating,
  });
  const original = useMemo<Record<string, unknown>>(() => (creating ? preset ?? {} : record.data ?? {}), [creating, preset, record.data]);
  const [draft, setDraft] = useState<Record<string, unknown>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState<{ kind: "delete" } | { kind: "action"; action: AdminAction } | null>(null);
  useEffect(() => { setDraft(creating ? { ...(preset ?? {}) } : {}); setErrors({}); }, [rowKey, creating, preset]);

  const values = { ...original, ...draft };
  const editable = creating ? res.can_create : res.can_update;
  const isLocked = (f: AdminResource["fields"][number]) => f.readonly || !editable || (!creating && f.create_only);
  const visible = res.fields.filter((f) => !(creating && f.readonly));

  function reportCatalog(out: WriteResponse["catalog"] | null | undefined) {
    if (!out) return;
    const pub = Object.entries(out.published);
    const err = Object.entries(out.errors);
    if (pub.length) toast(t("published", { list: pub.map(([p, v]) => `${p} v${v}`).join(", ") }), "info");
    if (err.length) toast(t("publishErrors", { list: err.map(([p, e]) => `${p}: ${e}`).join("\n") }), "error");
  }

  async function save() {
    setBusy(true);
    setErrors({});
    try {
      const body = creating
        ? Object.fromEntries(Object.entries(draft).filter(([, v]) => v !== "" && v !== null && v !== undefined))
        : draft;
      const out = creating
        ? await api<WriteResponse>(`/v1/admin/r/${res.key}`, { method: "POST", body })
        : await api<WriteResponse>(`/v1/admin/r/${res.key}/${rowKey}`, { method: "PATCH", body });
      toast(t("saved"));
      reportCatalog(out.catalog);
      await qc.invalidateQueries({ queryKey: ["admin-list", res.key] });
      await qc.invalidateQueries({ queryKey: ["admin-row", res.key] });
      if (res.key.startsWith("categor") || res.key.startsWith("attribute")) await qc.invalidateQueries({ queryKey: ["admin-tree"] });
      onClose();
    } catch (e) {
      if (e instanceof ApiError) {
        setErrors(Object.fromEntries((e.problem.details?.fields ?? []).map((f) => [f.field, te.has(f.code) ? te(f.code) : f.message])));
        toast(e.problem.title, "error");
      } else toast(te("generic"), "error");
    } finally {
      setBusy(false);
    }
  }

  async function execAction(action: AdminAction, reason?: string) {
    if (!rowKey) return;
    setBusy(true);
    try {
      const out = await api<{ result: string }>(`/v1/admin/r/${res.key}/${rowKey}/actions/${action.key}`, {
        method: "POST", body: { reason },
      });
      toast(`${pick(action.label, locale)}: ${out.result}`);
      await qc.invalidateQueries({ queryKey: ["admin-row", res.key, rowKey] });
      await qc.invalidateQueries({ queryKey: ["admin-list", res.key] });
      await qc.invalidateQueries({ queryKey: ["admin-queue"] });
    } catch (e) {
      toast(e instanceof ApiError ? e.problem.title : te("generic"), "error");
    } finally {
      setBusy(false);
    }
  }

  async function runConfirmed(reason?: string) {
    const c = confirm;
    setConfirm(null);
    if (!c || !rowKey) return;
    if (c.kind === "action") return execAction(c.action, reason);
    setBusy(true);
    try {
      const out = await api<{ catalog: WriteResponse["catalog"] }>(`/v1/admin/r/${res.key}/${rowKey}`, { method: "DELETE" });
      toast(t("deleted"));
      reportCatalog(out.catalog);
      await qc.invalidateQueries({ queryKey: ["admin-list", res.key] });
      onClose();
    } catch (e) {
      toast(e instanceof ApiError ? e.problem.title : te("generic"), "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div data-state={state} className="motion-fade fixed inset-0 z-50 flex justify-end bg-black/30 backdrop-blur-[2px]"
         onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <aside data-state={state} className="motion-drawer flex h-full w-[min(640px,100vw)] flex-col bg-paper shadow-2xl" role="dialog" aria-modal="true"
             aria-label={pick(res.title, locale)}>
        <header className="flex items-center gap-3 border-b border-line bg-card px-5 py-4">
          <div className="me-auto min-w-0">
            <p className="text-xs font-semibold text-ink-faint">{pick(res.title, locale)}</p>
            <h2 className="truncate text-lg font-bold">{creating ? t("new") : t("edit")}</h2>
          </div>
          {!creating && (
            <button className="btn-ghost h-9 w-9 p-0" title={t("copyKey")}
                    onClick={() => void navigator.clipboard.writeText(String(values[res.pk[0]!] ?? rowKey))}><Copy size={16} /></button>
          )}
          <button className="btn-ghost h-9 w-9 p-0" onClick={onClose} aria-label={t("cancel")}><X size={18} /></button>
        </header>

        {!creating && res.actions.length > 0 && (
          <div className="flex flex-wrap gap-2 border-b border-line bg-card px-5 py-3">
            {res.actions.map((a) => (
              <button key={a.key} disabled={busy}
                      onClick={() => (a.confirm || a.needs_reason ? setConfirm({ kind: "action", action: a }) : void execAction(a))}
                      className={`chip ${a.danger ? "border-danger/40 text-danger" : ""}`}>{pick(a.label, locale)}</button>
            ))}
          </div>
        )}

        <form className="flex-1 space-y-4 overflow-y-auto px-5 py-5" onSubmit={(e) => { e.preventDefault(); void save(); }}>
          {res.description && <p className="rounded-xl bg-brand-tint p-3 text-sm">{pick(res.description, locale)}</p>}
          {!creating && record.isLoading && <p className="text-ink-faint">…</p>}
          {visible.map((f) =>
            isLocked(f) && !creating ? (
              <div key={f.name}>
                <p className="label">{pick(f.label, locale)}</p>
                <div className="min-h-6 text-[15px]"><Cell field={f} value={values[f.name]} locale={locale} full /></div>
              </div>
            ) : (
              <FieldInput key={f.name} field={f} value={values[f.name]} locale={locale} disabled={isLocked(f)} error={errors[f.name]}
                          onChange={(v) => setDraft((d) => ({ ...d, [f.name]: v }))} />
            ),
          )}
          <button type="submit" className="hidden" />
        </form>

        <footer className="flex items-center gap-2 border-t border-line bg-card px-5 py-3">
          {!creating && res.can_delete && (
            <button className="btn-ghost text-danger" disabled={busy} onClick={() => setConfirm({ kind: "delete" })}>
              <Trash2 size={16} /> {res.soft_delete ? t("deactivate") : t("delete")}
            </button>
          )}
          <span className="me-auto" />
          <button className="btn-ghost" onClick={onClose}>{t("cancel")}</button>
          {editable && (
            <button className="btn-primary" disabled={busy || (!creating && Object.keys(draft).length === 0)} onClick={() => void save()}>
              {t("save")}
            </button>
          )}
        </footer>
      </aside>

      <ConfirmDialog
        open={confirm !== null}
        title={confirm?.kind === "action" ? pick(confirm.action.label, locale) : res.soft_delete ? t("deactivate") : t("delete")}
        body={confirm?.kind === "delete" ? t(res.soft_delete ? "deactivateConfirm" : "deleteConfirm", { n: 1 }) : undefined}
        confirmLabel={t("confirm")} cancelLabel={t("cancel")}
        danger={confirm?.kind === "delete" || (confirm?.kind === "action" && confirm.action.danger)}
        askReason={confirm?.kind === "action" && confirm.action.needs_reason} reasonLabel={t("reason")}
        onConfirm={(r) => void runConfirmed(r)} onClose={() => setConfirm(null)} />
    </div>
  );

}
