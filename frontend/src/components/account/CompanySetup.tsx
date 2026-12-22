"use client";

import { useQuery } from "@tanstack/react-query";
import { Building2, ChevronRight } from "lucide-react";
import { useTranslations } from "next-intl";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { useWorkspace } from "@/lib/workspace";

interface SetupState { account_id: string; has_logo: boolean; my_role: string }

/**
 * A company made at sign-up has its name and nothing else yet. Until it adds its logo (buyers know a company by it),
 * its overview asks the owner and admins to finish the company page.
 */
export function CompanySetup() {
  const t = useTranslations("account.setup");
  const ws = useWorkspace();
  const q = useQuery({
    queryKey: ["business", ws.business?.account_id],
    queryFn: () => api<SetupState>("/v1/business"),
    enabled: ws.canManageBusiness,
  });
  if (!ws.canManageBusiness || !q.data || q.data.has_logo) return null;
  return (
    <Link href="/account/business" className="panel flex items-center gap-3 border-cobalt/40 bg-cobalt-tint/50 p-4 hover:border-cobalt">
      <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-cobalt-tint text-cobalt"><Building2 size={20} /></span>
      <span className="min-w-0 flex-1">
        <span className="block font-semibold">{t("title", { name: ws.business?.display_name ?? "" })}</span>
        <span className="block text-sm text-ink-soft">{t("body")}</span>
      </span>
      <ChevronRight size={18} className="shrink-0 text-ink-faint rtl:rotate-180" />
    </Link>
  );
}
