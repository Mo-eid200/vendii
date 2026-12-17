import { BadgeCheck, Building2, CalendarClock } from "lucide-react";
import { getTranslations } from "next-intl/server";
import { FadeImg } from "@/components/motion/FadeImg";
import { Link } from "@/i18n/routing";
import { formatMoney } from "@/lib/format";
import { bedroomsLabel, handoverQuarter, type ProjectCard as Card } from "@/lib/projects";

/** A new-build project in a grid: photo, stage and progress, handover, from price and the developer. */
export async function ProjectCard({ p, locale, priority = false, showDeveloper = true }: {
  p: Card; locale: string; priority?: boolean; showDeveloper?: boolean;
}) {
  const t = await getTranslations("projects");
  const q = handoverQuarter(p.handover_on);
  const price = p.price_from ? formatMoney(p.price_from, locale) : null;
  const beds = bedroomsLabel(p.bedrooms, t("studio"));
  return (
    <Link href={`/projects/${p.slug}`} className="panel group block overflow-hidden transition hover:border-ink/20 hover:shadow-md">
      <div className="relative aspect-[4/3] bg-canvas">
        {p.cover?.card ? (
          <FadeImg src={p.cover.card} alt="" className="h-full w-full object-cover transition duration-300 group-hover:scale-[1.02]"
                   loading={priority ? "eager" : "lazy"} />
        ) : (
          <span className="flex h-full items-center justify-center text-ink-faint"><Building2 size={40} aria-hidden /></span>
        )}
        <span className={`absolute start-3 top-3 rounded-full px-2.5 py-1 text-xs font-semibold shadow-sm ${
          p.stage === "completed" ? "bg-trust text-white" : p.stage === "planned" ? "bg-surface text-ink" : "bg-cobalt text-on-cobalt"}`}>
          {t(`stage.${p.stage}`)}
        </span>
      </div>
      <div className="space-y-2 p-4">
        <h3 className="line-clamp-1 text-lg font-bold" dir="auto">{p.name}</h3>
        {p.location && <p className="line-clamp-1 text-sm text-ink-soft">{p.location.name}</p>}
        {p.stage !== "planned" && (
          <div className="flex items-center gap-2" aria-label={t("progressLabel", { n: p.progress })}>
            <span className="h-1.5 flex-1 overflow-hidden rounded-full bg-canvas">
              <span className="block h-full rounded-full bg-cobalt" style={{ width: `${p.progress}%` }} />
            </span>
            <span className="tabular text-xs font-semibold text-ink-soft">{p.progress}%</span>
          </div>
        )}
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
          {p.stage === "completed"
            ? <span className="text-trust">{t("readyToMoveIn")}</span>
            : q && <span className="inline-flex items-center gap-1 text-ink-soft"><CalendarClock size={14} aria-hidden />{t("handoverQ", q)}</span>}
          {beds && <span className="text-ink-soft">{t("bedroomsShort", { range: beds })}</span>}
        </div>
        <div className="flex items-end justify-between gap-3 pt-1">
          <p className="text-sm">
            {price ? <>{t("from")} <span className="text-lg font-bold tabular">{price}</span></> : <span className="text-ink-soft">{t("priceOnRequest")}</span>}
          </p>
          {p.units_available > 0 && <span className="text-xs text-ink-faint">{t("unitsAvailable", { n: p.units_available })}</span>}
        </div>
        {showDeveloper && (
          <p className="flex items-center gap-1.5 border-t border-line pt-2 text-xs text-ink-soft">
            <span className="truncate" dir="auto">{p.developer.name}</span>
            {p.developer.verified && <BadgeCheck size={14} className="shrink-0 text-trust" aria-label={t("verifiedDeveloper")} />}
          </p>
        )}
      </div>
    </Link>
  );
}
