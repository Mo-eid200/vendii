"use client";

import { useQuery } from "@tanstack/react-query";
import { Briefcase, Building2, Car, Check, KeyRound, LayoutDashboard, LogOut, Plus, Store, UserRound } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Logo } from "@/components/Logo";
import { Link, routing, usePathname, useRouter } from "@/i18n/routing";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useAuthPanel } from "@/lib/authPanel";
import type { MyProfile } from "@/lib/types";
import { useWorkspace } from "@/lib/workspace";
import { Avatar } from "./Avatar";
import { CountrySwitcher } from "./CountrySwitcher";
import { NotificationBell, InboxIcon } from "@/components/live/NotificationBell";
import { StatusPicker } from "@/components/live/StatusPicker";
import { useMyPresence } from "@/lib/live";
import { usePresence } from "@/lib/motion";
import { ThemeSwitcher } from "./ThemeSwitcher";
import type { Theme } from "@/lib/theme";

const LOCALE_NAMES: Record<string, string> = { sq: "Shqip", en: "English", it: "Italiano", ar: "العربية" };

export function Header({ theme = "system" }: { theme?: Theme }) {
  const t = useTranslations("nav");
  const { session, ready, signOut } = useAuth();
  const authPanel = useAuthPanel();
  const locale = useLocale();
  const router = useRouter();
  const pathname = usePathname();
  const me = useQuery({
    queryKey: ["me", session?.account_id],
    queryFn: () => api<{ staff_roles: string[] }>("/v1/me"),
    enabled: Boolean(session),
    staleTime: 5 * 60_000,
  });
  const ws = useWorkspace();
  // The avatar is the account being acted as (the person, or the company), so it changes when they switch.
  const profile = useQuery({
    queryKey: ["my-profile", "header", ws.business?.account_id ?? "personal"],
    queryFn: () => api<MyProfile>("/v1/me/profile"),
    enabled: Boolean(session),
    staleTime: 5 * 60_000,
  });
  const isStaff = (me.data?.staff_roles.length ?? 0) > 0;
  const [menu, setMenu] = useState(false);
  const menuP = usePresence(menu);
  const mine = useMyPresence();
  const [scrolled, setScrolled] = useState(false);
  useEffect(() => {
    let raf = 0;
    const onScroll = () => {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => setScrolled(window.scrollY > 8));
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => { window.removeEventListener("scroll", onScroll); cancelAnimationFrame(raf); };
  }, []);
  const menuRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!menu) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !menuRef.current?.contains(e.target as Node)) setMenu(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [menu]);
  useEffect(() => setMenu(false), [pathname]);
  const p = profile.data?.profile;

  return (
    <header data-scrolled={scrolled}
            className="sticky top-0 z-30 border-b border-transparent bg-surface/70 backdrop-blur-md transition-[background-color,border-color,box-shadow] duration-[var(--d-base)] ease-[var(--ease-out)] data-[scrolled=true]:border-line data-[scrolled=true]:bg-surface/88 data-[scrolled=true]:shadow-[0_8px_24px_-18px_rgb(0_0_0/0.45)]">
      <div className="container-page flex h-16 items-center gap-2 sm:gap-3">

        <Link
  href="/"
  className="me-2 flex shrink-0 items-center"
  aria-label="VENDII"
>
  <Logo className="h-9 sm:h-10" />
</Link>

        {/* Two worlds: classifieds (buy, sell, long-term rent: talk to the seller) and bookings (pick dates, pay on VENDII). */}
        <nav className="hidden min-w-0 items-center gap-1 md:flex" aria-label={t("main")}>
          <Link href={{ pathname: "/search", query: { sector: "real_estate" } }} className="btn-ghost h-9 px-3 text-sm"><Building2 size={16} /> {t("homes")}</Link>
          <Link href={{ pathname: "/search", query: { sector: "vehicles" } }} className="btn-ghost h-9 px-3 text-sm"><Car size={16} /> {t("vehicles")}</Link>
          <Link href={{ pathname: "/search", query: { sector: "jobs" } }} className="btn-ghost h-9 px-3 text-sm"><Briefcase size={16} /> {t("jobs")}</Link>
          <Link href="/pros" className="btn-ghost h-9 px-3 text-sm"><Store size={16} /> {t("pros")}</Link>
          <span aria-hidden className="mx-1.5 h-6 w-px bg-line-strong" />
          <div role="group" aria-label={t("book")}
               className="flex items-center gap-0.5 rounded-full bg-book-tint p-1 ring-1 ring-book/30">
            <span className="hidden px-2 text-[11px] font-bold uppercase tracking-[0.12em] text-book lg:inline">{t("book")}</span>
            <Link href="/rent" aria-current={pathname.startsWith("/rent") ? "page" : undefined}
                  className={`inline-flex h-7 items-center gap-1.5 rounded-full px-3 text-sm font-semibold transition ${pathname.startsWith("/rent") ? "bg-book text-on-book" : "text-book hover:bg-surface"}`}>
              <KeyRound size={15} aria-hidden /> {t("rentCar")}
            </Link>
          </div>
        </nav>
        <div className="ms-auto flex items-center gap-2">
          <ThemeSwitcher initial={theme} />
          <CountrySwitcher />
          <label className="sr-only" htmlFor="locale">{t("language")}</label>
          <select id="locale" value={locale} onChange={(e) => router.replace(pathname, { locale: e.target.value })}
                  className="hidden h-9 rounded-full border border-line-strong bg-surface px-3 text-sm sm:block">
            {routing.locales.map((l) => <option key={l} value={l}>{LOCALE_NAMES[l]}</option>)}
          </select>
          {ready && session ? (
            <>
              <InboxIcon label={t("inbox")} />
              <NotificationBell />
              <div className="relative" ref={menuRef}>
                <button type="button" onClick={() => setMenu((m) => !m)} aria-expanded={menu} aria-haspopup="menu"
                        className="flex items-center rounded-full p-0.5 ring-cobalt/40 hover:ring-4" aria-label={t("account")}>
                  <Avatar name={p?.name ?? "•"} images={p?.avatar} type={p?.seller_type} size="xs" status={mine.data?.status} />
                </button>
                {menuP.mounted && (
                  <div role="menu" data-state={menuP.state}
                       className="motion-pop absolute end-0 top-12 w-72 overflow-hidden rounded-[var(--radius-card)] bg-raised py-2 shadow-[var(--shadow-float)] ring-1 ring-line">
                    {p && (
                      <Link href={`/u/${p.handle ?? p.id}`} role="menuitem" className="flex items-center gap-3 px-4 py-3 hover:bg-canvas">
                        <Avatar name={p.name} images={p.avatar} type={p.seller_type} size="sm" />
                        <span className="min-w-0"><span className="block truncate font-semibold">{p.name}</span><span className="text-sm text-ink-soft">{t("viewProfile")}</span></span>
                      </Link>
                    )}
                    <div className="my-1 border-t border-line" />
                    <StatusPicker />
                    <div className="my-1 border-t border-line" />
                    <AccountSwitcher onDone={() => setMenu(false)} />
                    <MenuLink href="/account" icon={<UserRound size={17} />}>{t("dashboard")}</MenuLink>
                    <MenuLink href="/account/listings" icon={<Building2 size={17} />}>{t("myListings")}</MenuLink>
                    {isStaff && <MenuLink href="/admin" icon={<LayoutDashboard size={17} />}>{t("admin")}</MenuLink>}
                    <div className="my-1 border-t border-line" />
                    <button role="menuitem" onClick={() => void signOut()} className="flex w-full items-center gap-3 px-4 py-2.5 text-start text-[15px] hover:bg-canvas">
                      <LogOut size={17} /> {t("logout")}
                    </button>
                  </div>
                )}
              </div>
            </>
          ) : (
            <button type="button" onClick={() => authPanel.open()} className="btn-ghost h-9 px-3 text-sm">{t("login")}</button>
          )}
          <Link href="/sell" className="btn-primary h-10 px-4 text-sm">
            <Plus size={17} /> <span className="hidden sm:inline">{t("sell")}</span>
          </Link>
        </div>
      </div>
    </header>
  );
}

