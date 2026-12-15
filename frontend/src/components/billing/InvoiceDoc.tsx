"use client";

import { Printer } from "lucide-react";
import { useFormatter, useLocale, useTranslations } from "next-intl";
import { Logo } from "@/components/Logo";
import { formatMoney } from "@/lib/format";

export interface Party { name: string; vat_number?: string; address?: string; country?: string; email?: string }
export interface Invoice {
  id: string;
  number: string;
  kind: "invoice" | "credit_note";
  credit_for: string | null;
  ref_type: string;
  ref_code: string | null;
  currency: string;
  lines: { description: string; quantity: number; amount: number }[];
  subtotal: number;
  discount: number;
  net: number;
  vat_pct: number | string;
  vat_amount: number;
  total: number;
  seller: Party;
  buyer: Party;
  provider: string | null;
  test: boolean;
  issued_at: string;
}

/** One invoice or credit note, laid out as the paper document. Printing the page prints only this. */
export function InvoiceDoc({ inv }: { inv: Invoice }) {
  const t = useTranslations("invoices");
  const locale = useLocale();
  const f = useFormatter();
  const money = (amount: number) => formatMoney({ amount, currency: inv.currency }, locale) ?? "";
  const credit = inv.kind === "credit_note";

  return (
    <div>
      <style>{`@media print {
        @page { margin: 14mm; }
        body * { visibility: hidden !important; }
        #invoice-doc, #invoice-doc * { visibility: visible !important; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
        #invoice-doc { position: absolute; inset: 0 auto auto 0; width: 100%; border: 0 !important; box-shadow: none !important; }
      }`}</style>
      <div className="mb-4 flex justify-end print:hidden">
        <button type="button" onClick={() => window.print()} className="btn-primary">
          <Printer size={16} /> {t("print")}
        </button>
      </div>
      <article id="invoice-doc" className="panel space-y-8 bg-white p-6 text-ink sm:p-10">
        <header className="flex flex-wrap items-start justify-between gap-6">
          <div className="space-y-1">
            <Logo />
            <p className="pt-2 text-sm font-semibold">{inv.seller.name}</p>
            {inv.seller.vat_number ? <p className="text-xs text-ink-soft">{t("vatNo")}: {inv.seller.vat_number}</p> : null}
            {inv.seller.address ? <p className="text-xs text-ink-soft">{inv.seller.address}</p> : null}
            {inv.seller.email ? <p className="text-xs text-ink-soft">{inv.seller.email}</p> : null}
          </div>
          <div className="text-end">
            <h1 className="font-display text-2xl font-bold">{credit ? t("creditNote") : t("invoice")}</h1>
            <p className="mt-1 font-mono text-sm">{inv.number}</p>
            <p className="text-xs text-ink-soft">{t("issued")}: {f.dateTime(new Date(inv.issued_at), { dateStyle: "long" })}</p>
            {inv.ref_code ? <p className="text-xs text-ink-soft">{t("order")}: {inv.ref_code}</p> : null}
            {inv.test ? <p className="mt-2 inline-block rounded bg-amber-100 px-2 py-0.5 text-xs font-semibold text-amber-800">{t("testDoc")}</p> : null}
          </div>
        </header>

        <section className="rounded-xl bg-ink/[0.03] p-4">
          <p className="text-xs font-semibold uppercase tracking-wide text-ink-soft">{t("billedTo")}</p>
          <p className="mt-1 font-semibold">{inv.buyer.name || "—"}</p>
          {inv.buyer.vat_number ? <p className="text-sm text-ink-soft">{t("vatNo")}: {inv.buyer.vat_number}</p> : null}
          {inv.buyer.address ? <p className="text-sm text-ink-soft">{inv.buyer.address}{inv.buyer.country ? `, ${inv.buyer.country}` : ""}</p> : null}
          {inv.buyer.email ? <p className="text-sm text-ink-soft">{inv.buyer.email}</p> : null}
        </section>

        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-ink/10 text-start text-xs uppercase tracking-wide text-ink-soft">
              <th className="py-2 text-start font-semibold">{t("description")}</th>
              <th className="w-16 py-2 text-center font-semibold">{t("qty")}</th>
              <th className="w-32 py-2 text-end font-semibold">{t("amount")}</th>
            </tr>
          </thead>
          <tbody>
            {inv.lines.map((l, i) => (
              <tr key={i} className="border-b border-ink/5 align-top">
                <td className="py-2.5 pe-3">{l.description}</td>
                <td className="py-2.5 text-center">{l.quantity}</td>
                <td className="py-2.5 text-end tabular-nums">{money(l.amount)}</td>
              </tr>
            ))}
          </tbody>
        </table>

        <dl className="ms-auto w-full max-w-xs space-y-1.5 text-sm">
          <Row label={t("subtotal")} value={money(inv.subtotal)} />
          {inv.discount ? <Row label={t("discount")} value={`− ${money(Math.abs(inv.discount))}`} /> : null}
          <Row label={t("net")} value={money(inv.net)} />
          <Row label={t("vat", { pct: Number(inv.vat_pct) })} value={money(inv.vat_amount)} />
          <div className="flex justify-between border-t border-ink/15 pt-2 text-base font-bold">
            <dt>{t("total")}</dt><dd className="tabular-nums">{money(inv.total)}</dd>
          </div>
        </dl>

        <footer className="space-y-1 border-t border-ink/10 pt-4 text-xs text-ink-soft">
          <p>{credit ? t("creditFooter") : t("paidFooter")}</p>
          <p>{t("vatIncluded")}</p>
        </footer>
      </article>
    </div>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return <div className="flex justify-between"><dt className="text-ink-soft">{label}</dt><dd className="tabular-nums">{value}</dd></div>;
}
