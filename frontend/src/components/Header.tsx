"use client";

import { useQuery } from "@tanstack/react-query";
import { Briefcase, Building2, Car, Check, KeyRound, LayoutDashboard, LogOut, Menu, MessagesSquare, MoreHorizontal, Plus, Store, UserRound, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Logo } from "@/components/Logo";
import { Link, usePathname } from "@/i18n/routing";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useAuthPanel } from "@/lib/authPanel";
import type { MyProfile } from "@/lib/types";
import { useWorkspace } from "@/lib/workspace";
import { Avatar } from "./Avatar";
import { RegionPicker } from "./RegionPicker";
import { NotificationBell, InboxIcon } from "@/components/live/NotificationBell";
import { StatusPicker } from "@/components/live/StatusPicker";
import { useMyPresence } from "@/lib/live";
import { usePresence } from "@/lib/motion";
import { ThemeSwitcher } from "./ThemeSwitcher";
import type { Theme } from "@/lib/theme";

type Href = string | { pathname: string; query?: Record<string, string> };

/** The two worlds: classifieds (buy, sell, long-term rent: talk to the seller) and bookings (pick dates, pay here). */
const CLASSIFIEDS: { key: string; href: Href; icon: typeof Building2 }[] = [
  { key: "homes", href: { pathname: "/search", query: { sector: "real_estate" } }, icon: Building2 },
  { key: "vehicles", href: { pathname: "/search", query: { sector: "vehicles" } }, icon: Car },
  { key: "jobs", href: { pathname: "/search", query: { sector: "jobs" } }, icon: Briefcase },
];
const BOOKINGS: { key: string; href: string; icon: typeof KeyRound }[] = [
  { key: "rentCar", href: "/rent", icon: KeyRound },
];

