"use client";

import { Search } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { sectionIcon } from "@/components/admin/DataNav";
import { Link } from "@/i18n/routing";
import { useAdminMeta } from "@/lib/admin";
import { filterSections, groupSections } from "@/lib/adminNav";
import { pick } from "@/lib/format";

/** Every data section this staff member can read, as cards grouped by job, with a search across all tables. */
export default function AllData() {
  const t = useTranslations("admin");
  const locale = useLocale();
  const meta = useAdminMeta();
  const [query, setQuery] = useState("");
  const sections = meta.data?.sections;
  const groups = useMemo(() => groupSections(filterSections(sections ?? [], query, locale)), [sections, query, locale]);

  if (!sections) return <p className="text-ink-faint">…</p>;

  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="text-2xl font-extrabold">{t("group.data")}</h1>
        <p className="max-w-2xl text-sm text-ink-soft">{t("dataIntro")}</p>
      </div>

      <label className="relative block max-w-md">
        <span className="sr-only">{t("dataSearch")}</span>
        <Search size={16} className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-ink-faint" />
        <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder={t("dataSearch")}
               className="input w-full ps-9" autoFocus />
      </label>

      {groups.length === 0 && <p className="text-sm text-ink-faint">{t("dataEmpty")}</p>}

      {groups.map((g) => (
        <section key={g.key} className="space-y-3" aria-labelledby={`data-group-${g.key}`}>
          <h2 id={`data-group-${g.key}`} className="text-xs font-bold uppercase tracking-wider text-ink-faint">{t(`group.${g.key}`)}</h2>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {g.sections.map((sec) => (
              <div key={sec.key} className="card flex flex-col p-4">
                <div className="flex items-center gap-2.5">
                  <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-cobalt-tint text-cobalt">{sectionIcon(sec.key, 18)}</span>
                  <div className="min-w-0">
                    <p className="truncate font-bold">{pick(sec.title, locale)}</p>
                    <p className="text-xs text-ink-faint">{t("tables", { count: sec.resources.length })}</p>
                  </div>
                </div>
                {t.has(`section.${sec.key}`) && <p className="mt-2 text-sm leading-snug text-ink-soft">{t(`section.${sec.key}`)}</p>}
                <ul className="mt-3 flex flex-wrap gap-1.5">
                  {sec.resources.map((r) => (
                    <li key={r.key}>
                      <Link href={`/admin/r/${r.key}`} className="inline-flex h-8 items-center rounded-full border border-line px-3 text-[13px] text-ink-soft hover:border-cobalt hover:text-cobalt">
                        {pick(r.title, locale)}
                      </Link>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}
