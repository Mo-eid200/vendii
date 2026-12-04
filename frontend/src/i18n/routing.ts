import { defineRouting } from "next-intl/routing";
import { createNavigation } from "next-intl/navigation";

export const locales = ["sq", "en", "it", "ar"] as const;
export type Locale = (typeof locales)[number];
export const rtlLocales: ReadonlySet<string> = new Set(["ar"]);

export const routing = defineRouting({
  locales,
  defaultLocale: "sq",
  localePrefix: "always",
});

export const { Link, redirect, usePathname, useRouter, getPathname } = createNavigation(routing);
