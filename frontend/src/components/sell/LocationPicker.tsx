"use client";

import "maplibre-gl/dist/maplibre-gl.css";
import { Crosshair, Eye, EyeOff, Link2, Loader2, MapPin } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";

const STYLE_URL = process.env.NEXT_PUBLIC_MAP_STYLE_URL ?? "https://tiles.openfreemap.org/styles/liberty";

export type Precision = "exact" | "approximate" | "area";
export interface PinValue {
  point: { lat: number; lng: number } | null;
  precision: Precision;
  street: string;
  building: string;
}

/** Coordinates from a pasted Google Maps / Apple Maps / OpenStreetMap link, or "41.3275, 19.8187". */
export function coordsFromText(text: string): { lat: number; lng: number } | null {
  const t = decodeURIComponent(text.trim());
  const patterns = [
    /!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)/,              // google place data (most precise)
    /@(-?\d+\.\d+),(-?\d+\.\d+)/,                    // google @lat,lng,zoom
    /[?&](?:q|query|ll|destination|daddr|center)=(-?\d+\.\d+),\s*(-?\d+\.\d+)/, // google/apple ?q=lat,lng
    /mlat=(-?\d+\.\d+)&mlon=(-?\d+\.\d+)/,           // openstreetmap marker
    /#map=\d+\/(-?\d+\.\d+)\/(-?\d+\.\d+)/,          // openstreetmap view
    /^(-?\d{1,2}\.\d+)\s*,\s*(-?\d{1,3}\.\d+)$/,      // plain "lat, lng"
  ];
  for (const re of patterns) {
    const m = t.match(re);
    if (m) {
      const lat = Number(m[1]), lng = Number(m[2]);
      if (Math.abs(lat) <= 90 && Math.abs(lng) <= 180) return { lat, lng };
    }
  }
  return null;
}

/**
 * Where exactly it is: tap the map (or drag the pin), use your location, or paste a Google Maps link.
 * The seller decides how much buyers see: the exact pin with the street, or only the neighbourhood.
 */
