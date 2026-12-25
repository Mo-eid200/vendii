
import { Logo } from "@/components/Logo";
import { useTranslations } from "next-intl";
import { Link } from "@/i18n/routing";

export function Footer() {
  const t = useTranslations("footer");
  const year = new Date().getFullYear();

  return (
    <footer className="mt-10 border-t border-line bg-surface">
      <div className="container-page grid gap-8 py-10 sm:grid-cols-2 lg:grid-cols-[1.4fr_repeat(4,minmax(0,1fr))]">
        <div>
          <Link href="/" aria-label="VENDII" className="inline-flex">
            <Logo className="h-14" />
          </Link>

          <p className="mt-2 max-w-xs text-sm text-ink-soft">
            {t("about")}
          </p>
        </div>

        <FooterCol title={t("buy")} links={[
          [t("homes"), { pathname: "/search", query: { sector: "real_estate" } }],
          [t("property"), "/property"],
          [t("newProjects"), "/projects"],
          [t("vehicles"), { pathname: "/search", query: { sector: "vehicles" } }],
          [t("vehiclesHub"), "/vehicles"],
          [t("jobs"), { pathname: "/search", query: { sector: "jobs" } }],
          [t("pros"), "/pros"],
        ]} />

        {/* VENDII Go has its own column, as it has its own place in the header: renting by the day, booked here. */}
        <FooterCol title="VENDII Go" links={[
          [t("rentCar"), "/rent"],
          [t("stays"), "/stays"],
          [t("goList"), "/sell?go=1"],
        ]} />

        <FooterCol title={t("sell")} links={[
          [t("post"), "/sell"],
          [t("import"), "/sell?import=1"],
          [t("pricing"), "/pricing"],
          [t("business"), { pathname: "/pricing", query: { for: "business" } }],
          [t("advertise"), "/advertise"],
          [t("dashboard"), "/account"],
        ]} />

        <FooterCol title={t("safety")} links={[
          [t("verify"), "/account/verification"],
          [t("terms"), "/legal/terms"],
          [t("privacy"), "/legal/privacy"],
          [t("security"), "/account/security"],
        ]} />
      </div>

      <div className="container-page flex flex-wrap items-center justify-between gap-2 border-t border-line pb-20 pt-5 text-sm sm:pb-5 sm:pe-36 text-ink-soft">
        <span>© {year} VENDII</span>
        <span>{t("builtBy")}</span>
      </div>
    </footer>
  );
}

type Href = string | { pathname: string; query?: Record<string, string> };

function FooterCol({
  title,
  links,
}: {
  title: string;
  links: [string, Href][];
}) {
  return (
    <nav aria-label={title}>
      <p className="font-semibold">{title}</p>
      <ul className="mt-3 space-y-2 text-sm text-ink-soft">
        {links.map(([label, href]) => (
          <li key={label}>
            <Link href={href} className="hover:text-ink">
              {label}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}
