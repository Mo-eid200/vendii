"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, FileMinus2, FileText, Loader2, ReceiptText, Save } from "lucide-react";
import { useFormatter, useLocale, useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { ProblemNote } from "@/components/billing/bits";
import type { Invoice } from "@/components/billing/InvoiceDoc";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { formatMoney } from "@/lib/format";

interface Profile { legal_name: string | null; vat_number: string | null; address: string | null; city: string | null; country_code: string | null; email: string | null }
const FIELDS = ["legal_name", "vat_number", "address", "city", "country_code", "email"] as const;

/** Every invoice and credit note of the account in use, and the details printed on them. */
export default function InvoicesPage() {
  const t = useTranslations("invoices");
  const locale = useLocale();
  const f = useFormatter();
  const list = useQuery({ queryKey: ["my-invoices"], queryFn: () => api<{ items: Invoice[] }>("/v1/me/invoices") });

  return (
    <div className="space-y-8">
      <header>
        <h1 className="flex items-center gap-2 font-display text-2xl font-bold"><ReceiptText size={22} /> {t("title")}</h1>
        <p className="mt-1 text-sm text-ink-soft">{t("subtitle")}</p>
      </header>

      <section className="panel overflow-hidden">
        {list.isLoading ? <div className="skeleton h-40" /> : null}
        <ProblemNote error={list.error} fallback={t("loadFailed")} />
        {list.data && list.data.items.length === 0 ? (
          <p className="p-8 text-center text-sm text-ink-soft">{t("empty")}</p>
        ) : null}
        {list.data && list.data.items.length > 0 ? (
          <ul className="divide-y divide-ink/5">
            {list.data.items.map((i) => (
              <li key={i.id}>
                <Link href={`/account/invoices/${i.id}`} className="flex items-center gap-3 px-4 py-3 hover:bg-ink/[0.03]">
                  {i.kind === "credit_note" ? <FileMinus2 size={18} className="text-rose-600" /> : <FileText size={18} className="text-cobalt" />}
                  <div className="min-w-0 flex-1">
                    <p className="font-mono text-sm font-semibold">{i.number}</p>
                    <p className="truncate text-xs text-ink-soft">
                      {i.kind === "credit_note" ? t("creditNote") : t("invoice")} · {f.dateTime(new Date(i.issued_at), { dateStyle: "medium" })}
                      {i.ref_code ? ` · ${i.ref_code}` : ""}
                    </p>
                  </div>
                  {i.test ? <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[11px] font-semibold text-amber-800">{t("test")}</span> : null}
                  <span className="text-sm font-semibold tabular-nums">{formatMoney({ amount: i.total, currency: i.currency }, locale)}</span>
                </Link>
              </li>
            ))}
          </ul>
        ) : null}
      </section>

      <BillingDetails />
    </div>
  );
}

function BillingDetails() {
  const t = useTranslations("invoices");
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["billing-profile"], queryFn: () => api<Profile>("/v1/me/billing-profile") });
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    if (q.data) setDraft(Object.fromEntries(FIELDS.map((k) => [k, q.data[k] ?? ""])));
  }, [q.data]);

  async function save() {
    setBusy(true);
    setError(null);
    setSaved(false);
    try {
      const body = Object.fromEntries(FIELDS.map((k) => {
        const v = (draft[k] ?? "").trim();
        return [k, v ? (k === "country_code" ? v.toUpperCase() : v) : null];
      }));
      await api("/v1/me/billing-profile", { method: "PUT", body });
      await qc.invalidateQueries({ queryKey: ["billing-profile"] });
      setSaved(true);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel space-y-4 p-5">
      <div>
        <h2 className="font-display text-lg font-bold">{t("details")}</h2>
        <p className="text-sm text-ink-soft">{t("detailsHint")}</p>
      </div>
      {q.isLoading ? <div className="skeleton h-32" /> : (
        <div className="grid gap-3 sm:grid-cols-2">
          {FIELDS.map((k) => (
            <label key={k} className={k === "address" ? "sm:col-span-2" : ""}>
              <span className="mb-1 block text-xs font-semibold text-ink-soft">{t(`field.${k}`)}</span>
              <input className="input w-full" value={draft[k] ?? ""} maxLength={k === "country_code" ? 2 : 300}
                     type={k === "email" ? "email" : "text"} dir={k === "email" || k === "vat_number" ? "ltr" : undefined}
                     onChange={(e) => { setSaved(false); setDraft((d) => ({ ...d, [k]: e.target.value })); }} />
            </label>
          ))}
        </div>
      )}
      <ProblemNote error={error} fallback={t("saveFailed")} />
      <div className="flex items-center gap-3">
        <button type="button" className="btn-primary" disabled={busy || q.isLoading} onClick={save}>
          {busy ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />} {t("save")}
        </button>
        {saved ? <span className="flex items-center gap-1 text-sm text-emerald-700"><CheckCircle2 size={16} /> {t("saved")}</span> : null}
      </div>
      <p className="text-xs text-ink-soft">{t("detailsNote")}</p>
    </section>
  );
}
