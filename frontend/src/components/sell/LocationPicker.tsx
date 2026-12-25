"use client";

import "maplibre-gl/dist/maplibre-gl.css";
import { Crosshair, Eye, EyeOff, Link2, Loader2, MapPin, Search } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { googleRefused, hasGoogleMaps, loadGoogleMaps, onGoogleRefused, PIN_ICON } from "@/lib/googleMaps";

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

/** The picker talks to either map engine through this small surface. */
interface PickerMap {
  fly(p: { lat: number; lng: number }, zoom?: number): void;
  zoom(): number;
  pin(p: { lat: number; lng: number } | null): void;
  destroy(): void;
}

type Pick = (p: { lat: number; lng: number }) => void;

async function googlePicker(el: HTMLElement, start: { lat: number; lng: number }, zoom: number, onPick: Pick, language: string): Promise<PickerMap> {
  const gm = await loadGoogleMaps(language);
  const host = freshHost(el);
  const map = new gm.Map(host, {
    center: start, zoom, mapTypeControl: false, streetViewControl: false, fullscreenControl: false,
    clickableIcons: false, gestureHandling: "greedy",
  });
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  let marker: any = null;
  map.addListener("click", (e: { latLng: { lat(): number; lng(): number } }) => onPick({ lat: e.latLng.lat(), lng: e.latLng.lng() }));
  return {
    fly: (p, z) => { map.panTo(p); if (z) map.setZoom(z); },
    zoom: () => map.getZoom() ?? zoom,
    pin: (p) => {
      if (!p) { marker?.setMap(null); marker = null; return; }
      if (!marker) {
        marker = new gm.Marker({ map, position: p, draggable: true,
                                 icon: { url: PIN_ICON, scaledSize: new gm.Size(40, 40), anchor: new gm.Point(20, 38) } });
        marker.addListener("dragend", () => { const ll = marker.getPosition(); onPick({ lat: ll.lat(), lng: ll.lng() }); });
      } else marker.setPosition(p);
    },
    destroy: () => { marker?.setMap(null); host.remove(); },
  };
}

/** Each engine draws into its own child element, so switching engines never inherits the other's styles. */
function freshHost(el: HTMLElement): HTMLDivElement {
  el.innerHTML = "";
  const host = document.createElement("div");
  host.style.position = "absolute";
  host.style.inset = "0";
  el.appendChild(host);
  return host;
}

async function osmPicker(el: HTMLElement, start: { lat: number; lng: number }, zoom: number, onPick: Pick): Promise<PickerMap> {
  const { default: maplibregl } = await import("maplibre-gl");
  const host = freshHost(el);
  const map = new maplibregl.Map({ container: host, style: STYLE_URL, center: [start.lng, start.lat], zoom, attributionControl: { compact: true } });
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
  map.on("click", (e) => onPick({ lat: e.lngLat.lat, lng: e.lngLat.lng }));
  let marker: import("maplibre-gl").Marker | null = null;
  return {
    fly: (p, z) => map.flyTo({ center: [p.lng, p.lat], zoom: z ?? map.getZoom(), duration: 700 }),
    zoom: () => map.getZoom(),
    pin: (p) => {
      if (!p) { marker?.remove(); marker = null; return; }
      if (!marker) {
        const dot = document.createElement("div");
        dot.className = "h-9 w-9";
        dot.innerHTML = '<svg viewBox="0 0 24 24" width="36" height="36"><path fill="#2747d6" stroke="white" stroke-width="1.5" d="M12 22s7-6.2 7-12a7 7 0 1 0-14 0c0 5.8 7 12 7 12z"/><circle cx="12" cy="10" r="2.6" fill="white"/></svg>';
        marker = new maplibregl.Marker({ element: dot, draggable: true, anchor: "bottom" }).setLngLat([p.lng, p.lat]).addTo(map);
        marker.on("dragend", () => { const ll = marker!.getLngLat(); onPick({ lat: ll.lat, lng: ll.lng }); });
      } else marker.setLngLat([p.lng, p.lat]);
    },
    destroy: () => { map.remove(); host.remove(); },
  };
}

