import { notFound } from "next/navigation";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { LEGAL_KINDS, legalDoc, type LegalKind } from "@/lib/legal";

export const revalidate = 3600;

type Params = { locale: string; doc: string };

async function facts() {
  const s = await api<{ settings: Record<string, unknown> }>("/v1/site/config").then((c) => c.settings).catch(() => ({} as Record<string, unknown>));
  const str = (k: string, d: string) => (typeof s[k] === "string" && s[k] ? (s[k] as string) : d);
  return {
    company: str("legal.company_name", "OpenQCore Albania"),
    nipt: str("legal.company_nipt", ""),
    address: str("legal.company_address", "Tirana, Albania"),
    email: str("legal.privacy_email", "privacy@vendii.com"),
    support: str("site.support_email", "support@vendii.com"),
    updated: str("legal.updated_at", "2026-12-04"),
  };
}

export async function generateMetadata({ params }: { params: Promise<Params> }) {
  const { locale, doc } = await params;
  if (!LEGAL_KINDS.includes(doc as LegalKind)) return {};
  const { doc: d } = legalDoc(locale, doc as LegalKind, await facts());
  return { title: `${d.title} | VENDII` };
}

export default async function LegalPage({ params }: { params: Promise<Params> }) {
  const { locale, doc } = await params;
  if (!LEGAL_KINDS.includes(doc as LegalKind)) notFound();
  setRequestLocale(locale);
  const t = await getTranslations("legal");
  const f = await facts();
  const { doc: d, translated } = legalDoc(locale, doc as LegalKind, f);
  const updated = new Intl.DateTimeFormat(locale, { dateStyle: "long" }).format(new Date(f.updated));
  return (
    <div className="container-page grid gap-10 py-10 lg:grid-cols-[240px_1fr] lg:py-14">
      <nav aria-label={t("contents")} className="lg:sticky lg:top-24 lg:self-start">
        <div className="mb-5 flex gap-1 rounded-[var(--radius-control)] bg-surface p-1 ring-1 ring-line">
          {LEGAL_KINDS.map((k) => (
            <Link key={k} href={`/legal/${k}`} aria-current={k === doc ? "page" : undefined}
                  className={`flex-1 rounded-[11px] px-3 py-2 text-center text-sm font-semibold ${k === doc ? "bg-cobalt text-on-cobalt" : "text-ink-soft hover:text-ink"}`}>
              {t(k)}
            </Link>
          ))}
        </div>
        <p className="mb-2 text-sm font-semibold text-ink-faint">{t("contents")}</p>
        <ol className="space-y-1.5 text-sm">
          {d.sections.map((s, i) => (
            <li key={s.id}><a href={`#${s.id}`} className="flex gap-2 text-ink-soft hover:text-ink"><span className="tabular text-ink-faint">{i + 1}.</span> {s.h}</a></li>
          ))}
        </ol>
      </nav>
      <article className="max-w-[68ch]">
        <h1 className="display text-[40px] font-bold leading-tight">{d.title}</h1>
        <p className="mt-2 text-sm text-ink-faint">{t("updated", { date: updated })}</p>
        {!translated && <p className="mt-4 rounded-lg bg-signal-tint p-3 text-sm">{t("englishOnly")}</p>}
        <p className="mt-6 text-[17px] leading-relaxed text-ink">{d.intro}</p>
        {d.sections.map((s, i) => (
          <section key={s.id} id={s.id} className="mt-10 scroll-mt-24">
            <h2 className="text-xl font-bold"><span className="me-2 tabular text-ink-faint">{i + 1}.</span>{s.h}</h2>
            {s.p.map((p, j) => <p key={j} className="mt-3 leading-relaxed text-ink-soft">{p}</p>)}
          </section>
        ))}
        <p className="mt-12 border-t border-line pt-6 text-sm text-ink-faint">{t("operator", { company: f.company })}</p>
      </article>
    </div>
  );
}
