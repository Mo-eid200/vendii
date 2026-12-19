"use client";

import { Check, CircleDollarSign, FileText, FileUp, Handshake, Loader2, Send, ShieldCheck, Trash2, UserRound, X } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { formatMoney, formatPercent, fromMinor, relativeTime, toMinor } from "@/lib/format";
import { mediaUrl, uploadMedia } from "@/lib/media";
import type { MediationCase, MediationMessage, MediationStage } from "@/lib/types";

export const STEPS: MediationStage[] = ["documents", "terms", "contract", "handover"];
export const TONE: Record<string, string> = {
  requested: "bg-signal-tint text-ink", active: "bg-cobalt-tint text-cobalt", completed: "bg-trust-tint text-trust",
  declined: "bg-danger-tint text-danger", cancelled: "bg-canvas text-ink-faint", expired: "bg-canvas text-ink-faint",
};
const ERRORS = new Set([
  "not_open", "not_active", "lapsed", "reason_needed", "fee_due", "reference_needed", "too_many_files", "already_shared",
  "bad_media", "not_yours", "not_mediator", "out_of_scope", "empty",
]);

/**
 * One mediation case, as each side sees it: where it stands, who is in it, the fee, the shared papers and the
 * conversation. The buyer or tenant and the seller's side answer and cancel here; a VENDII mediator gets the desk
 * tools on top (assign, steps, fee, agreed price, complete, close). Nothing here takes or sends the property money.
 */