export interface FoundPlace { lat: number; lng: number; precise: boolean; zoom: number }

/** An address or area typed by the seller: Google's geocoder when available, VENDII's own places otherwise. */
async function findPlace(q: string, language: string, engine: "google" | "osm"): Promise<FoundPlace | null> {
  if (engine === "google") {
    try {
      const gm = await loadGoogleMaps(language);
      const { results } = await new gm.Geocoder().geocode({ address: q, region: "al" });
      const r = results?.[0];
      if (r) {
        const types: string[] = r.types ?? [];
        const precise = types.some((x) => ["street_address", "premise", "subpremise", "establishment", "point_of_interest"].includes(x));
        const zoom = precise ? 17 : types.includes("route") ? 16 : types.some((x) => x.startsWith("sublocality") || x === "neighborhood") ? 14 : 12;
        return { lat: r.geometry.location.lat(), lng: r.geometry.location.lng(), precise, zoom };
      }
    } catch { /* fall through to VENDII places */ }
  }
  const places = await api<{ id: string; lat: number | null; lng: number | null; level: string }[]>("/v1/geo/locations", { query: { q, limit: 1 } })
    .catch(() => []);
  const p = places[0];
  if (!p || p.lat == null || p.lng == null) return null;
  return { lat: p.lat, lng: p.lng, precise: false, zoom: p.level === "city" ? 12 : 14 };
}

/** Street name for a point: Google's geocoder when Google Maps is on, OpenStreetMap (through the API) otherwise. */
async function streetFor(p: { lat: number; lng: number }, language: string, engine: "google" | "osm"): Promise<string | null> {
  if (engine === "google") {
    try {
      const gm = await loadGoogleMaps(language);
      const { results } = await new gm.Geocoder().geocode({ location: p });
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const parts = (results?.[0]?.address_components ?? []) as any[];
      const route = parts.find((c) => c.types.includes("route"))?.long_name;
      const number = parts.find((c) => c.types.includes("street_number"))?.long_name;
      if (route) return [route, number].filter(Boolean).join(" ");
    } catch { /* fall back to OpenStreetMap */ }
  }
  const r = await api<{ street: string | null }>("/v1/geo/reverse", { query: { lat: p.lat, lng: p.lng } }).catch(() => null);
  return r?.street ?? null;
}

/**
 * Where exactly it is: tap the map (or drag the pin), use your location, or paste a Google Maps link.
 * The seller decides how much buyers see: the exact pin with the street, or only the neighbourhood.
 * Google Maps when a key is configured (and the street fills itself in), OpenStreetMap otherwise.
 */
