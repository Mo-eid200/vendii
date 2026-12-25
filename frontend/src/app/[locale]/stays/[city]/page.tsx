import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { locales } from "@/i18n/routing";
import { goCity } from "@/lib/goCities";
import { StaysView } from "../StaysView";

type SP = Record<string, string | string[] | undefined>;
type P = Promise<{ locale: string; city: string }>;

export async function generateMetadata({ params, searchParams }: { params: P; searchParams: Promise<SP> }): Promise<Metadata> {
  const { locale, city: slug } = await params;
  const city = await goCity(locale, slug);
  if (!city) return {};
  const t = await getTranslations({ locale, namespace: "stays.page" });
  const sp = await searchParams;
  return {
    title: t("cityMetaTitle", { city: city.name }),
    description: t("cityIntro", { city: city.name }),
    // The city's own page is for search engines; one per set of dates and filters is not.
    robots: Object.keys(sp).length > 0 ? { index: false, follow: true } : undefined,
    alternates: {
      canonical: `/${locale}/stays/${city.slug}`,
      languages: { ...Object.fromEntries(locales.map((l) => [l, `/${l}/stays/${city.slug}`])), "x-default": `/sq/stays/${city.slug}` },
    },
  };
}

/** One city's own page: the same search, opened on that city, with its own title for search engines. */
export default async function StaysCityPage({ params, searchParams }: { params: P; searchParams: Promise<SP> }) {
  const { locale, city: slug } = await params;
  setRequestLocale(locale);
  const city = await goCity(locale, slug);
  if (!city) notFound();
  return <StaysView locale={locale} sp={await searchParams} city={city} />;
}
