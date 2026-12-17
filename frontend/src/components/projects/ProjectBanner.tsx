import { Building2, ChevronRight } from "lucide-react";
import { getTranslations } from "next-intl/server";
import { Link } from "@/i18n/routing";
import { handoverQuarter, type ListingProject } from "@/lib/projects";

/** On a unit's listing page: the new-build project it belongs to, with its stage and handover. */
export async function ProjectBanner({ project }: { project: ListingProject }) {
  const t = await getTranslations("projects");
  const q = handoverQuarter(project.handover_on);
  const when = project.stage === "completed" ? t("readyToMoveIn") : q ? t("handoverQ", q) : t(`stage.${project.stage}`);
  return (
    <Link href={`/projects/${project.slug}`}
          className="mt-4 flex items-center gap-3 rounded-[var(--radius-card)] border border-cobalt/30 bg-cobalt-tint p-3 transition hover:border-cobalt">
      <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-cobalt text-on-cobalt"><Building2 size={20} aria-hidden /></span>
      <span className="min-w-0 flex-1">
        <span className="block text-xs font-semibold text-cobalt">{t("partOf")}</span>
        <span className="block truncate font-semibold" dir="auto">{project.name}</span>
        <span className="block text-sm text-ink-soft">{when}{project.stage === "under_construction" ? ` · ${t("progressLabel", { n: project.progress })}` : ""}</span>
      </span>
      <ChevronRight size={18} className="shrink-0 text-cobalt rtl:rotate-180" aria-hidden />
    </Link>
  );
}