export function LocationPicker({ value, onChange, center }: {
  value: PinValue; onChange(v: PinValue): void; center: { lat: number; lng: number } | null;
}) {
  const t = useTranslations("sell");
  const locale = useLocale();
  const box = useRef<HTMLDivElement>(null);
  const mapRef = useRef<PickerMap | null>(null);
  const valueRef = useRef(value);
  valueRef.current = value;
  const autoStreet = useRef<string | null>(null);  // the last street we filled in (moving the pin may replace it)
  const [engine, setEngine] = useState<"google" | "osm">(hasGoogleMaps && !googleRefused() ? "google" : "osm");
  const [link, setLink] = useState("");
  const [linkError, setLinkError] = useState(false);
  const [locating, setLocating] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [resolving, setResolving] = useState(false);
  const [query, setQuery] = useState("");
  const [searching, setSearching] = useState(false);
  const [notFound, setNotFound] = useState(false);

  const setPoint = (p: { lat: number; lng: number }, fly = true) => {
    const point = { lat: +p.lat.toFixed(6), lng: +p.lng.toFixed(6) };
    onChange({ ...valueRef.current, point, precision: valueRef.current.point ? valueRef.current.precision : "approximate" });
    if (fly) mapRef.current?.fly(point, Math.max(mapRef.current.zoom(), 16));
    // The street fills itself in from the pin (until the seller types their own).
    if (!valueRef.current.street.trim() || autoStreet.current === valueRef.current.street) {
      void streetFor(point, locale, engine).then((street) => {
        const cur = valueRef.current.street;
        if (street && (!cur.trim() || autoStreet.current === cur)) {
          autoStreet.current = street;
          onChange({ ...valueRef.current, street });
        }
      });
    }
  };
  const setPointRef = useRef(setPoint);
  setPointRef.current = setPoint;

  useEffect(() => onGoogleRefused(() => setEngine("osm")), []);

  // With no area chosen yet, the map opens over the chosen country rather than a fixed city.
  useEffect(() => {
    if (center || valueRef.current.point) return;
    let off = false;
    void api<{ center?: { lat: number; lng: number } | null }>("/v1/geo/country", { locale })
      .then((c) => { if (!off && c.center && !valueRef.current.point) mapRef.current?.fly(c.center, 7); })
      .catch(() => undefined);
    return () => { off = true; };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // One map per engine; the pin follows `value.point`.
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    let cancelled = false;
    const start = valueRef.current.point ?? center ?? { lat: 41.3275, lng: 19.8187 };
    const zoom = valueRef.current.point ? 16 : center ? 14 : 7;
    const pick: Pick = (p) => setPointRef.current(p, false);
    const make = engine === "google" ? googlePicker(el, start, zoom, pick, locale) : osmPicker(el, start, zoom, pick);
    make.then((m) => {
      if (cancelled) { m.destroy(); return; }
      mapRef.current = m;
      m.pin(valueRef.current.point);
    }).catch(() => !cancelled && engine === "google" && setEngine("osm"));
    return () => { cancelled = true; mapRef.current?.destroy(); mapRef.current = null; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [engine]);

  useEffect(() => {
    mapRef.current?.pin(value.point);
  }, [value.point?.lat, value.point?.lng]); // eslint-disable-line react-hooks/exhaustive-deps

  // The chosen area moves the map there until a pin exists.
  useEffect(() => {
    if (center && !valueRef.current.point) mapRef.current?.fly(center, 14);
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
  const fromLink = async () => {
    const c = coordsFromText(link);
    if (c) { setLinkError(false); setPoint(c); setLink(""); return; }
    // Short links (maps.app.goo.gl) only reveal the place after a redirect: the API follows it.
    setResolving(true);
    try {
      const r = await api<{ lat: number; lng: number }>("/v1/geo/resolve-link", { query: { url: link.trim() } });
      setLinkError(false); setPoint(r); setLink("");
    } catch {
      setLinkError(true);
    } finally {
      setResolving(false);
    }
  };
  const search = async () => {
    if (!query.trim()) return;
    setSearching(true); setNotFound(false);
    const f = await findPlace(query.trim(), locale, engine);
    setSearching(false);
    if (!f) return setNotFound(true);
    if (f.precise) setPoint({ lat: f.lat, lng: f.lng }, false);
    mapRef.current?.fly({ lat: f.lat, lng: f.lng }, f.zoom);
  };

  const PRECISIONS: { key: Precision; icon: typeof Eye }[] = [
    { key: "exact", icon: Eye }, { key: "approximate", icon: MapPin }, { key: "area", icon: EyeOff },
  ];

  return (
    <div className="space-y-4">
      <div>
        <label className="label" htmlFor="mapsearch">{t("loc.search")}</label>
        <div className="flex gap-2">
          <div className="relative flex-1">
            <Search size={16} className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-ink-faint" />
            <input id="mapsearch" className="field ps-9" value={query} placeholder={t("loc.searchPlaceholder")}
                   onChange={(e) => { setQuery(e.target.value); setNotFound(false); }}
                   onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); void search(); } }} />
          </div>
          <button type="button" className="btn-outline" onClick={() => void search()} disabled={!query.trim() || searching}>
            {searching ? <Loader2 size={16} className="animate-spin" /> : t("loc.find")}
          </button>
        </div>
        {notFound && <p className="mt-1.5 text-sm text-danger">{t("loc.notFound")}</p>}
      </div>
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
                   onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); void fromLink(); } }} />
          </div>
          <button type="button" className="btn-outline" onClick={() => void fromLink()} disabled={!link.trim() || resolving}>
            {resolving ? <Loader2 size={16} className="animate-spin" /> : t("loc.place")}
          </button>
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
