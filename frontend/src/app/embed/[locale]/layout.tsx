import type { Metadata } from "next";
import { Bricolage_Grotesque, Figtree, IBM_Plex_Sans_Arabic } from "next/font/google";
import { cookies } from "next/headers";
import { notFound } from "next/navigation";
import { NextIntlClientProvider, hasLocale } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";
import type { ReactNode } from "react";
import { Providers } from "@/components/Providers";
import { routing, rtlLocales } from "@/i18n/routing";
import { DEFAULT_THEME, isTheme, THEME_COOKIE } from "@/lib/theme";
import "../../globals.css";

const display = Bricolage_Grotesque({ subsets: ["latin", "latin-ext"], variable: "--font-bricolage", display: "swap" });
const body = Figtree({ subsets: ["latin", "latin-ext"], variable: "--font-figtree", display: "swap" });
const arabic = IBM_Plex_Sans_Arabic({ subsets: ["arabic"], weight: ["400", "500", "600", "700"], variable: "--font-arabic", display: "swap" });

export const metadata: Metadata = { title: "VENDII", robots: { index: false, follow: false } };

/**
 * Pages shown inside the messages bar (opened from its gear): no header, footer or bar of their own, and every link
 * opens in the page around the bar, not inside it. Only the bar may frame them (next.config.ts).
 */
export default async function EmbedLayout({ children, params }: { children: ReactNode; params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  if (!hasLocale(routing.locales, locale)) notFound();
  setRequestLocale(locale);
  const messages = await getMessages();
  const chosen = (await cookies()).get(THEME_COOKIE)?.value;
  const theme = isTheme(chosen) ? chosen : DEFAULT_THEME;
  return (
    <html lang={locale} dir={rtlLocales.has(locale) ? "rtl" : "ltr"} data-theme={theme} suppressHydrationWarning
          className={`${display.variable} ${body.variable} ${arabic.variable}`}>
      <head><base target="_top" /></head>
      <body className="min-h-dvh bg-surface">
        <NextIntlClientProvider locale={locale} messages={messages}>
          <Providers>{children}</Providers>
        </NextIntlClientProvider>
      </body>
    </html>
  );
}
