"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BellRing, Trash2 } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { ListingCard } from "@/components/ListingCard";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import type { ListingCard as Card, Hunt } from "@/lib/types";
import { HuntButton } from "@/components/deals/HuntButton";

interface Saved { id: string; name: string | null; natural_query: string | null; params: Record<string, string>; notify: string; created_at: string }

export default function SavedPage() {
  const t = useTranslations("saved");
  const ttx = useTranslations("tx");
  const tp = useTranslations("period");
  const tl = useTranslations("listing");
  const locale = useLocale();
  const qc = useQueryClient();
  const searches = useQuery({ queryKey: ["saved-searches"], queryFn: () => api<Saved[]>("/v1/saved-searches") });
  const hunts = useQuery({ queryKey: ["hunts"], queryFn: () => api<Hunt[]>("/v1/me/hunts") });
  const huntFor = (id: string) => hunts.data?.find((h) => h.saved_search_id === id);
  const listings = useQuery({ queryKey: ["saved-listings"], queryFn: () => api<Card[]>("/v1/me/saved-listings") });
  const labels = {
    tx: { sale: ttx("sale"), rent_long: ttx("rent_long"), rent_short: ttx("rent_short") },
    period: Object.fromEntries(["once", "month", "night", "week", "day", "year", "hour"].map((p) => [p, tp(p)])),
    priceOnRequest: tl("priceOnRequest"),
  };
  return (
    <div className="space-y-8">
      <h1 className="text-[30px] font-bold">{t("title")}</h1>
      <section>
        <h2 className="mb-3 text-xl font-bold">{t("searches")}</h2>
        {searches.data?.length ? (
          <ul className="space-y-2">
            {searches.data.map((s) => (
              <li key={s.id} className="panel flex flex-wrap items-center gap-3 p-4">
                <BellRing size={18} className="text-cobalt" />
                <Link href={{ pathname: "/search", query: s.params }} className="min-w-0 flex-1">
                  <span className="block truncate font-semibold" dir="auto">{s.name ?? s.natural_query ?? Object.values(s.params).join(", ")}</span>
                  <span className="text-sm text-ink-soft">{t(`notify.${s.notify}`)}</span>
                </Link>
                <HuntButton savedSearchId={s.id} hunt={huntFor(s.id)} />
                <button className="btn-icon" aria-label={t("delete")} onClick={async () => {
                  await api(`/v1/saved-searches/${s.id}`, { method: "DELETE" }).catch(() => undefined);
                  void qc.invalidateQueries({ queryKey: ["saved-searches"] });
                }}><Trash2 size={16} /></button>
              </li>
            ))}
          </ul>
        ) : <p className="panel p-6 text-ink-soft">{t("noSearches")}</p>}
      </section>
      <section>
        <h2 className="mb-3 text-xl font-bold">{t("favourites")}</h2>
        {listings.data?.length ? (
          <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
            {listings.data.map((item) => <ListingCard key={item.id} item={item} locale={locale} labels={labels} />)}
          </div>
        ) : <p className="panel p-6 text-ink-soft">{t("noFavourites")}</p>}
      </section>
    </div>
  );
}