export function LocationPicker({ value, onChange, center }: {
  value: PinValue; onChange(v: PinValue): void; center: { lat: number; lng: number } | null;
}) {
  const t = useTranslations("sell");
  const box = useRef<HTMLDivElement>(null);
  const mapRef = useRef<import("maplibre-gl").Map | null>(null);
  const markerRef = useRef<import("maplibre-gl").Marker | null>(null);
  const valueRef = useRef(value);
  valueRef.current = value;
  const [link, setLink] = useState("");
  const [linkError, setLinkError] = useState(false);
  const [locating, setLocating] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const setPoint = (p: { lat: number; lng: number }, fly = true) => {
    onChange({ ...valueRef.current, point: { lat: +p.lat.toFixed(6), lng: +p.lng.toFixed(6) },
               precision: valueRef.current.point ? valueRef.current.precision : "approximate" });
    if (fly) mapRef.current?.flyTo({ center: [p.lng, p.lat], zoom: Math.max(mapRef.current.getZoom(), 16), duration: 700 });
  };

  // Map once; the pin follows `value.point`.
  useEffect(() => {
    let cancelled = false;
    void import("maplibre-gl").then(({ default: maplibregl }) => {
      if (cancelled || !box.current) return;
      const start = value.point ?? center ?? { lat: 41.3275, lng: 19.8187 };
      const map = new maplibregl.Map({
        container: box.current, style: STYLE_URL, center: [start.lng, start.lat], zoom: value.point ? 16 : center ? 14 : 12,
        attributionControl: { compact: true },
      });
      map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
      map.on("click", (e) => setPoint({ lat: e.lngLat.lat, lng: e.lngLat.lng }, false));
      mapRef.current = map;
    });
    return () => { cancelled = true; mapRef.current?.remove(); mapRef.current = null; markerRef.current = null; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (!value.point) { markerRef.current?.remove(); markerRef.current = null; return; }
    void import("maplibre-gl").then(({ default: maplibregl }) => {
      if (!value.point || !mapRef.current) return;
      if (!markerRef.current) {
        const el = document.createElement("div");
        el.className = "h-9 w-9 -translate-y-1/2";
        el.innerHTML = '<svg viewBox="0 0 24 24" width="36" height="36"><path fill="#2747d6" stroke="white" stroke-width="1.5" d="M12 22s7-6.2 7-12a7 7 0 1 0-14 0c0 5.8 7 12 7 12z"/><circle cx="12" cy="10" r="2.6" fill="white"/></svg>';
        markerRef.current = new maplibregl.Marker({ element: el, draggable: true, anchor: "bottom" })
          .setLngLat([value.point.lng, value.point.lat]).addTo(mapRef.current);
        markerRef.current.on("dragend", () => {
          const ll = markerRef.current!.getLngLat();
          setPoint({ lat: ll.lat, lng: ll.lng }, false);
        });
      } else {
        markerRef.current.setLngLat([value.point.lng, value.point.lat]);
      }
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value.point?.lat, value.point?.lng]);

  // The chosen area moves the map there until a pin exists.
  useEffect(() => {
    if (center && !valueRef.current.point) mapRef.current?.flyTo({ center: [center.lng, center.lat], zoom: 14, duration: 600 });
  }, [center?.lat, center?.lng]); // eslint-disable-line react-hooks/exhaustive-deps

  const useMine = () => {
    if (!navigator.geolocation) return setNotice(t("loc.noGeo"));
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (p) => { setLocating(false); setPoint({ lat: p.coords.latitude, lng: p.coords.longitude }); },
      () => { setLocating(false); setNotice(t("loc.noGeo")); },
      { enableHighAccuracy: true, timeout: 12_000 },
    );
  };
  const fromLink = () => {
    const c = coordsFromText(link);
    setLinkError(!c);
    if (c) { setPoint(c); setLink(""); }
  };

  const PRECISIONS: { key: Precision; icon: typeof Eye }[] = [
    { key: "exact", icon: Eye }, { key: "approximate", icon: MapPin }, { key: "area", icon: EyeOff },
  ];

  return (
    <div className="space-y-4">
      <div className="relative h-[340px] overflow-hidden rounded-[var(--radius-card)] bg-line sm:h-[400px]">
        <div ref={box} className="absolute inset-0" role="application" aria-label={t("loc.mapLabel")} />
        {!value.point && (
          <p className="pointer-events-none absolute inset-x-3 top-3 mx-auto w-fit rounded-full bg-surface/95 px-4 py-2 text-sm font-medium shadow-[var(--shadow-card)]">
            {t("loc.tapMap")}
          </p>
        )}
        <button type="button" onClick={useMine} disabled={locating}
                className="absolute bottom-3 start-3 inline-flex h-10 items-center gap-2 rounded-full bg-surface px-4 text-sm font-semibold shadow-[var(--shadow-float)] hover:text-cobalt">
          {locating ? <Loader2 size={16} className="animate-spin" /> : <Crosshair size={16} />} {t("loc.useMine")}
        </button>
      </div>
      {notice && <p className="rounded-lg bg-signal-tint px-3 py-2 text-sm" role="status">{notice}</p>}

      <div>
        <label className="label" htmlFor="maplink">{t("loc.pasteLink")}</label>
        <div className="flex gap-2">
          <div className="relative flex-1">
            <Link2 size={16} className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-ink-faint" />
            <input id="maplink" className={`field ps-9 ${linkError ? "border-danger" : ""}`} dir="ltr" value={link}
                   placeholder="https://maps.app.goo.gl/… · https://www.google.com/maps/@41.32,19.81"
                   onChange={(e) => { setLink(e.target.value); setLinkError(false); }}
                   onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); fromLink(); } }} />
          </div>
          <button type="button" className="btn-outline" onClick={fromLink} disabled={!link.trim()}>{t("loc.place")}</button>
        </div>
        <p className={`mt-1.5 text-sm ${linkError ? "text-danger" : "text-ink-faint"}`}>{linkError ? t("loc.badLink") : t("loc.linkHint")}</p>
      </div>

      <div className="grid gap-3 sm:grid-cols-[1fr_160px]">
        <div>
          <label className="label" htmlFor="street">{t("loc.street")}</label>
          <input id="street" className="field" value={value.street} maxLength={160} placeholder={t("loc.streetPlaceholder")}
                 onChange={(e) => onChange({ ...value, street: e.target.value })} />
        </div>
        <div>
          <label className="label" htmlFor="building">{t("loc.building")}</label>
          <input id="building" className="field" value={value.building} maxLength={60}
                 onChange={(e) => onChange({ ...value, building: e.target.value })} />
        </div>
      </div>

      {value.point && (
        <fieldset>
          <legend className="label">{t("loc.showBuyers")}</legend>
          <div className="grid gap-2 sm:grid-cols-3">
            {PRECISIONS.map(({ key, icon: Icon }) => (
              <button key={key} type="button" onClick={() => onChange({ ...value, precision: key })} aria-pressed={value.precision === key}
                      className={`rounded-[var(--radius-control)] border p-3 text-start transition ${value.precision === key ? "border-cobalt bg-cobalt-tint/50 ring-2 ring-cobalt/20" : "border-line-strong hover:border-cobalt/50"}`}>
                <span className="flex items-center gap-2 text-sm font-semibold"><Icon size={16} className="text-cobalt" /> {t(`loc.precision.${key}`)}</span>
                <span className="mt-0.5 block text-[13px] leading-snug text-ink-soft">{t(`loc.precisionHint.${key}`)}</span>
              </button>
            ))}
          </div>
        </fieldset>
      )}
    </div>
  );
}
