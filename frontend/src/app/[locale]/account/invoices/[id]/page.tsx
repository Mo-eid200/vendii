"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { useParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { ProblemNote } from "@/components/billing/bits";
import { InvoiceDoc, type Invoice } from "@/components/billing/InvoiceDoc";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";

export default function InvoicePage() {
  const t = useTranslations("invoices");
  const { id } = useParams<{ id: string }>();
  const q = useQuery({ queryKey: ["invoice", id], queryFn: () => api<Invoice>(`/v1/me/invoices/${id}`) });
  return (
    <div className="space-y-4">
      <Link href="/account/invoices" className="inline-flex items-center gap-1.5 text-sm text-ink-soft hover:text-ink print:hidden">
        <ArrowLeft size={16} className="rtl:rotate-180" /> {t("back")}
      </Link>
      {q.isLoading ? <div className="skeleton h-96" /> : null}
      <ProblemNote error={q.error} fallback={t("loadFailed")} />
      {q.data ? <InvoiceDoc inv={q.data} /> : null}
    </div>
  );
}
