"use client";

import { Bookmark, Gauge, LayoutList, Plus, ShieldCheck, UserRound, BadgeCheck, Handshake, Bot, MessageCircleMore, CreditCard, UsersRound } from "lucide-react";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";
import { Link, usePathname } from "@/i18n/routing";
import { useRequireAuth } from "@/lib/useRequireAuth";

const NAV = [
  { href: "/account", key: "overview", icon: Gauge },
  { href: "/account/listings", key: "listings", icon: LayoutList },
  { href: "/account/deals", key: "deals", icon: Handshake },
  { href: "/account/assistant", key: "assistant", icon: Bot },
  { href: "/account/messenger", key: "messenger", icon: MessageCircleMore },
  { href: "/account/workspace", key: "workspace", icon: UsersRound },
  { href: "/account/plan", key: "plan", icon: CreditCard },
  { href: "/account/profile", key: "profile", icon: UserRound },
  { href: "/account/verification", key: "verification", icon: BadgeCheck },
  { href: "/account/saved", key: "saved", icon: Bookmark },
  { href: "/account/security", key: "security", icon: ShieldCheck },
] as const;

/** Seller & buyer dashboard: everything about your own account in one place. */
export default function AccountLayout({ children }: { children: ReactNode }) {
  const t = useTranslations("account");
  const pathname = usePathname();
  const { session, ready } = useRequireAuth();
  if (!ready || !session) return <div className="container-page py-16"><div className="skeleton h-40" /></div>;
  return (
    <div className="container-page grid gap-6 py-6 lg:grid-cols-[240px_minmax(0,1fr)] lg:gap-10 lg:py-10">
      <nav aria-label={t("menu")} className="lg:sticky lg:top-24 lg:self-start">
        <ul className="scroller lg:flex-col lg:gap-1 lg:overflow-visible">
          {NAV.map(({ href, key, icon: Icon }) => {
            const on = href === "/account" ? pathname === href : pathname.startsWith(href);
            return (
              <li key={key} className="shrink-0">
                <Link href={href} aria-current={on ? "page" : undefined}
                      className={`flex h-11 items-center gap-3 rounded-[var(--radius-control)] px-3.5 text-[15px] font-medium transition-colors ${on ? "bg-surface text-ink shadow-[var(--shadow-card)]" : "text-ink-soft hover:bg-surface/60 hover:text-ink"}`}>
                  <Icon size={18} className={on ? "text-cobalt" : ""} /> {t(`nav.${key}`)}
                </Link>
              </li>
            );
          })}
          <li className="shrink-0 lg:mt-4">
            <Link href="/sell" className="btn-primary w-full"><Plus size={18} /> {t("newListing")}</Link>
          </li>
        </ul>
      </nav>
      <div className="min-w-0">{children}</div>
    </div>
  );
}
