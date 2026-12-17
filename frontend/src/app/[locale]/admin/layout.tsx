"use client";

import { BadgeCheck, BadgePercent, ChevronDown, Database, ExternalLink, FolderTree, Globe2, Handshake, Inbox, KeyRound, LayoutDashboard, Megaphone, Mail, Menu, ReceiptText, ShieldCheck, X } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useState, type ReactNode } from "react";
import { ModeSwitch } from "@/components/account/ModeSwitch";
import { ToastProvider } from "@/components/admin/ui";
import { Link, usePathname, useRouter } from "@/i18n/routing";
import { ApiError } from "@/lib/api";
import { useAdminMeta } from "@/lib/admin";
import { useAuth } from "@/lib/auth";
import { pick } from "@/lib/format";

export default function AdminLayout({ children }: { children: ReactNode }) {
  const t = useTranslations("admin");
  const locale = useLocale();
  const pathname = usePathname();
  const router = useRouter();
  const { session, ready } = useAuth();
  const meta = useAdminMeta(Boolean(session));
  const [closed, setClosed] = useState<Set<string>>(new Set());
  const [dataOpen, setDataOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    if (ready && !session) router.replace({ pathname: "/login", query: { next: "/admin" } });
  }, [ready, session, router]);

  if (!ready || (session && meta.isLoading)) return <div className="container-page py-16 text-center text-ink-faint">…</div>;
  if (meta.isError || !meta.data) {
    const forbidden = meta.error instanceof ApiError && meta.error.status === 403;
    const mfaCode = meta.error instanceof ApiError ? meta.error.problem.code : null;
    if (mfaCode === "mfa_setup_required" || mfaCode === "mfa_required") {
      return (
        <div className="container-page flex justify-center py-16">
          <div className="card max-w-md space-y-4 p-8 text-center">
            <KeyRound className="mx-auto text-cobalt" size={40} />
            <h1 className="text-2xl font-bold">{t(mfaCode === "mfa_required" ? "mfaRequiredTitle" : "mfaSetupTitle")}</h1>
            <p className="text-ink-soft">{t(mfaCode === "mfa_required" ? "mfaRequiredBody" : "mfaSetupBody")}</p>
            {mfaCode === "mfa_setup_required"
              ? <Link href="/account/security" className="btn-primary w-full">{t("mfaSetupCta")}</Link>
              : <Link href={{ pathname: "/login", query: { next: "/admin" } }} className="btn-primary w-full">{t("mfaRequiredCta")}</Link>}
          </div>
        </div>
      );
    }
    return (
      <div className="container-page py-20 text-center">
        <ShieldCheck className="mx-auto text-ink-faint" size={40} />
        <p className="mt-3 text-lg font-semibold">{forbidden ? t("noAccess") : "…"}</p>
      </div>
    );
  }

  const perms = new Set(meta.data.permissions);
  const isOwner = meta.data.is_owner;
  const can = (p: string) => isOwner || perms.has(p) || perms.has(p.replace(".read", ".write")) || perms.has(`${p.split(".")[0]}.*`);
  const isOn = (href: string) => (href === "/admin" ? pathname === href : pathname === href || pathname.startsWith(`${href}/`));

  // Everyday work first, money next, setting the platform up after; raw data tables last and folded away.
  const groups: { key: string; items: { href: string; label: string; hint: string; icon: ReactNode; show: boolean }[] }[] = [
    { key: "daily", items: [
      { href: "/admin", label: t("overview"), hint: t("hint.overview"), icon: <LayoutDashboard size={17} />, show: true },
      { href: "/admin/moderation", label: t("moderation"), hint: t("hint.moderation"), icon: <ShieldCheck size={17} />, show: can("listings.read") },
      { href: "/admin/verifications", label: t("verifyNav"), hint: t("hint.verify"), icon: <BadgeCheck size={17} />, show: can("listings.read") },
      { href: "/admin/mediation", label: t("mediationNav"), hint: t("hint.mediation"), icon: <Handshake size={17} />, show: can("mediation.read") },
      { href: "/admin/inbox", label: t("inboxNav"), hint: t("hint.inbox"), icon: <Inbox size={17} />, show: can("inbox.read") },
    ] },
    { key: "money", items: [
      { href: "/admin/pricing", label: t("pricingNav"), hint: t("hint.pricing"), icon: <BadgePercent size={17} />, show: can("ads.read") },
      { href: "/admin/marketing", label: t("marketingDesk"), hint: t("hint.marketing"), icon: <Megaphone size={17} />, show: can("ads.read") },
      { href: "/admin/invoices", label: t("invoicesNav"), hint: t("hint.invoices"), icon: <ReceiptText size={17} />, show: can("finance.read") },
    ] },
    { key: "setup", items: [
      { href: "/admin/catalog", label: t("catalogTree"), hint: t("hint.catalog"), icon: <FolderTree size={17} />, show: can("catalog.read") },
      { href: "/admin/countries", label: t("countriesLaunch"), hint: t("hint.countries"), icon: <Globe2 size={17} />, show: can("geo.read") },
      { href: "/admin/email", label: t("emailNav"), hint: t("hint.email"), icon: <Mail size={17} />, show: can("system.read") },
    ] },
  ];

  const menu = (
    <div className="flex h-full flex-col">
      <div className="space-y-3 p-3">
        <ModeSwitch />
        <p className="px-2 pt-1 text-sm font-extrabold">{t("title")}</p>
      </div>
      <nav className="space-y-5 px-3 pb-3" aria-label={t("title")}>
        {groups.map((g) => {
          const items = g.items.filter((i) => i.show);
          if (!items.length) return null;
          return (
            <div key={g.key}>
              <p className="px-2 pb-1.5 text-[11px] font-bold uppercase tracking-wider text-ink-faint">{t(`group.${g.key}`)}</p>
              <ul className="space-y-0.5">
                {items.map((i) => {
                  const on = isOn(i.href);
                  return (
                    <li key={i.href}>
                      <Link href={i.href} aria-current={on ? "page" : undefined} onClick={() => setMenuOpen(false)}
                            className={`group flex items-start gap-3 rounded-xl px-2.5 py-2 transition-colors ${on ? "bg-cobalt text-on-cobalt" : "hover:bg-ink/5"}`}>
                        <span className={`mt-0.5 shrink-0 ${on ? "" : "text-cobalt"}`}>{i.icon}</span>
                        <span className="min-w-0">
                          <span className="block text-sm font-semibold">{i.label}</span>
                          <span className={`block text-xs leading-snug ${on ? "text-on-cobalt/80" : "text-ink-faint"}`}>{i.hint}</span>
                        </span>
                      </Link>
                    </li>
                  );
                })}
              </ul>
            </div>
          );
        })}
        <Link href="/" className="flex items-center gap-2 rounded-xl px-2.5 py-2 text-sm text-ink-soft hover:bg-ink/5">
          <ExternalLink size={16} /> {t("viewSite")}
        </Link>
      </nav>

      {/* Every table behind the platform, for when you need the raw data. */}
      <div className="mt-auto border-t border-line p-3">
        <button type="button" onClick={() => setDataOpen((v) => !v)} aria-expanded={dataOpen}
                className="flex w-full items-center gap-2 rounded-xl px-2.5 py-2 text-start hover:bg-ink/5">
          <Database size={16} className="text-ink-faint" />
          <span className="min-w-0 flex-1">
            <span className="block text-sm font-semibold">{t("group.data")}</span>
            <span className="block text-xs text-ink-faint">{t("hint.data")}</span>
          </span>
          <ChevronDown size={15} className={`text-ink-faint transition-transform ${dataOpen ? "rotate-180" : ""}`} />
        </button>
        {dataOpen && (
          <div className="mt-2 space-y-1">
            {meta.data.sections.map((sec) => {
              const isClosed = closed.has(sec.key) && !sec.resources.some((r) => pathname === `/admin/r/${r.key}`);
              return (
                <div key={sec.key}>
                  <button className="flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-[13px] font-semibold text-ink-soft hover:text-ink"
                          aria-expanded={!isClosed}
                          onClick={() => setClosed((c) => { const n = new Set(c); n.has(sec.key) ? n.delete(sec.key) : n.add(sec.key); return n; })}>
                    {pick(sec.title, locale)} <ChevronDown size={14} className={isClosed ? "-rotate-90 rtl:rotate-90" : ""} />
                  </button>
                  {!isClosed && (
                    <div className="space-y-0.5 pb-1.5">
                      {sec.resources.map((r) => {
                        const on = pathname === `/admin/r/${r.key}`;
                        return (
                          <Link key={r.key} href={`/admin/r/${r.key}`} aria-current={on ? "page" : undefined} onClick={() => setMenuOpen(false)}
                                className={`block rounded-lg px-3 py-1.5 text-sm ${on ? "bg-cobalt text-on-cobalt" : "text-ink-soft hover:bg-ink/5 hover:text-ink"}`}>
                            {pick(r.title, locale)}
                          </Link>
                        );
                      })}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );

  return (
    <ToastProvider>
      <div className="grid min-h-[calc(100dvh-4rem)] lg:grid-cols-[280px_1fr]">
        <aside className="hidden border-e border-line bg-card lg:sticky lg:top-16 lg:block lg:h-[calc(100dvh-4rem)] lg:overflow-y-auto">
          {menu}
        </aside>
        {/* Phones and tablets: the same menu in a drawer. */}
        <div className="sticky top-16 z-30 flex items-center gap-2 border-b border-line bg-card/95 px-4 py-2 backdrop-blur lg:hidden">
          <button type="button" onClick={() => setMenuOpen(true)} className="btn-ghost h-9 px-3 text-sm" aria-expanded={menuOpen}>
            <Menu size={18} /> {t("menu")}
          </button>
          <span className="truncate text-sm font-semibold text-ink-soft">{t("title")}</span>
        </div>
        {menuOpen && (
          <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true" aria-label={t("title")}>
            <button type="button" aria-label={t("close")} className="absolute inset-0 bg-black/50" onClick={() => setMenuOpen(false)} />
            <div className="absolute inset-y-0 start-0 w-[86vw] max-w-[320px] overflow-y-auto bg-card shadow-2xl animate-[pop-in_160ms_var(--ease-out)]">
              <div className="flex justify-end p-2">
                <button type="button" onClick={() => setMenuOpen(false)} className="btn-ghost h-9 w-9 p-0" aria-label={t("close")}><X size={18} /></button>
              </div>
              {menu}
            </div>
          </div>
        )}
        <section className="min-w-0 p-4 sm:p-6">{children}</section>
      </div>
    </ToastProvider>
  );
}
