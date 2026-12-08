"use client";

import { Building2, LayoutDashboard, UserRound, type LucideIcon } from "lucide-react";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";
import { usePathname, useRouter } from "@/i18n/routing";
import { useWorkspace } from "@/lib/workspace";

/**
 * The three spaces of one sign-in: Personal, Business, and (for staff) Platform. The same switch sits at the top
 * of the account dashboard and of the owner dashboard, and every tab takes you to its space's home, so you can
 * always get back.
 */
export function ModeSwitch({ className = "" }: { className?: string }) {
  const t = useTranslations("account");
  const ws = useWorkspace();
  const router = useRouter();
  const pathname = usePathname();
  const platform = pathname.startsWith("/admin");
  const business = !platform && ws.mode === "business";
  const inAccount = pathname.startsWith("/account");

  function personal() {
    ws.switchToPersonal();
    if (!inAccount) router.push("/account");
  }
  function goBusiness() {
    const target = ws.business ?? ws.businesses[0];
    if (!target) return router.push("/account/business/new");
    if (!ws.business) ws.switchToBusiness(target.account_id);
    if (!inAccount) router.push("/account");
  }
  function goPlatform() {
    // The owner dashboard always runs as the person (staff rights belong to people, not companies).
    ws.switchToPersonal();
    if (!platform) router.push("/admin");
  }

  return (
    <div role="tablist" aria-label={t("mode.label")}
         className={`grid grid-flow-col auto-cols-fr gap-1 rounded-[var(--radius-control)] bg-ink/[0.05] p-1 ${className}`}>
      <Tab on={!platform && !business} onClick={personal} icon={UserRound}>{t("mode.personal")}</Tab>
      <Tab on={business} onClick={goBusiness} icon={Building2}>{t("mode.business")}</Tab>
      {ws.isStaff && <Tab on={platform} onClick={goPlatform} icon={LayoutDashboard}>{t("mode.platform")}</Tab>}
    </div>
  );
}

function Tab({ on, onClick, icon: Icon, children }: { on: boolean; onClick(): void; icon: LucideIcon; children: ReactNode }) {
  return (
    <button type="button" role="tab" aria-selected={on} onClick={onClick}
            className={`flex h-10 items-center justify-center gap-1.5 rounded-[calc(var(--radius-control)-4px)] text-sm font-semibold transition ${on ? "bg-surface text-ink shadow-[var(--shadow-card)]" : "text-ink-soft hover:bg-surface/70 hover:text-ink"}`}>
      <Icon size={15} /> {children}
    </button>
  );
}
