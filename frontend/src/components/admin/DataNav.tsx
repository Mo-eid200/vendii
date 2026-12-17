"use client";

import {
  Building2, CalendarDays, ChevronDown, Cpu, Database, FolderTree, Globe2, Handshake, LayoutTemplate, Megaphone,
  MessageSquare, Search, ShieldAlert, UserCog, Users, Wallet,
} from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Link } from "@/i18n/routing";
import { filterSections, groupSections, sectionOfPath, type DataSection } from "@/lib/adminNav";
import { pick } from "@/lib/format";

const ICONS: Record<string, (size: number) => ReactNode> = {
  people: (s) => <Users size={s} />,
  listings: (s) => <Building2 size={s} />,
  deals: (s) => <Handshake size={s} />,
  bookings: (s) => <CalendarDays size={s} />,
  safety: (s) => <ShieldAlert size={s} />,
  messages: (s) => <MessageSquare size={s} />,
  money: (s) => <Wallet size={s} />,
  promotion: (s) => <Megaphone size={s} />,
  catalog: (s) => <FolderTree size={s} />,
  places: (s) => <Globe2 size={s} />,
  site: (s) => <LayoutTemplate size={s} />,
  team: (s) => <UserCog size={s} />,
  tech: (s) => <Cpu size={s} />,
};

export function sectionIcon(key: string, size = 16): ReactNode {
  return (ICONS[key] ?? ((s: number) => <Database size={s} />))(size);
}

const STORE = "vendii.admin.data-open";

function readOpen(): Set<string> {
  try {
    const raw = window.localStorage.getItem(STORE);
    return new Set(raw ? (JSON.parse(raw) as string[]) : []);
  } catch {
    return new Set();
  }
}

/** The menu's "All data" part: a search box, then every section this staff member can read, grouped by job.
 *  A section folds open on a tap and stays open across visits; the one holding the page on screen is always open. */
export function DataNav({ sections, pathname, onNavigate }: { sections: DataSection[]; pathname: string; onNavigate: () => void }) {
  const t = useTranslations("admin");
  const locale = useLocale();
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState<Set<string>>(new Set());

  useEffect(() => setOpen(readOpen()), []);

  const toggle = (key: string) =>
    setOpen((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key); else next.add(key);
      try { window.localStorage.setItem(STORE, JSON.stringify([...next])); } catch { /* private mode: fine */ }
      return next;
    });

  const current = sectionOfPath(sections, pathname);
  const searching = query.trim().length > 0;
  const groups = useMemo(() => groupSections(filterSections(sections, query, locale)), [sections, query, locale]);
  const onPage = pathname === "/admin/data";

  return (
    <div>
      <Link href="/admin/data" onClick={onNavigate} aria-current={onPage ? "page" : undefined}
            className={`flex items-start gap-3 rounded-xl px-2.5 py-2 transition-colors ${onPage ? "bg-cobalt text-on-cobalt" : "hover:bg-ink/5"}`}>
        <Database size={17} className={`mt-0.5 shrink-0 ${onPage ? "" : "text-cobalt"}`} />
        <span className="min-w-0">
          <span className="block text-sm font-semibold">{t("group.data")}</span>
          <span className={`block text-xs leading-snug ${onPage ? "text-on-cobalt/80" : "text-ink-faint"}`}>{t("hint.data")}</span>
        </span>
      </Link>

      <label className="relative mt-2 block">
        <span className="sr-only">{t("dataSearch")}</span>
        <Search size={15} className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-ink-faint" />
        <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder={t("dataSearch")}
               className="input h-9 w-full ps-9 text-sm" />
      </label>

      {groups.length === 0 && <p className="px-2.5 py-3 text-xs text-ink-faint">{t("dataEmpty")}</p>}

      <div className="mt-2 space-y-3">
        {groups.map((g) => (
          <div key={g.key}>
            <p className="px-2.5 pb-1 text-[11px] font-bold uppercase tracking-wider text-ink-faint">{t(`group.${g.key}`)}</p>
            <ul className="space-y-0.5">
              {g.sections.map((sec) => {
                const isOpen = searching || sec.key === current || open.has(sec.key);
                const panel = `data-sec-${sec.key}`;
                return (
                  <li key={sec.key}>
                    <button type="button" onClick={() => toggle(sec.key)} aria-expanded={isOpen} aria-controls={panel}
                            disabled={searching}
                            className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-start text-sm font-semibold text-ink-soft hover:bg-ink/5 hover:text-ink disabled:cursor-default disabled:hover:bg-transparent">
                      <span className="shrink-0 text-cobalt">{sectionIcon(sec.key, 15)}</span>
                      <span className="min-w-0 flex-1 truncate">{pick(sec.title, locale)}</span>
                      <span className="shrink-0 text-xs font-medium tabular-nums text-ink-faint">{sec.resources.length}</span>
                      {!searching && <ChevronDown size={14} className={`shrink-0 text-ink-faint transition-transform ${isOpen ? "rotate-180" : ""}`} />}
                    </button>
                    {isOpen && (
                      <div id={panel} className="ms-[1.15rem] space-y-0.5 border-s border-line ps-2.5 pb-1.5 pt-0.5">
                        {sec.resources.map((r) => {
                          const on = pathname === `/admin/r/${r.key}`;
                          return (
                            <Link key={r.key} href={`/admin/r/${r.key}`} aria-current={on ? "page" : undefined} onClick={onNavigate}
                                  className={`block rounded-lg px-2.5 py-1.5 text-sm ${on ? "bg-cobalt text-on-cobalt" : "text-ink-soft hover:bg-ink/5 hover:text-ink"}`}>
                              {pick(r.title, locale)}
                            </Link>
                          );
                        })}
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </div>
    </div>
  );
}
