import { useTranslations } from "next-intl";
import { Link } from "@/i18n/routing";

export function Footer() {
  const t = useTranslations("footer");
  const year = new Date().getFullYear();
  return (
    <footer className="mt-10 border-t border-line bg-surface">
      <div className="container-page grid gap-8 py-10 sm:grid-cols-2 lg:grid-cols-4">
        <div>
          <p className="display text-xl font-bold">VENDII<span className="text-cobalt">.</span></p>
          <p className="mt-2 max-w-xs text-sm text-ink-soft">{t("about")}</p>
        </div>
        <FooterCol title={t("buy")} links={[
          [t("homes"), { pathname: "/search", query: { sector: "real_estate" } }],
          [t("vehicles"), { pathname: "/search", query: { sector: "vehicles" } }],
          [t("pros"), "/pros"],
        ]} />
        <FooterCol title={t("sell")} links={[[t("post"), "/sell"], [t("import"), "/sell?import=1"], [t("dashboard"), "/account"]]} />
        <FooterCol title={t("safety")} links={[[t("verify"), "/account/verification"], [t("privacy"), "/account/security"]]} />
      </div>
      <div className="container-page border-t border-line py-5 text-sm text-ink-soft">© {year} VENDII</div>
    </footer>
  );
}

type Href = string | { pathname: string; query?: Record<string, string> };
function FooterCol({ title, links }: { title: string; links: [string, Href][] }) {
  return (
    <nav aria-label={title}>
      <p className="font-semibold">{title}</p>
      <ul className="mt-3 space-y-2 text-sm text-ink-soft">
        {links.map(([label, href]) => <li key={label}><Link href={href} className="hover:text-ink">{label}</Link></li>)}
      </ul>
    </nav>
  );
}
