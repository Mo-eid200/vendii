"use client";

import { useQuery } from "@tanstack/react-query";
import { Bus, Dumbbell, GraduationCap, Hospital, Navigation, Pill, ShoppingCart, TrainFront, Trees } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { api } from "@/lib/api";
import { intlLocale } from "@/lib/format";

interface Place { kind: string; name: string | null; distance_m: number; walk_min: number; lat: number; lng: number }

const ICONS: Record<string, typeof Bus> = {
  bus_stop: Bus, train_station: TrainFront, school: GraduationCap, hospital: Hospital,
  pharmacy: Pill, supermarket: ShoppingCart, park: Trees, gym: Dumbbell,
};
const ORDER = ["bus_stop", "train_station", "supermarket", "school", "pharmacy", "hospital", "park", "gym"];

export function googleMapsUrl(lat: number, lng: number, directions = false): string {
  return directions
    ? `https://www.google.com/maps/dir/?api=1&destination=${lat},${lng}`
    : `https://www.google.com/maps/search/?api=1&query=${lat},${lng}`;
}

/** "Open in Google Maps" and "Directions" for the point buyers are allowed to see. */
export function MapLinks({ lat, lng }: { lat: number; lng: number }) {
  const t = useTranslations("listing");
  return (
    <div className="mt-3 flex flex-wrap gap-2">
      <a href={googleMapsUrl(lat, lng)} target="_blank" rel="noopener noreferrer" className="btn-outline h-10 px-4 text-sm">
        {t("openInMaps")}
      </a>
      <a href={googleMapsUrl(lat, lng, true)} target="_blank" rel="noopener noreferrer" className="btn-outline h-10 gap-2 px-4 text-sm">
        <Navigation size={15} /> {t("directions")}
      </a>
    </div>
  );
}

/** The nearest stop, station, shop, school… with walking time. Nothing renders when the area has no data. */
export function Nearby({ listingId }: { listingId: string }) {
  const t = useTranslations("listing");
  const locale = useLocale();
  const q = useQuery({
    queryKey: ["nearby", listingId],
    queryFn: () => api<{ items: Place[] }>(`/v1/listings/${listingId}/nearby`),
    staleTime: 3_600_000,
    retry: false,
  });
  if (q.isLoading) {
    return <div className="mt-6 grid gap-2 sm:grid-cols-2" aria-hidden>{[0, 1, 2, 3].map((i) => <div key={i} className="h-14 animate-pulse rounded-xl bg-line" />)}</div>;
  }
  const items = q.data?.items ?? [];
  if (!items.length) return null;

  // Up to two of each kind, nearest first; transport leads.
  const byKind = new Map<string, Place[]>();
  for (const p of [...items].sort((a, b) => a.distance_m - b.distance_m)) {
    const list = byKind.get(p.kind) ?? [];
    if (list.length < 2) byKind.set(p.kind, [...list, p]);
  }
  const kinds = ORDER.filter((k) => byKind.has(k));
  const nearestStop = [...(byKind.get("bus_stop") ?? []), ...(byKind.get("train_station") ?? [])].sort((a, b) => a.distance_m - b.distance_m)[0];
  const dist = (m: number) => m < 1000
    ? t("meters", { n: new Intl.NumberFormat(intlLocale(locale)).format(Math.round(m / 10) * 10) })
    : t("km", { n: new Intl.NumberFormat(intlLocale(locale), { maximumFractionDigits: 1 }).format(m / 1000) });

  return (
    <div className="mt-6">
      <h3 className="text-lg font-bold">{t("nearbyTitle")}</h3>
      {nearestStop && (
        <p className="mt-1 text-sm text-ink-soft">
          {t("nearestStop", { name: nearestStop.name || t(`poi.${nearestStop.kind}`), min: nearestStop.walk_min })}
        </p>
      )}
      <ul className="mt-3 grid gap-2 sm:grid-cols-2">
        {kinds.flatMap((k) => byKind.get(k)!.map((p, i) => {
          const Icon = ICONS[k] ?? Bus;
          return (
            <li key={`${k}-${i}`}>
              <a href={googleMapsUrl(p.lat, p.lng)} target="_blank" rel="noopener noreferrer"
                 className="flex items-center gap-3 rounded-xl border border-line p-3 transition hover:border-cobalt/50">
                <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-cobalt-tint text-cobalt"><Icon size={17} /></span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-semibold" dir="auto">{p.name || t(`poi.${k}`)}</span>
                  <span className="block text-xs text-ink-soft">{t(`poi.${k}`)} · {dist(p.distance_m)}</span>
                </span>
                <span className="shrink-0 text-sm font-semibold tabular-nums text-ink-soft">{t("walkMin", { n: p.walk_min })}</span>
              </a>
            </li>
          );
        }))}
      </ul>
      <p className="mt-2 text-xs text-ink-faint">{t("nearbySource")}</p>
    </div>
  );
}