export function CaseView({ data, base, onChange }: { data: MediationCase; base: string; onChange: (c: MediationCase) => void }) {
  const t = useTranslations("mediation");
  const locale = useLocale();
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const staff = data.side === "staff";
  const money = (amount: number | null | undefined, currency: string | null | undefined) =>
    amount == null || !currency ? null : formatMoney({ amount, currency }, locale);

  async function call(path: string, method = "POST", body: unknown = {}) {
    setBusy(path);
    setError(null);
    try {
      onChange(await api<MediationCase>(`${base}${path}`, { method, body: method === "DELETE" ? undefined : body }));
      return true;
    } catch (err) {
      const c = err instanceof ApiError ? err.problem.code : undefined;
      setError(c && ERRORS.has(c) ? t(`errors.${c}`, { max: Number(err instanceof ApiError ? err.problem.details?.max ?? 0 : 0) })
        : err instanceof ApiError ? err.problem.title : t("errors.failed"));
      return false;
    } finally {
      setBusy(null);
    }
  }

  const cover = mediaUrl(data.listing.cover_key);
  const fee = money(data.fee.amount, data.fee.currency);
  const share = data.fee.percent != null ? t("fee.percent", { percent: formatPercent(data.fee.percent, locale), kind: data.kind }) : null;
  return (
    <div className="space-y-5">
      <header className="flex gap-4">
        {cover
          // eslint-disable-next-line @next/next/no-img-element
          ? <img src={cover} alt="" className="h-20 w-28 shrink-0 rounded-md object-cover" />
          : <div className="h-20 w-28 shrink-0 rounded-md bg-ink/5" />}
        <div className="min-w-0 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${TONE[data.status]}`}>{t(`status.${data.status}`)}</span>
            <span className="text-xs text-ink-faint tabular">{t("caseCode", { code: data.code })}</span>
          </div>
          <Link href={`/l/${data.listing.code}`} className="block truncate text-lg font-bold hover:underline" dir="auto">{data.listing.title}</Link>
          <p className="text-sm text-ink-soft">
            {t(`kind.${data.kind}`)}{data.listing.area ? ` · ${data.listing.area}` : ""}
            {money(data.price.amount, data.price.currency) ? ` · ${money(data.price.amount, data.price.currency)}` : ""}
          </p>
        </div>
      </header>

      {data.status !== "requested" && <Stepper stage={data.stage} done={data.status === "completed"} />}

      <p className="flex items-start gap-2 rounded-[var(--radius-card)] bg-cobalt-tint p-3 text-sm text-ink">
        <ShieldCheck size={16} className="mt-0.5 shrink-0 text-cobalt" /> {t("promise")}
      </p>

      <dl className="grid gap-3 text-sm sm:grid-cols-2">
        <Fact label={t(data.kind === "sale" ? "party.buyer" : "party.tenant")} value={data.client.name} />
        <Fact label={t(data.kind === "sale" ? "party.seller" : "party.landlord")} value={data.owner.name} />
        {data.broker && <Fact label={t("party.broker")} value={data.broker.name} />}
        <Fact label={t("party.mediator")} value={data.mediator?.name ?? t("party.notYet")} />
        <Fact label={t("fee.label")} value={fee ? `${fee}${share ? ` (${share})` : ""} · ${t(`fee.paidBy.${data.fee.paid_by}`)}` : null}
              extra={<span className={`ms-2 rounded-full px-2 py-0.5 text-xs font-semibold ${data.fee.status === "due" ? "bg-signal-tint" : "bg-trust-tint text-trust"}`}>
                {t(`fee.status.${data.fee.status}`)}</span>} />
        {data.agreed_amount != null && <Fact label={t("agreed.label")} value={money(data.agreed_amount, data.price.currency)} />}
        {data.status === "requested" && (
          <Fact label={t("respondBy")} value={new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" }).format(new Date(data.respond_by))} />
        )}
        {data.close_reason && <Fact label={t(`closedBy.${data.closed_by ?? "system"}`)} value={data.close_reason} />}
      </dl>

      {error && <p role="alert" className="rounded-md bg-danger-tint p-3 text-sm text-danger">{error}</p>}

      <PartyActions data={data} busy={busy} call={call} />
      {staff && <DeskTools data={data} busy={busy} call={call} />}

      <Documents data={data} base={base} busy={busy} call={call} onChange={onChange} />
      <Conversation data={data} call={call} busy={busy} />
    </div>
  );
}

function Fact({ label, value, extra }: { label: string; value: string | null | undefined; extra?: ReactNode }) {
  return (
    <div className="rounded-md border border-line p-3">
      <dt className="text-xs text-ink-faint">{label}</dt>
      <dd className="mt-0.5 flex flex-wrap items-center font-semibold" dir="auto">{value ?? "—"}{extra}</dd>
    </div>
  );
}

export function Stepper({ stage, done }: { stage: MediationStage; done: boolean }) {
  const t = useTranslations("mediation");
  const at = done ? STEPS.length : Math.max(0, STEPS.indexOf(stage));
  return (
    <ol className="grid grid-cols-4 gap-1" aria-label={t("stepsLabel")}>
      {STEPS.map((s, i) => {
        const state = i < at ? "done" : i === at && !done ? "now" : "later";
        return (
          <li key={s} aria-current={state === "now" ? "step" : undefined} className="space-y-1">
            <div className={`h-1.5 rounded-full ${state === "done" ? "bg-trust" : state === "now" ? "bg-cobalt" : "bg-line"}`} />
            <p className={`text-xs ${state === "now" ? "font-semibold text-ink" : "text-ink-soft"}`}>{t(`stage.${s}`)}</p>
          </li>
        );
      })}
    </ol>
  );
}

type Call = (path: string, method?: string, body?: unknown) => Promise<boolean>;

function PartyActions({ data, busy, call }: { data: MediationCase; busy: string | null; call: Call }) {
  const t = useTranslations("mediation");
  const [asking, setAsking] = useState<"decline" | "cancel" | null>(null);
  const [reason, setReason] = useState("");
  if (!data.can.accept && !data.can.decline && !data.can.cancel) return null;
  const needsReason = asking === "cancel" && data.status === "active";

  async function confirm(e: FormEvent) {
    e.preventDefault();
    if (!asking) return;
    if (await call(`/${asking}`, "POST", { reason: reason.trim() || null })) {
      setAsking(null);
      setReason("");
    }
  }

  return (
    <div className="space-y-3">
      {data.can.accept && <p className="text-sm text-ink-soft">{t("answer.hint")}</p>}
      <div className="flex flex-wrap gap-2">
        {data.can.accept && (
          <button className="btn-primary" disabled={busy !== null} onClick={() => void call("/accept")}>
            {busy === "/accept" ? <Loader2 size={16} className="animate-spin" /> : <Check size={16} />} {t("answer.accept")}
          </button>
        )}
        {data.can.decline && <button className="btn btn-ghost" disabled={busy !== null} onClick={() => setAsking("decline")}><X size={16} /> {t("answer.decline")}</button>}
        {data.can.cancel && !data.can.decline && (
          <button className="btn btn-ghost text-danger" disabled={busy !== null} onClick={() => setAsking("cancel")}>{t("cancel.cta")}</button>
        )}
      </div>
      {asking && (
        <form onSubmit={confirm} className="space-y-2 rounded-[var(--radius-card)] border border-line p-3">
          <label className="label" htmlFor="md-reason">{t(needsReason ? "cancel.reasonRequired" : "reasonOptional")}</label>
          <textarea id="md-reason" className="field min-h-20" maxLength={500} value={reason} required={needsReason}
                    onChange={(e) => setReason(e.target.value)} />
          <div className="flex gap-2">
            <button className="btn-primary" disabled={busy !== null || (needsReason && !reason.trim())}>
              {t(asking === "decline" ? "answer.confirmDecline" : "cancel.confirm")}
            </button>
            <button type="button" className="btn btn-ghost" onClick={() => setAsking(null)}>{t("back")}</button>
          </div>
        </form>
      )}
    </div>
  );
}

function DeskTools({ data, busy, call }: { data: MediationCase; busy: string | null; call: Call }) {
  const t = useTranslations("mediation");
  const open = data.status === "requested" || data.status === "active";
  const currency = data.price.currency ?? data.fee.currency;
  const [who, setWho] = useState("");
  const [feeStatus, setFeeStatus] = useState(data.fee.status);
  const [reference, setReference] = useState(data.fee.reference ?? "");
  const [agreed, setAgreed] = useState(data.agreed_amount != null ? fromMinor(data.agreed_amount, currency) : "");
  const [closing, setClosing] = useState(false);
  const [reason, setReason] = useState("");
  const [bad, setBad] = useState<string | null>(null);
  useEffect(() => { setFeeStatus(data.fee.status); setReference(data.fee.reference ?? ""); }, [data.fee.status, data.fee.reference]);
  if (!open) return null;

  return (
    <section className="space-y-4 rounded-[var(--radius-card)] border border-cobalt/40 p-4">
      <h3 className="flex items-center gap-2 font-bold"><Handshake size={18} className="text-cobalt" /> {t("desk.tools")}</h3>

      <div className="flex flex-wrap items-end gap-2">
        <div className="min-w-48 flex-1">
          <label className="label" htmlFor="md-assign">{t("desk.assignTo")}</label>
          <select id="md-assign" className="field" value={who} onChange={(e) => setWho(e.target.value)}>
            <option value="">{t("desk.me")}</option>
            {data.staff?.filter((p) => !p.me).map((p) => <option key={p.user_id} value={p.user_id}>{p.name ?? p.user_id}</option>)}
          </select>
        </div>
        <button className="btn border border-line-strong" disabled={busy !== null}
                onClick={() => void call("/assign", "POST", { user_id: who || null })}><UserRound size={16} /> {t("desk.assign")}</button>
      </div>

      {data.status === "active" && (
        <>
          <div>
            <p className="label">{t("desk.moveTo")}</p>
            <div className="flex flex-wrap gap-2">
              {STEPS.map((s) => (
                <button key={s} className={`chip h-8 ${data.stage === s ? "chip-on" : ""}`} aria-pressed={data.stage === s}
                        disabled={busy !== null || data.stage === s} onClick={() => void call("/stage", "POST", { stage: s })}>
                  {t(`stage.${s}`)}
                </button>
              ))}
            </div>
          </div>

          <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => {
            e.preventDefault();
            setBad(null);
            const amount = agreed.trim() ? toMinor(agreed, currency) : null;
            if (agreed.trim() && amount === null) return setBad(t("agreed.bad"));
            void call("/agreed", "POST", { amount });
          }}>
            <div className="min-w-48 flex-1">
              <label className="label" htmlFor="md-agreed">{t("agreed.input", { currency })}</label>
              <input id="md-agreed" className="field tabular" inputMode="decimal" value={agreed} onChange={(e) => setAgreed(e.target.value)} />
            </div>
            <button className="btn border border-line-strong" disabled={busy !== null}>{t("agreed.save")}</button>
          </form>
          {bad && <p className="text-sm text-danger">{bad}</p>}
        </>
      )}

      <form className="space-y-2" onSubmit={(e) => {
        e.preventDefault();
        void call("/fee", "POST", { status: feeStatus, reference: reference.trim() || null });
      }}>
        <p className="label flex items-center gap-1.5"><CircleDollarSign size={15} /> {t("fee.record")}</p>
        <div className="flex flex-wrap gap-2">
          {(["due", "paid", "waived"] as const).map((s) => (
            <button type="button" key={s} className={`chip h-8 ${feeStatus === s ? "chip-on" : ""}`} aria-pressed={feeStatus === s}
                    onClick={() => setFeeStatus(s)}>{t(`fee.status.${s}`)}</button>
          ))}
        </div>
        {feeStatus !== "due" && (
          <input className="field" maxLength={120} required value={reference} onChange={(e) => setReference(e.target.value)}
                 placeholder={t(feeStatus === "paid" ? "fee.receipt" : "fee.waiveReason")} aria-label={t(feeStatus === "paid" ? "fee.receipt" : "fee.waiveReason")} />
        )}
        <button className="btn border border-line-strong" disabled={busy !== null}>{t("fee.save")}</button>
      </form>

      <div className="flex flex-wrap gap-2 border-t border-line pt-4">
        {data.status === "active" && (
          <button className="btn-primary" disabled={busy !== null || data.fee.status === "due"} title={data.fee.status === "due" ? t("errors.fee_due") : undefined}
                  onClick={() => void call("/complete")}>
            <Check size={16} /> {t("desk.complete")}
          </button>
        )}
        <button className="btn btn-ghost text-danger" disabled={busy !== null} onClick={() => setClosing((v) => !v)}>{t("desk.close")}</button>
      </div>
      {data.status === "active" && data.fee.status === "due" && <p className="text-xs text-ink-soft">{t("errors.fee_due")}</p>}
      {closing && (
        <form className="space-y-2" onSubmit={async (e) => {
          e.preventDefault();
          if (await call("/close", "POST", { reason: reason.trim() })) setClosing(false);
        }}>
          <label className="label" htmlFor="md-close">{t("desk.closeReason")}</label>
          <textarea id="md-close" className="field min-h-20" maxLength={500} required value={reason} onChange={(e) => setReason(e.target.value)} />
          <button className="btn-primary" disabled={busy !== null || !reason.trim()}>{t("desk.confirmClose")}</button>
        </form>
      )}
    </section>
  );
}

