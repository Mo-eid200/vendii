import type { Metadata } from "next";
import { Building2, Map as MapIcon } from "lucide-react";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { MapView } from "@/components/MapView";
import { Pagination } from "@/components/Pagination";
import { ProjectCard } from "@/components/projects/ProjectCard";
import { Link, locales } from "@/i18n/routing";
import { api } from "@/lib/api";
import { PROJECT_STAGES, type ProjectCard as Card, type ProjectStage } from "@/lib/projects";

const PAGE = 24;

type Search = Promise<{ stage?: string; handover?: string; place?: string; developer?: string; page?: string; view?: string }>;

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "projects" });
  return {
    title: t("metaTitle"),
    description: t("metaDescription"),
    alternates: {
      canonical: `/${locale}/projects`,
      languages: { ...Object.fromEntries(locales.map((l) => [l, `/${l}/projects`])), "x-default": "/sq/projects" },
    },
  };
}

/** Every published new-build project in the country: filter by stage and handover year, list or map. */
export default async function ProjectsPage({ params, searchParams }: { params: Promise<{ locale: string }>; searchParams: Search }) {
  const { locale } = await params;
  setRequestLocale(locale);
  const sp = await searchParams;
  const t = await getTranslations("projects");
  const stage = PROJECT_STAGES.includes(sp.stage as ProjectStage) ? sp.stage : undefined;
  const year = new Date().getFullYear();
  const handover = /^\d{4}$/.test(sp.handover ?? "") && Number(sp.handover) >= year && Number(sp.handover) <= year + 8
    ? Number(sp.handover) : undefined;
  const place = /^[a-z0-9_]+(\.[a-z0-9_]+)*$/.test(sp.place ?? "") ? sp.place : undefined;
  const developer = /^[a-z0-9_.-]{2,80}$/i.test(sp.developer ?? "") ? sp.developer : undefined;
  const page = Math.max(1, Math.min(200, Number(sp.page) || 1));
  const map = sp.view === "map";
  const data = await api<{ items: Card[]; total: number }>("/v1/projects", {
    locale, revalidate: 120,
    query: { stage, handover_by: handover, location: place, developer, limit: map ? 60 : PAGE, offset: map ? 0 : (page - 1) * PAGE },
  }).catch(() => ({ items: [] as Card[], total: 0 }));
  const keep: Record<string, string> = { ...(stage ? { stage } : {}), ...(handover ? { handover: String(handover) } : {}), ...(place ? { place } : {}), ...(developer ? { developer } : {}) };
  /** The current filters with one changed; a filter set to undefined is dropped, not sent empty. */
  const withF = (k: string, v: string | undefined) => {
    const { [k]: _drop, ...rest } = keep;
    return { pathname: "/projects", query: v ? { ...rest, [k]: v } : rest };
  };
  const points = data.items.filter((p) => p.point).map((p) => ({ lat: p.point!.lat, lng: p.point!.lng, label: p.name, href: `/${locale}/projects/${p.slug}` }));

  return (
    <div className="container-page py-6 sm:py-10">
      <header className="max-w-3xl">
        <h1 className="display text-[32px] font-bold leading-tight sm:text-[44px]">{t("title")}</h1>
        <p className="mt-2 text-lg text-ink-soft">{t("intro")}</p>
      </header>

      <div className="mt-6 flex flex-wrap items-center gap-1.5">
        <Link href={withF("stage", undefined)} className={`chip ${!stage ? "chip-on" : ""}`}>{t("allStages")}</Link>
        {PROJECT_STAGES.map((s) => (
          <Link key={s} href={withF("stage", s)} className={`chip ${stage === s ? "chip-on" : ""}`}
                aria-current={stage === s ? "true" : undefined}>{t(`stage.${s}`)}</Link>
        ))}
        <span className="mx-1 h-5 w-px bg-line" aria-hidden />
        {[year, year + 1, year + 2, year + 3].map((y) => (
          <Link key={y} href={withF("handover", handover === y ? undefined : String(y))}
                className={`chip ${handover === y ? "chip-on" : ""}`}>{t("handoverBy", { year: y })}</Link>
        ))}
        <Link href={{ pathname: "/projects", query: { ...keep, ...(map ? {} : { view: "map" }) } }} className="btn-outline ms-auto h-10">
          {map ? <><Building2 size={16} aria-hidden /> {t("asList")}</> : <><MapIcon size={16} aria-hidden /> {t("onMap")}</>}
        </Link>
      </div>

      <p className="mt-4 text-sm text-ink-soft">{t("count", { n: data.total })}</p>

      {data.items.length === 0 ? (
        <div className="panel mt-4 p-10 text-center text-ink-soft">{t("empty")}</div>
      ) : map ? (
        <div className="mt-4"><MapView points={points} height={560} zoom={11} ariaLabel={t("mapLabel")} /></div>
      ) : (
        <>
          <div className="mt-4 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {data.items.map((p, i) => <ProjectCard key={p.slug} p={p} locale={locale} priority={i < 3} />)}
          </div>
          <Pagination page={page} pages={Math.ceil(data.total / PAGE)} pathname="/projects" query={keep} />
        </>
      )}
    </div>
  );
}
