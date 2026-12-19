"use client";

import { ChevronDown, Compass } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { Link } from "@/i18n/routing";
import { BUSINESS, visibleNav } from "@/lib/accountNav";
import { useWorkspace } from "@/lib/workspace";

const HIDE_KEY = "vendii.companyGuide";

/**
 * A short map of the company space on its overview: the menu's groups, and one line on what each page is for, so a
 * new company finds its way without help. It can be folded away, and stays folded on this device.
 */
export function CompanyGuide() {
  const t = useTranslations("account");
  const ws = useWorkspace();
  const [open, setOpen] = useState(true);
  useEffect(() => {
    try { setOpen(window.localStorage.getItem(HIDE_KEY) !== "hidden"); } catch { /* private mode */ }
  }, []);
  function toggle() {
    const next = !open;
    setOpen(next);
    try { window.localStorage.setItem(HIDE_KEY, next ? "shown" : "hidden"); } catch { /* private mode */ }
  }

  const groups = visibleNav(BUSINESS, {
    canManage: ws.canManageBusiness, role: ws.business?.role ?? null, kind: ws.business?.kind ?? null,
  }).filter((g) => g.key !== null);

  return (
    <section className="panel p-5">
      <button type="button" onClick={toggle} aria-expanded={open} aria-controls="company-guide"
              className="flex w-full items-start gap-3 text-start">
        <Compass size={20} className="mt-0.5 shrink-0 text-cobalt" />
        <span className="min-w-0 flex-1">
          <span className="block text-lg font-bold">{t("guide.title")}</span>
          <span className="block text-sm text-ink-soft">{t("guide.body")}</span>
        </span>
        <span className="flex shrink-0 items-center gap-1 text-sm font-semibold text-cobalt">
          {open ? t("guide.hide") : t("guide.show")}
          <ChevronDown size={16} className={`transition-transform ${open ? "rotate-180" : ""}`} />
        </span>
      </button>
      {open && (
        <div id="company-guide" className="mt-4 grid gap-4 lg:grid-cols-2">
          {groups.map((g) => (
            <div key={g.key} className="rounded-[var(--radius-card)] border border-line p-4">
              <h3 className="font-semibold">{t(`navGroup.${g.key}.title`)}</h3>
              <p className="text-[13px] text-ink-soft">{t(`navGroup.${g.key}.hint`)}</p>
              <ul className="mt-3 space-y-1">
                {g.items.map(({ href, key, icon: Icon }) => (
                  <li key={key}>
                    <Link href={href} className="flex items-start gap-3 rounded-lg p-2 hover:bg-ink/5">
                      <Icon size={17} className="mt-0.5 shrink-0 text-cobalt" />
                      <span className="min-w-0">
                        <span className="block text-sm font-semibold">{t(`nav.${key}`)}</span>
                        <span className="block text-[13px] leading-snug text-ink-soft">{t(`navHint.${key}`)}</span>
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