function Documents({ data, base, busy, call, onChange }: {
  data: MediationCase; base: string; busy: string | null; call: Call; onChange: (c: MediationCase) => void;
}) {
  const t = useTranslations("mediation");
  const file = useRef<HTMLInputElement>(null);
  const [label, setLabel] = useState("");
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const docs = data.documents ?? [];
  const open = data.status === "requested" || data.status === "active";

  async function upload(e: FormEvent) {
    e.preventDefault();
    const f = file.current?.files?.[0];
    if (!f || !label.trim()) return;
    setUploading(true);
    setError(null);
    try {
      const image = f.type.startsWith("image/");
      const up = await uploadMedia(f, image ? "image" : "document", f.type, api, "deal_document");
      onChange(await api<MediationCase>(`${base}/documents`, { method: "POST", body: { asset_id: up.asset_id, label: label.trim() } }));
      setLabel("");
      if (file.current) file.current.value = "";
    } catch (err) {
      const c = err instanceof ApiError ? err.problem.code : undefined;
      setError(c && ERRORS.has(c) ? t(`errors.${c}`, { max: 30 }) : t("docs.uploadFailed"));
    } finally {
      setUploading(false);
    }
  }

  return (
    <section className="space-y-3">
      <h3 className="font-bold">{t("docs.title")}</h3>
      <p className="text-xs text-ink-soft">{t("docs.private")}</p>
      {docs.length === 0 && <p className="text-sm text-ink-faint">{t("docs.none")}</p>}
      <ul className="grid gap-2 sm:grid-cols-2">
        {docs.map((d) => (
          <li key={d.id} className="flex items-center gap-3 rounded-md border border-line p-2">
            {d.thumb
              // eslint-disable-next-line @next/next/no-img-element
              ? <img src={d.thumb} alt="" className="h-10 w-10 rounded object-cover" />
              : <FileText size={22} className="mx-2 shrink-0 text-cobalt" />}
            <div className="min-w-0 flex-1">
              <a href={d.url} target="_blank" rel="noreferrer noopener" className="block truncate text-sm font-semibold hover:underline" dir="auto">{d.label}</a>
              <p className="text-xs text-ink-faint">{t(`docs.from.${d.side}`)}</p>
            </div>
            {d.mine && open && (
              <button className="btn btn-ghost h-8 px-2" aria-label={t("docs.remove", { label: d.label })} disabled={busy !== null}
                      onClick={() => void call(`/documents/${d.id}`, "DELETE")}><Trash2 size={15} /></button>
            )}
          </li>
        ))}
      </ul>
      {data.can.upload && (
        <form onSubmit={upload} className="flex flex-wrap items-end gap-2">
          <div className="min-w-40 flex-1">
            <label className="label" htmlFor="md-doc-label">{t("docs.label")}</label>
            <input id="md-doc-label" className="field" maxLength={120} required value={label} onChange={(e) => setLabel(e.target.value)}
                   placeholder={t("docs.labelHint")} />
          </div>
          <input ref={file} type="file" required accept="application/pdf,image/jpeg,image/png,image/webp,image/heic"
                 className="text-sm" aria-label={t("docs.file")} />
          <button className="btn border border-line-strong" disabled={uploading}>
            {uploading ? <Loader2 size={16} className="animate-spin" /> : <FileUp size={16} />} {t("docs.add")}
          </button>
        </form>
      )}
      {error && <p role="alert" className="text-sm text-danger">{error}</p>}
    </section>
  );
}