function MenuLink({ href, icon, children }: { href: string; icon: ReactNode; children: ReactNode }) {
  return (
    <Link href={href} role="menuitem" className="flex items-center gap-3 px-4 py-2.5 text-[15px] hover:bg-canvas">{icon}{children}</Link>
  );
}

/** Act as yourself or as one of your businesses, straight from the avatar menu. */
function AccountSwitcher({ onDone }: { onDone(): void }) {
  const t = useTranslations("nav");
  const ws = useWorkspace();
  const row = (on: boolean, label: string, icon: ReactNode, pick: () => void) => (
    <button key={label} role="menuitemradio" aria-checked={on} onClick={() => { pick(); onDone(); }}
            className={`flex w-full items-center gap-3 px-4 py-2.5 text-start text-[15px] hover:bg-canvas ${on ? "font-semibold text-cobalt" : ""}`}>
      {icon} <span className="min-w-0 flex-1 truncate">{label}</span> {on && <Check size={16} />}
    </button>
  );
  return (
    <>
      <p className="px-4 pb-1 pt-1.5 text-xs font-semibold uppercase tracking-wide text-ink-faint">{t("actingAs")}</p>
      {row(ws.mode === "personal", ws.personalName ?? t("personal"), <UserRound size={17} />, ws.switchToPersonal)}
      {ws.businesses.map((b) => row(ws.business?.account_id === b.account_id, b.display_name, <Building2 size={17} />,
                                     () => ws.switchToBusiness(b.account_id)))}
      {/* A person can open a business (or another one) from here; it then shows up in this list. */}
      <Link href="/account/business/new" role="menuitem" onClick={onDone}
            className="flex w-full items-center gap-3 px-4 py-2.5 text-start text-[15px] text-ink-soft hover:bg-canvas hover:text-ink">
        <Plus size={17} /> <span className="min-w-0 flex-1 truncate">{ws.businesses.length ? t("openAnotherBusiness") : t("openBusiness")}</span>
      </Link>
      <div className="my-1 border-t border-line" />
    </>
  );
}
