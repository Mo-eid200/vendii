import type { Metadata } from "next";
import { Bricolage_Grotesque, Figtree, IBM_Plex_Sans_Arabic } from "next/font/google";
import { cookies } from "next/headers";
import { notFound } from "next/navigation";
import { NextIntlClientProvider, hasLocale } from "next-intl";
import { getMessages, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense, type ReactNode } from "react";
import { Announcement } from "@/components/Announcement";
import { Footer } from "@/components/Footer";
import { MessagingDock } from "@/components/live/MessagingDock";
import { SupportChat } from "@/components/live/SupportChat";
import { Header } from "@/components/Header";
import { NavProgress } from "@/components/NavProgress";
import { Providers } from "@/components/Providers";
import { DEFAULT_THEME, isTheme, THEME_COOKIE, type Theme } from "@/lib/theme";
import { api } from "@/lib/api";
import { routing, rtlLocales } from "@/i18n/routing";
import "../globals.css";

const display = Bricolage_Grotesque({ subsets: ["latin", "latin-ext"], variable: "--font-bricolage", display: "swap" });
const body = Figtree({ subsets: ["latin", "latin-ext"], variable: "--font-figtree", display: "swap" });
const arabic = IBM_Plex_Sans_Arabic({ subsets: ["arabic"], weight: ["400", "500", "600", "700"], variable: "--font-arabic", display: "swap" });

export const viewport = { themeColor: "#15171b", width: "device-width", initialScale: 1 };

export function generateStaticParams() {
  return routing.locales.map((locale) => ({ locale }));
}

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "brand" });
  return {
    title: { default: "VENDII", template: "%s · VENDII" },
    description: t("description"),
    authors: [{ name: "OpenQCore" }],
    alternates: { languages: Object.fromEntries(routing.locales.map((l) => [l, `/${l}`])) },
    manifest: "/manifest.webmanifest",
    applicationName: "VENDII",
    appleWebApp: { capable: true, title: "VENDII", statusBarStyle: "default" },
  };
}

export default async function LocaleLayout({ children, params }: { children: ReactNode; params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  if (!hasLocale(routing.locales, locale)) notFound();
  setRequestLocale(locale);
  const messages = await getMessages();
  // Visitor's choice (cookie) → owner's default (Dashboard → Settings → site.default_theme) → graphite (dark).
  const chosen = (await cookies()).get(THEME_COOKIE)?.value;
  const siteDefault = chosen ? null : await api<{ settings: Record<string, unknown> }>("/v1/site/config", { locale, revalidate: 300 })
    .then((c) => c.settings["site.default_theme"]).catch(() => null);
  const theme: Theme = [chosen, siteDefault].find(isTheme) ?? DEFAULT_THEME;

  return (
    <html lang={locale} dir={rtlLocales.has(locale) ? "rtl" : "ltr"} data-theme={theme} suppressHydrationWarning
          className={`${display.variable} ${body.variable} ${arabic.variable}`}>
      <body className="min-h-dvh">
        <NextIntlClientProvider locale={locale} messages={messages}>
          <Providers>
            <Announcement />
            <Suspense fallback={null}><NavProgress /></Suspense>
            <Header theme={theme} />
            <main className="min-h-[70dvh]">{children}</main>
            <Footer />
            <SupportChat />
            <MessagingDock />
          </Providers>
        </NextIntlClientProvider>
      </body>
    </html>
  );
}