function Conversation({ data, call, busy }: { data: MediationCase; call: Call; busy: string | null }) {
  const t = useTranslations("mediation");
  const locale = useLocale();
  const [body, setBody] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const count = data.messages?.length ?? 0;
  useEffect(() => { end.current?.scrollIntoView({ block: "nearest" }); }, [count]);

  return (
    <section className="space-y-3">
      <h3 className="font-bold">{t("chat.title")}</h3>
      <div className="max-h-[28rem] space-y-2 overflow-y-auto rounded-[var(--radius-card)] border border-line bg-canvas p-3">
        {(data.messages ?? []).map((m) => <Line key={m.id} m={m} kind={data.kind} locale={locale} />)}
        <div ref={end} />
      </div>
      {data.can.message ? (
        <form className="flex items-end gap-2" onSubmit={async (e) => {
          e.preventDefault();
          if (body.trim() && await call("/messages", "POST", { body: body.trim() })) setBody("");
        }}>
          <textarea className="field min-h-12 flex-1" maxLength={4000} value={body} aria-label={t("chat.write")} placeholder={t("chat.write")}
                    onChange={(e) => setBody(e.target.value)} />
          <button className="btn-primary h-12" disabled={busy !== null || !body.trim()} aria-label={t("chat.send")}>
            {busy === "/messages" ? <Loader2 size={16} className="animate-spin" /> : <Send size={16} />}
          </button>
        </form>
      ) : <p className="text-sm text-ink-faint">{t("chat.closed")}</p>}
    </section>
  );
}

