"use client";

import { BadgePercent, ChevronDown, ExternalLink, FolderTree, Globe2, Inbox, KeyRound, LayoutDashboard, Megaphone, ShieldCheck } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useState, type ReactNode } from "react";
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

  const nav = (href: string, label: string, icon?: ReactNode) => {
    const active = pathname === href;
    return (
      <Link key={href} href={href} aria-current={active ? "page" : undefined}
            className={`flex items-center gap-2 rounded-lg px-3 py-1.5 text-sm ${active ? "bg-cobalt text-on-cobalt" : "text-ink-soft hover:bg-ink/5 hover:text-ink"}`}>
        {icon}{label}
      </Link>
    );
  };
  const perms = new Set(meta.data.permissions);
  const isOwner = meta.data.is_owner;
  const can = (p: string) => isOwner || perms.has(p) || perms.has(p.replace(".read", ".write")) || perms.has(`${p.split(".")[0]}.*`);

  return (
    <ToastProvider>
      <div className="grid min-h-[calc(100dvh-4rem)] lg:grid-cols-[260px_1fr]">
        <aside className="border-e border-line bg-card lg:sticky lg:top-16 lg:h-[calc(100dvh-4rem)] lg:overflow-y-auto">
          <div className="space-y-1 p-3">
            <p className="px-3 pb-2 pt-1 text-sm font-extrabold">{t("title")}</p>
            {nav("/admin", t("overview"), <LayoutDashboard size={16} />)}
            {can("listings.read") && nav("/admin/moderation", t("moderation"), <ShieldCheck size={16} />)}
            {can("catalog.read") && nav("/admin/catalog", t("catalogTree"), <FolderTree size={16} />)}
            {can("geo.read") && nav("/admin/countries", t("countriesLaunch"), <Globe2 size={16} />)}
            {can("inbox.read") && nav("/admin/inbox", t("inboxNav"), <Inbox size={16} />)}
            {can("ads.read") && nav("/admin/pricing", t("pricingNav"), <BadgePercent size={16} />)}
            {can("ads.read") && nav("/admin/marketing", t("marketingDesk"), <Megaphone size={16} />)}
            <Link href="/" className="flex items-center gap-2 rounded-lg px-3 py-1.5 text-sm text-ink-soft hover:bg-ink/5">
              <ExternalLink size={16} /> {t("viewSite")}
            </Link>
          </div>
          <nav className="space-y-1 border-t border-line p-3">
            {meta.data.sections.map((s) => {
              const isClosed = closed.has(s.key) && !s.resources.some((r) => pathname === `/admin/r/${r.key}`);
              return (
                <div key={s.key}>
                  <button className="flex w-full items-center justify-between rounded-lg px-3 py-1.5 text-[13px] font-semibold text-ink-soft hover:text-ink"
                          aria-expanded={!isClosed}
                          onClick={() => setClosed((c) => { const n = new Set(c); n.has(s.key) ? n.delete(s.key) : n.add(s.key); return n; })}>
                    {pick(s.title, locale)} <ChevronDown size={14} className={isClosed ? "-rotate-90 rtl:rotate-90" : ""} />
                  </button>
                  {!isClosed && <div className="space-y-0.5 pb-2">{s.resources.map((r) => nav(`/admin/r/${r.key}`, pick(r.title, locale)))}</div>}
                </div>
              );
            })}
          </nav>
        </aside>
        <section className="min-w-0 p-4 sm:p-6">{children}</section>
      </div>
    </ToastProvider>
  );
}
