import { getTranslations, setRequestLocale } from "next-intl/server";
import { PlanCard } from "@/components/billing/bits";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import type { Plan } from "@/lib/types";

type For = "people" | "business";

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "pricing" });
  return { title: `${t("title")} | VENDII`, description: t("subtitle") };
}

/** Public price list: what is free, what a plan adds, for people and for businesses. */
export default async function Pricing({ params, searchParams }: {
  params: Promise<{ locale: string }>; searchParams: Promise<{ for?: string }>;
}) {
  const { locale } = await params;
  const sp = await searchParams;
  setRequestLocale(locale);
  const t = await getTranslations("pricing");
  const tb = await getTranslations("billing");
  const who: For = sp.for === "business" ? "business" : "people";
  const plans = await api<Plan[]>("/v1/plans", {
    locale, revalidate: 300, query: { audience: who === "business" ? "organization" : "individual" },
  }).catch(() => [] as Plan[]);

  return (
    <div className="container-page py-8 sm:py-12">
      <h1 className="max-w-3xl text-[34px] font-bold leading-tight sm:text-[44px]">{t("title")}</h1>
      <p className="mt-3 max-w-2xl text-lg text-ink-soft">{t("subtitle")}</p>

      <nav aria-label={t("for")} className="mt-6 inline-grid grid-cols-2 rounded-[var(--radius-control)] bg-canvas p-1 text-sm font-semibold ring-1 ring-line">
        {(["people", "business"] as const).map((k) => (
          <Link key={k} href={k === "people" ? "/pricing" : "/pricing?for=business"} aria-current={who === k ? "page" : undefined}
                className={`flex h-10 items-center justify-center rounded-[11px] px-5 transition-colors ${who === k ? "bg-surface text-ink shadow-[var(--shadow-card)] ring-1 ring-line" : "text-ink-soft hover:text-ink"}`}>
            {t(`tab.${k}`)}
          </Link>
        ))}
      </nav>

      {plans.length ? (
        <div className="mt-8 grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {plans.map((p) => (
            <PlanCard key={p.key} plan={p} action={
              <Link href={p.price_amount > 0 ? "/account/plan" : who === "business" ? "/account/workspace" : "/sell"}
                    className={p.price_amount > 0 ? "btn-primary w-full" : "btn-outline w-full"}>
                {p.price_amount > 0 ? tb("choose", { name: p.name }) : who === "business" ? t("startBusiness") : t("startFree")}
              </Link>
            } />
          ))}
        </div>
      ) : (
        <p className="panel mt-8 p-8 text-center text-ink-soft">{t("unavailable")}</p>
      )}

      <section aria-labelledby="how" className="mt-12 grid gap-6 lg:grid-cols-[1fr_2fr]">
        <h2 id="how" className="text-2xl font-bold">{t("howTitle")}</h2>
        <dl className="grid gap-5 sm:grid-cols-2">
          {(["negotiation", "credits", "runOut", "noAuto"] as const).map((k) => (
            <div key={k}>
              <dt className="font-semibold">{t(`how.${k}.q`)}</dt>
              <dd className="mt-1 text-sm text-ink-soft">{t(`how.${k}.a`)}</dd>
            </div>
          ))}
        </dl>
      </section>
    </div>
  );
}
