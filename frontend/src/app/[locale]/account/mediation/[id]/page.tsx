"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { useParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { CaseView } from "@/components/mediation/CaseView";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import type { MediationCase } from "@/lib/types";

/** One mediation case for the buyer or tenant and the seller's side; it refreshes while the case is open. */
export default function MediationCasePage() {
  const t = useTranslations("mediation");
  const { id } = useParams<{ id: string }>();
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["mediation-case", id],
    queryFn: () => api<MediationCase>(`/v1/mediation/${id}`),
    refetchInterval: (query) => (query.state.data && ["requested", "active"].includes(query.state.data.status) ? 15_000 : false),
    retry: false,
  });

  return (
    <div className="space-y-4">
      <Link href="/account/mediation" className="inline-flex items-center gap-1.5 text-sm font-semibold text-cobalt hover:underline">
        <ArrowLeft size={16} className="rtl:rotate-180" /> {t("page.back")}
      </Link>
      {q.isLoading && <div className="skeleton h-64" />}
      {q.isError && (
        <div className="panel p-8 text-center">{q.error instanceof ApiError && q.error.status === 404 ? t("page.notFound") : t("errors.failed")}</div>
      )}
      {q.data && (
        <div className="panel p-4 sm:p-6">
          <CaseView data={q.data} base={`/v1/mediation/${id}`} onChange={(c) => {
            qc.setQueryData(["mediation-case", id], c);
            void qc.invalidateQueries({ queryKey: ["mediation"] });
          }} />
        </div>
      )}
    </div>
  );
}
