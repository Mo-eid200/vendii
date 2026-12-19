"use client";

import { useQuery } from "@tanstack/react-query";
import { Gauge } from "lucide-react";
import { useTranslations } from "next-intl";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import type { MyPlan } from "@/lib/types";

/** "14 of 20 agent negotiations left this month", with the way to a bigger plan when it runs low or out.
 *  Reads the plan of the account the person is acting as (their own, or the company's in the company menu). */
export function AgentAllowance() {
  const t = useTranslations("deals");
  const q = useQuery({ queryKey: ["my-plan", "agent-allowance"], queryFn: () => api<MyPlan>("/v1/me/plan"), staleTime: 60_000 });
  const m = q.data?.meters.agent_negotiations;
  if (!m) return null;
  if (m.limit == null) return <p className="flex items-center gap-1.5 text-xs text-ink-soft"><Gauge size={13} /> {t("allowanceUnlimited")}</p>;
  const left = m.left ?? 0;
  const low = left <= Math.max(1, Math.floor(m.limit * 0.2));
  return (
    <p className={`flex flex-wrap items-center gap-x-2 gap-y-1 text-xs ${left === 0 ? "text-danger" : low ? "font-semibold text-ink" : "text-ink-soft"}`}>
      <span className="inline-flex items-center gap-1.5"><Gauge size={13} /> {t("allowanceLeft", { left, limit: m.limit })}</span>
      {low && (
        <Link href="/account/plan" className="font-semibold text-cobalt hover:underline">
          {left === 0 ? t("allowanceUpgrade") : t("allowanceMore")}
        </Link>
      )}
    </p>
  );
}
