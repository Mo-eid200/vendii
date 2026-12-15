"use client";

import { useQuery } from "@tanstack/react-query";
import { FileMinus2, FileText, ReceiptText, Search } from "lucide-react";
import { useFormatter, useLocale, useTranslations } from "next-intl";
import { useDeferredValue, useState } from "react";
import { ProblemNote } from "@/components/billing/bits";
import type { Invoice } from "@/components/billing/InvoiceDoc";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { formatMoney } from "@/lib/format";

interface MonthSum { currency: string; total: number; vat: number; invoices: number; credit_notes: number }

/** Finance: every invoice and credit note the platform issued, searchable, with this month's totals. */
export default function AdminInvoicesPage() {
  const t = useTranslations("invoices");
  const locale = useLocale();
  const f = useFormatter();
  const [q, setQ] = useState("");
  const [test, setTest] = useState(false);
  const dq = useDeferredValue(q.trim());
  const list = useQuery({
    queryKey: ["admin-invoices", dq, test],
    queryFn: () => api<{ items: Invoice[]; this_month: MonthSum[] }>(
      `/v1/admin/invoices?${new URLSearchParams({ ...(dq ? { q: dq } : {}), test: String(test) })}`),
  });
  const money = (amount: number, currency: string) => formatMoney({ amount, currency }, locale) ?? "";

  return (
    <div className="space-y-6">
      <header>
        <h1 className="flex items-center gap-2 font-display text-2xl font-bold"><ReceiptText size={22} /> {t("adminTitle")}</h1>
        <p className="mt-1 text-sm text-ink-soft">{t("adminSubtitle")}</p>
      </header>

      <div className="grid gap-3 sm:grid-cols-3">
        {(list.data?.this_month.length ? list.data.this_month : [null]).map((s, i) => (
          <div key={s?.currency ?? i} className="panel p-4 sm:col-span-3 lg:col-span-1">
            <p className="text-xs font-semibold uppercase tracking-wide text-ink-soft">{t("thisMonth")}{s ? ` · ${s.currency}` : ""}</p>
            <p className="mt-1 font-display text-2xl font-bold tabular-nums">{s ? money(s.total, s.currency) : "—"}</p>
            {s ? <p className="text-xs text-ink-soft">{t("monthLine", { vat: money(s.vat, s.currency), invoices: s.invoices, credits: s.credit_notes })}</p> : null}
          </div>
        ))}
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <label className="relative min-w-60 flex-1">
          <Search size={16} className="absolute start-3 top-1/2 -translate-y-1/2 text-ink-soft" />
          <input className="input w-full ps-9" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("searchHint")} />
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={test} onChange={(e) => setTest(e.target.checked)} /> {t("showTest")}
        </label>
      </div>

      <section className="panel overflow-x-auto">
        {list.isLoading ? <div className="skeleton h-40" /> : null}
        <ProblemNote error={list.error} fallback={t("loadFailed")} />
        {list.data && list.data.items.length === 0 ? <p className="p-8 text-center text-sm text-ink-soft">{t("emptyAdmin")}</p> : null}
        {list.data && list.data.items.length > 0 ? (
          <table className="w-full min-w-[640px] text-sm">
            <thead>
              <tr className="border-b border-ink/10 text-xs uppercase tracking-wide text-ink-soft">
                <th className="px-4 py-2 text-start">{t("number")}</th>
                <th className="px-4 py-2 text-start">{t("billedTo")}</th>
                <th className="px-4 py-2 text-start">{t("issued")}</th>
                <th className="px-4 py-2 text-end">{t("vatShort")}</th>
                <th className="px-4 py-2 text-end">{t("total")}</th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((i) => (
                <tr key={i.id} className="border-b border-ink/5 hover:bg-ink/[0.03]">
                  <td className="px-4 py-2.5">
                    <Link href={`/admin/invoices/${i.id}`} className="flex items-center gap-2 font-mono font-semibold hover:text-cobalt">
                      {i.kind === "credit_note" ? <FileMinus2 size={15} className="text-rose-600" /> : <FileText size={15} className="text-cobalt" />}
                      {i.number}
                    </Link>
                  </td>
                  <td className="px-4 py-2.5">
                    <p className="truncate">{i.buyer.name || "—"}</p>
                    <p className="truncate text-xs text-ink-soft" dir="ltr">{i.buyer.email}</p>
                  </td>
                  <td className="px-4 py-2.5 text-ink-soft">{f.dateTime(new Date(i.issued_at), { dateStyle: "medium" })}</td>
                  <td className="px-4 py-2.5 text-end tabular-nums text-ink-soft">{money(i.vat_amount, i.currency)}</td>
                  <td className="px-4 py-2.5 text-end font-semibold tabular-nums">{money(i.total, i.currency)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : null}
      </section>
    </div>
  );
}
