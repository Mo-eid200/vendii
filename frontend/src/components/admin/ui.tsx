"use client";

import { X } from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";

/* ---------- toasts ---------- */

type Toast = { id: number; text: string; tone: "ok" | "error" | "info" };
const ToastCtx = createContext<(text: string, tone?: Toast["tone"]) => void>(() => undefined);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const push = useCallback((text: string, tone: Toast["tone"] = "ok") => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t, { id, text, tone }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), tone === "error" ? 9000 : 4500);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="fixed bottom-4 end-4 z-[60] flex w-[min(420px,calc(100vw-2rem))] flex-col gap-2" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} role={t.tone === "error" ? "alert" : "status"}
               className={`card flex items-start gap-3 p-3.5 text-sm ${t.tone === "error" ? "border-s-4 border-danger" : t.tone === "info" ? "border-s-4 border-sun" : "border-s-4 border-brand"}`}>
            <p className="flex-1 whitespace-pre-line">{t.text}</p>
            <button onClick={() => setToasts((x) => x.filter((y) => y.id !== t.id))} aria-label="close"><X size={14} /></button>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

export const useToast = () => useContext(ToastCtx);

/* ---------- confirm / reason dialog ---------- */

export function ConfirmDialog({ open, title, body, confirmLabel, cancelLabel, danger, askReason, reasonLabel, onConfirm, onClose }: {
  open: boolean; title: string; body?: string; confirmLabel: string; cancelLabel: string; danger?: boolean;
  askReason?: boolean; reasonLabel?: string; onConfirm(reason?: string): void; onClose(): void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [reason, setReason] = useState("");
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) { setReason(""); d.showModal(); }
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog ref={ref} onClose={onClose} className="m-auto w-[min(460px,calc(100vw-2rem))] rounded-2xl bg-card p-0 text-ink shadow-2xl backdrop:bg-black/40">
      <form method="dialog" className="space-y-4 p-6" onSubmit={(e) => { e.preventDefault(); if (askReason && !reason.trim()) return; onConfirm(reason.trim() || undefined); }}>
        <h2 className="text-lg font-bold">{title}</h2>
        {body && <p className="text-sm text-ink-soft">{body}</p>}
        {askReason && (
          <div>
            <label className="label" htmlFor="reason">{reasonLabel}</label>
            <textarea id="reason" className="field h-24 py-2" value={reason} onChange={(e) => setReason(e.target.value)} required autoFocus />
          </div>
        )}
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-ghost" onClick={onClose}>{cancelLabel}</button>
          <button type="submit" className={danger ? "btn bg-danger text-white hover:opacity-90" : "btn-primary"}>{confirmLabel}</button>
        </div>
      </form>
    </dialog>
  );
}

export function Badge({ children, tone = "neutral" }: { children: ReactNode; tone?: "neutral" | "ok" | "warn" | "danger" }) {
  const cls = { neutral: "bg-black/5 text-ink-soft", ok: "bg-brand-tint text-brand-strong", warn: "bg-sun/25 text-ink",
                danger: "bg-danger-tint text-danger" }[tone];
  return <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-semibold ${cls}`}>{children}</span>;
}

const OK = new Set(["active", "approved", "published", "verified", "verified_manual", "verified_registry", "completed", "resolved", "confirmed", "ready", "captured", "succeeded"]);
const WARN = new Set(["pending", "pending_review", "in_review", "draft", "open", "assigned", "paused", "requested", "awaiting_payment", "under_offer", "reserved", "processing", "scheduled", "trialing", "pending_payment"]);
const BAD = new Set(["rejected", "suspended", "deleted", "failed", "cancelled", "expired", "hidden", "removed", "disputed", "closed", "restricted", "past_due", "high"]);

export function statusTone(v: string): "neutral" | "ok" | "warn" | "danger" {
  return OK.has(v) ? "ok" : WARN.has(v) ? "warn" : BAD.has(v) ? "danger" : "neutral";
}
