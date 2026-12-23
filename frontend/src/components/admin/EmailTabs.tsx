"use client";

import { FileText, Mail, UserPlus } from "lucide-react";
import { useTranslations } from "next-intl";
import { Link, usePathname } from "@/i18n/routing";

/** The three views of the platform's email: what was sent, what each email looks like, and team invitations. */
export function EmailTabs() {
  const t = useTranslations("emailTabs");
  const path = usePathname();
  const tabs = [
    { href: "/admin/email", label: t("log"), icon: <Mail size={15} /> },
    { href: "/admin/email/templates", label: t("templates"), icon: <FileText size={15} /> },
    { href: "/admin/email/invitations", label: t("invitations"), icon: <UserPlus size={15} /> },
  ];
  return (
    <nav className="flex flex-wrap gap-1 border-b border-line" aria-label={t("label")}>
      {tabs.map((x) => {
        const on = path === x.href;
        return (
          <Link key={x.href} href={x.href} aria-current={on ? "page" : undefined}
                className={`-mb-px flex items-center gap-1.5 border-b-2 px-3 py-2 text-sm font-semibold ${on ? "border-cobalt text-cobalt" : "border-transparent text-ink-soft hover:text-ink"}`}>
            {x.icon} {x.label}
          </Link>
        );
      })}
    </nav>
  );
}
