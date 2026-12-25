import type { Metadata } from "next";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { locales } from "@/i18n/routing";
import { api } from "@/lib/api";
import { StaysView } from "./StaysView";

type SP = Record<string, string | string[] | undefined>;
type Country = { code: string; name: string; default_currency: string; timezone: string };

export async function generateMetadata({ params, searchParams }: { params: Promise<{ locale: string }>; searchParams: Promise<SP> }): Promise<Metadata> {
  const { locale } = await params;
  const sp = await searchParams;
  const t = await getTranslations({ locale, namespace: "stays.page" });
  const country = await api<Country>("/v1/geo/country", { locale, revalidate: 3600 }).catch(() => null);
  return {
    title: country ? t("metaTitle", { country: country.name }) : t("title"),
    description: t("intro"),
    // The plain Stays page is for search engines; a page for each set of dates and filters is not.
    robots: Object.keys(sp).length > 0 ? { index: false, follow: true } : undefined,
    alternates: {
      canonical: `/${locale}/stays`,
      languages: { ...Object.fromEntries(locales.map((l) => [l, `/${l}/stays`])), "x-default": "/sq/stays" },
    },
  };
}

export default async function StaysPage({ params, searchParams }: { params: Promise<{ locale: string }>; searchParams: Promise<SP> }) {
  const { locale } = await params;
  setRequestLocale(locale);
  return <StaysView locale={locale} sp={await searchParams} />;
}