export function Header({ theme = "system" }: { theme?: Theme }) {
  const t = useTranslations("nav");
  const { session, ready, signOut } = useAuth();
  const authPanel = useAuthPanel();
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
  const [nav, setNav] = useState(false);
  const navP = usePresence(nav);
  const navRef = useRef<HTMLDivElement>(null);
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
  useEffect(() => { setMenu(false); setNav(false); }, [pathname]);
  useEffect(() => {
    if (!nav) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !navRef.current?.contains(e.target as Node)) setNav(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [nav]);
  const p = profile.data?.profile;

  return (
    <header data-scrolled={scrolled}
            className="sticky top-0 z-30 border-b border-transparent bg-surface/70 backdrop-blur-md transition-[background-color,border-color,box-shadow] duration-[var(--d-base)] ease-[var(--ease-out)] data-[scrolled=true]:border-line data-[scrolled=true]:bg-surface/88 data-[scrolled=true]:shadow-[0_8px_24px_-18px_rgb(0_0_0/0.45)]">
      {/* Every item keeps to one line, in every language: below 1024px the sections move into the menu, from 1280px
          the icons show, and from 1536px the "Book" label and the full "Post a listing". Agencies and dealers sit in
          the menu. Each tier was measured with the site's own fonts in all four languages, with room to spare. */}
      <div ref={navRef} className="relative mx-auto flex h-16 w-full max-w-[1440px] items-center gap-1.5 px-3 sm:gap-2 sm:px-6 2xl:px-8">
        <button type="button" onClick={() => setNav((o) => !o)} aria-expanded={nav} aria-controls="site-menu"
                aria-label={nav ? t("closeMenu") : t("menu")} className="btn-icon h-10 w-10 shrink-0 text-ink lg:hidden">
          {nav ? <X size={20} /> : <Menu size={20} />}
        </button>

        <Link href="/" className="me-1 flex shrink-0 items-center xl:me-3" aria-label="VENDII">
          <Logo className="h-7 min-[360px]:h-8 sm:h-9 xl:h-10" />
        </Link>

        <nav className="hidden min-w-0 items-center gap-0.5 lg:flex" aria-label={t("main")}>
          {CLASSIFIEDS.map(({ key, href, icon: Icon }) => (
            <Link key={key} href={href} className="btn-ghost h-9 shrink-0 gap-1.5 whitespace-nowrap px-2.5 text-sm xl:px-3">
              <Icon size={16} aria-hidden className="hidden xl:block" /> {t(key)}
            </Link>
          ))}
          <button type="button" onClick={() => setNav((o) => !o)} aria-expanded={nav} aria-controls="site-menu"
                  aria-label={t("more")} title={t("more")} className="btn-icon h-9 w-9 shrink-0 text-ink-soft">
            <MoreHorizontal size={18} />
          </button>
          <span aria-hidden className="mx-1.5 h-6 w-px shrink-0 bg-line-strong" />
          <div role="group" aria-label={t("book")}
               className="flex shrink-0 items-center gap-0.5 rounded-full bg-book-tint p-1 ring-1 ring-book/30">
            <span className="hidden whitespace-nowrap px-2 text-[11px] font-bold uppercase tracking-[0.12em] text-book 2xl:inline">{t("book")}</span>
            {BOOKINGS.map(({ key, href, icon: Icon }) => {
              const on = pathname.startsWith(href);
              return (
                <Link key={key} href={href} aria-current={on ? "page" : undefined}
                      className={`inline-flex h-7 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full px-3 text-sm font-semibold transition ${on ? "bg-book text-on-book" : "text-book hover:bg-surface"}`}>
                  <Icon size={15} aria-hidden /> {t(key)}
                </Link>
              );
            })}
          </div>
        </nav>

        {navP.mounted && (
          <div id="site-menu" data-state={navP.state}
               className="motion-pop absolute inset-x-2 top-full z-40 mt-1 rounded-[var(--radius-card)] bg-raised p-3 shadow-[var(--shadow-float)] ring-1 ring-line sm:inset-x-6 lg:inset-x-auto lg:start-8 lg:w-[34rem]">
            <div className="grid gap-3 sm:grid-cols-2">
              <section aria-label={t("classifieds")}>
                <p className="px-2 pb-1.5 pt-1 text-xs font-semibold uppercase tracking-wide text-ink-faint">{t("classifieds")}</p>
                {session && (
                  <Link href="/inbox" className="flex items-center gap-3 rounded-[var(--radius-control)] px-2 py-2.5 text-[15px] font-medium hover:bg-ink/5 min-[360px]:hidden">
                    <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-ink/5 text-ink-soft"><MessagesSquare size={17} /></span>
                    <span className="min-w-0 truncate">{t("inbox")}</span>
                  </Link>
                )}
                {[...CLASSIFIEDS, { key: "pros", href: "/pros" as Href, icon: Store }].map(({ key, href, icon: Icon }) => (
                  <Link key={key} href={href}
                        className="flex items-center gap-3 rounded-[var(--radius-control)] px-2 py-2.5 text-[15px] font-medium hover:bg-ink/5">
                    <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-ink/5 text-ink-soft"><Icon size={17} /></span>
                    <span className="min-w-0 truncate">{t(key)}</span>
                  </Link>
                ))}
              </section>
              <section aria-label={t("book")} className="rounded-[var(--radius-control)] bg-book-tint p-1.5 ring-1 ring-book/25">
                <p className="px-2 pb-1.5 pt-1 text-xs font-bold uppercase tracking-[0.12em] text-book">{t("book")}</p>
                {BOOKINGS.map(({ key, href, icon: Icon }) => (
                  <Link key={key} href={href} aria-current={pathname.startsWith(href) ? "page" : undefined}
                        className="flex items-center gap-3 rounded-[var(--radius-control)] px-2 py-2.5 text-[15px] font-semibold text-book hover:bg-surface">
                    <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-book text-on-book"><Icon size={17} /></span>
                    <span className="min-w-0 truncate">{t(key)}</span>
                  </Link>
                ))}
              </section>
            </div>
            {/* On smaller screens the theme (and on phones the language and country) live here, so the bar keeps
                room for what's used most. */}
            <div className="mt-3 flex items-center justify-end gap-1.5 border-t border-line px-2 pt-3 xl:hidden">
              <span className="me-auto text-sm font-semibold text-ink-soft">{t("display")}</span>
              <ThemeSwitcher initial={theme} />
              <span className="sm:hidden"><RegionPicker /></span>
            </div>
          </div>
        )}
        <div className="ms-auto flex shrink-0 items-center gap-1 sm:gap-1.5">
          <span className="hidden xl:block"><ThemeSwitcher initial={theme} /></span>
          <span className="hidden sm:block"><RegionPicker /></span>
          {ready && session ? (
            <>
              <span className="hidden min-[360px]:block"><InboxIcon label={t("inbox")} /></span>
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
            <button type="button" onClick={() => authPanel.open()} className="btn-ghost h-9 shrink-0 whitespace-nowrap px-3 text-sm">{t("login")}</button>
          )}
          <Link href="/sell" aria-label={t("sell")}
                className="btn-primary ms-0.5 h-10 shrink-0 gap-1.5 whitespace-nowrap px-3 text-sm sm:px-4">
            <Plus size={17} aria-hidden />
            <span className="hidden sm:inline 2xl:hidden">{t("sellShort")}</span>
            <span className="hidden 2xl:inline">{t("sell")}</span>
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