function Line({ m, kind, locale }: { m: MediationMessage; kind: "sale" | "rent"; locale: string }) {
  const t = useTranslations("mediation");
  const when = relativeTime(m.created_at, locale);
  if (m.side === "system") {
    const p = m.params ?? {};
    const amount = typeof p.amount === "number" && typeof p.currency === "string" ? formatMoney({ amount: p.amount, currency: p.currency }, locale) : null;
    return (
      <p className="text-center text-xs text-ink-soft">
        {t(`events.${m.event ?? "unknown"}`, {
          by: String(p.by ?? "system"), side: String(p.side ?? "staff"), label: String(p.label ?? ""),
          to: p.to ? t(`stage.${String(p.to)}`) : "", amount: amount ?? "—", kind,
        })} · {when}
      </p>
    );
  }
  return (
    <div className={`flex ${m.mine ? "justify-end" : "justify-start"}`}>
      <div className={`max-w-[85%] rounded-2xl px-3 py-2 text-sm ${m.mine ? "bg-cobalt text-on-cobalt" : m.side === "staff" ? "bg-trust-tint" : "bg-surface border border-line"}`}>
        {!m.mine && <p className="text-xs font-semibold opacity-80">{m.author ?? "—"} · {t(`chat.side.${m.side}`, { kind })}</p>}
        <p className="whitespace-pre-wrap break-words" dir="auto">{m.body}</p>
        <p className="mt-0.5 text-end text-[11px] opacity-70">{when}</p>
      </div>
    </div>
  );
}
