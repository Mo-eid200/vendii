import type { Metadata } from "next";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { locales } from "@/i18n/routing";
import { api } from "@/lib/api";
import { RentView } from "./RentView";

type SP = Record<string, string | string[] | undefined>;
type Country = { code: string; name: string; default_currency: string; timezone: string };

export async function generateMetadata({ params, searchParams }: { params: Promise<{ locale: string }>; searchParams: Promise<SP> }): Promise<Metadata> {
  const { locale } = await params;
  const sp = await searchParams;
  const t = await getTranslations({ locale, namespace: "carRental.section" });
  const country = await api<Country>("/v1/geo/country", { locale, revalidate: 3600 }).catch(() => null);
  // The plain rental page is for search engines; a page per set of dates and filters is not.
  const deep = Object.keys(sp).length > 0;
  return {
    title: country ? t("metaTitle", { country: country.name }) : t("title"),
    description: t("intro"),
    robots: deep ? { index: false, follow: true } : undefined,
    alternates: {
      canonical: `/${locale}/rent`,
      languages: { ...Object.fromEntries(locales.map((l) => [l, `/${l}/rent`])), "x-default": "/sq/rent" },
    },
  };
}

export default async function RentPage({ params, searchParams }: { params: Promise<{ locale: string }>; searchParams: Promise<SP> }) {
  const { locale } = await params;
  setRequestLocale(locale);
  return <RentView locale={locale} sp={await searchParams} />;
}
