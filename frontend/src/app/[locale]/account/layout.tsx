"use client";

import { BadgeCheck, Building2, ChevronDown, Plus, UserRound } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, usePathname } from "@/i18n/routing";
import { BUSINESS, PERSONAL, visibleNav } from "@/lib/accountNav";
import { mediaUrl } from "@/lib/media";
import { useRequireAuth } from "@/lib/useRequireAuth";
import { ModeSwitch } from "@/components/account/ModeSwitch";
import { useWorkspace, type BusinessSummary } from "@/lib/workspace";

/** Dashboard: one sign-in, two modes (personal / business), and the platform console for staff. */
export default function AccountLayout({ children }: { children: ReactNode }) {
  const t = useTranslations("account");
  const pathname = usePathname();
  const { session, ready } = useRequireAuth();
  const ws = useWorkspace();
  if (!ready || !session || !ws.ready) return <div className="container-page py-16"><div className="skeleton h-40" /></div>;
  // Opening a company is a step of its own: no personal menu or "Personal account" card beside it.
  if (pathname === "/account/business/new") {
    return <div className="container-page py-6 lg:py-10"><div className="mx-auto max-w-4xl">{children}</div></div>;
  }

  const business = ws.mode === "business";
  const groups = visibleNav(business ? BUSINESS : PERSONAL,
                           { role: ws.business?.role ?? null, kind: ws.business?.kind ?? null });
  const isOn = (href: string) => {
    if (href === "/account") return pathname === href;
    if (href === "/account/business") return pathname === href;
    return pathname.startsWith(href);
  };

  return (
    <div className="container-page grid gap-6 py-6 lg:grid-cols-[264px_minmax(0,1fr)] lg:gap-10 lg:py-10">
      <aside aria-label={t("menu")} className="space-y-4 lg:sticky lg:top-24 lg:self-start">
        {/* VENDII's own staff switch between their account and the platform console. A person and a company each have
            their own menu; someone in a company moves between the two from the card below. */}
        {ws.isStaff && <ModeSwitch />}

        <IdentityCard business={ws.business} businesses={ws.businesses} personalName={ws.personalName}
                      onPick={ws.switchToBusiness} onPersonal={ws.switchToPersonal} />

        <nav>
          <ul className="scroller lg:flex-col lg:gap-1 lg:overflow-visible">
            {groups.flatMap((g) => [
              // On a phone the menu is one row that scrolls sideways, so the headings show from the large layout up.
              g.key && (
                <li key={`group-${g.key}`} className="hidden px-3.5 pb-1 pt-4 lg:block">
                  <span className="block text-xs font-semibold uppercase tracking-wide text-ink-faint">{t(`navGroup.${g.key}.title`)}</span>
                  <span className="mt-0.5 block text-[12px] leading-snug text-ink-faint">{t(`navGroup.${g.key}.hint`)}</span>
                </li>
              ),
              ...g.items.map(({ href, key, icon: Icon }) => {
                const on = isOn(href);
                return (
                  <li key={key} className="shrink-0">
                    <Link href={href} aria-current={on ? "page" : undefined} title={t(business ? `navHint.${key}` : `navHintPersonal.${key}`)}
                          className={`flex h-11 items-center gap-3 rounded-[var(--radius-control)] px-3.5 text-[15px] font-medium transition-colors ${on ? "bg-surface text-ink shadow-[var(--shadow-card)]" : "text-ink-soft hover:bg-surface/60 hover:text-ink"}`}>
                      <Icon size={18} className={on ? "text-cobalt" : ""} /> {t(`nav.${key}`)}
                    </Link>
                  </li>
                );
              }),
            ])}
            {!business && !ws.businesses.length && (
              <li className="hidden lg:mt-3 lg:block">
                <Link href="/account/business/new" className="panel flex items-start gap-3 p-3.5 hover:border-cobalt">
                  <Building2 size={20} className="mt-0.5 shrink-0 text-cobalt" />
                  <span>
                    <span className="block text-sm font-semibold">{t("openBusiness.title")}</span>
                    <span className="block text-[13px] leading-snug text-ink-soft">{t("openBusiness.body")}</span>
                  </span>
                </Link>
              </li>
            )}
          </ul>
        </nav>
      </aside>
      <div className="min-w-0">{children}</div>
    </div>
  );
}

/** Who you are acting as right now; with several businesses, pick one here. */
function IdentityCard({ business, businesses, personalName, onPick, onPersonal }: {
  business: BusinessSummary | null; businesses: BusinessSummary[]; personalName: string | null;
  onPick(id: string): void; onPersonal(): void;
}) {
  const t = useTranslations("account");
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => !box.current?.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  const name = business?.display_name ?? personalName ?? "";
  const logo = business?.logo ? mediaUrl(business.logo) : null;
  const sub = business ? t(`role.${business.role}`) : t("mode.personalSub");
  const many = businesses.length > 0;

  return (
    <div ref={box} className="relative">
      <button type="button" disabled={!many} onClick={() => setOpen(!open)} aria-expanded={many ? open : undefined}
              className="panel flex w-full items-center gap-3 p-3 text-start disabled:cursor-default">
        <span className={`flex h-10 w-10 shrink-0 items-center justify-center overflow-hidden text-sm font-bold ${business ? "rounded-xl bg-white ring-1 ring-line" : "rounded-full bg-cobalt-tint text-cobalt"}`}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          {logo ? <img src={logo} alt="" className="h-full w-full object-contain p-1" />
            : business ? <Building2 size={18} className="text-ink-soft" /> : (name[0] ?? "?").toUpperCase()}
        </span>
        <span className="min-w-0 flex-1">
          <span className="block truncate font-semibold">{name}</span>
          <span className="flex items-center gap-1 text-[13px] text-ink-soft">
            {sub}{business?.domain_verified && <BadgeCheck size={13} className="text-cobalt" aria-label={t("domainVerified")} />}
          </span>
        </span>
        {many && <ChevronDown size={16} className={`text-ink-faint transition-transform ${open ? "rotate-180" : ""}`} />}
      </button>
      {open && (
        <ul className="card absolute inset-x-0 top-full z-30 mt-1.5 overflow-hidden p-1.5 animate-[pop-in_160ms_var(--ease-out)]">
          <li>
            <button type="button" onClick={() => { onPersonal(); setOpen(false); }}
                    className={`flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-start text-sm hover:bg-ink/5 ${!business ? "font-semibold text-cobalt" : ""}`}>
              <UserRound size={15} className="shrink-0" /> <span className="truncate">{personalName ?? t("mode.personal")}</span>
              <span className="ms-auto shrink-0 text-xs font-normal text-ink-faint">{t("mode.personal")}</span>
            </button>
          </li>
          {businesses.map((b) => (
            <li key={b.account_id}>
              <button type="button" onClick={() => { onPick(b.account_id); setOpen(false); }}
                      className={`flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-start text-sm hover:bg-ink/5 ${b.account_id === business?.account_id ? "font-semibold text-cobalt" : ""}`}>
                <Building2 size={15} className="shrink-0" /> <span className="truncate">{b.display_name}</span>
              </button>
            </li>
          ))}
          <li className="mt-1 border-t border-line pt-1">
            <Link href="/account/business/new" className="flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm text-ink-soft hover:bg-ink/5 hover:text-ink">
              <Plus size={15} /> {t("openBusiness.another")}
            </Link>
          </li>
        </ul>
      )}
    </div>
  );
}
