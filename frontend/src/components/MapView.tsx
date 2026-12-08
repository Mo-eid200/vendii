"use client";

import "maplibre-gl/dist/maplibre-gl.css";
import { useLocale } from "next-intl";
import { useEffect, useRef, useState } from "react";
import { googleRefused, hasGoogleMaps, loadGoogleMaps, onGoogleRefused, PIN_ICON } from "@/lib/googleMaps";

/** Fallback map: OpenFreeMap vector tiles (OSM data, no key). Used when no Google key is set or Google refuses it. */
const STYLE_URL = process.env.NEXT_PUBLIC_MAP_STYLE_URL ?? "https://tiles.openfreemap.org/styles/liberty";

export interface MapPoint {
  lat: number;
  lng: number;
  /** exact → pin, approximate → ~300 m circle, area → ~900 m circle (the seller chose how much to reveal). */
  precision?: "exact" | "approximate" | "area" | string;
  label?: string;
  href?: string;
}

const RADIUS_M: Record<string, number> = { approximate: 300, area: 900 };
const BRAND = "#2747d6";

function circle(lat: number, lng: number, meters: number, steps = 48): [number, number][] {
  const out: [number, number][] = [];
  const dLat = meters / 111_320;
  const dLng = meters / (111_320 * Math.cos((lat * Math.PI) / 180));
  for (let i = 0; i <= steps; i++) {
    const a = (i / steps) * 2 * Math.PI;
    out.push([lng + dLng * Math.cos(a), lat + dLat * Math.sin(a)]);
  }
  return out;
}

/**
 * Lazy map: it loads only when it scrolls into view, so pages stay fast.
 * Google Maps when NEXT_PUBLIC_GOOGLE_MAPS_KEY is set, OpenStreetMap otherwise (or if Google refuses the key).
 * Page scrolling is never hijacked: zooming needs Ctrl/two fingers.
 */
export function MapView({ points, height = 320, zoom = 14, className = "", ariaLabel }: {
  points: MapPoint[]; height?: number; zoom?: number; className?: string; ariaLabel: string;
}) {
  const locale = useLocale();
  const box = useRef<HTMLDivElement>(null);
  const [inView, setInView] = useState(false);
  const [failed, setFailed] = useState(false);
  const [engine, setEngine] = useState<"google" | "osm">(hasGoogleMaps && !googleRefused() ? "google" : "osm");

  useEffect(() => onGoogleRefused(() => setEngine("osm")), []);

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const io = new IntersectionObserver(([e]) => e?.isIntersecting && setInView(true), { rootMargin: "200px" });
    io.observe(el);
    return () => io.disconnect();
  }, []);

  useEffect(() => {
    if (!inView || !box.current || !points.length) return;
    let cancelled = false;
    const first = points[0]!;
    const startZoom = points.length > 1 ? 11 : first.precision === "area" ? zoom - 1.5 : zoom;
    const el = box.current;

    if (engine === "google") {
      const drawn: { setMap(m: null): void }[] = [];
      loadGoogleMaps(locale).then((gm) => {
        if (cancelled) return;
        el.innerHTML = "";
        const host = document.createElement("div");
        host.style.cssText = "position:absolute;inset:0";
        el.appendChild(host);
        const map = new gm.Map(host, {
          center: { lat: first.lat, lng: first.lng }, zoom: startZoom,
          mapTypeControl: false, streetViewControl: false, fullscreenControl: true,
          gestureHandling: "cooperative", clickableIcons: false,
        });
        for (const p of points) {
          const r = RADIUS_M[p.precision ?? ""];
          if (r) {
            drawn.push(new gm.Circle({ map, center: { lat: p.lat, lng: p.lng }, radius: r, fillColor: BRAND, fillOpacity: 0.14, strokeColor: BRAND, strokeWeight: 2, clickable: false }));
          } else {
            const m = new gm.Marker({
              map, position: { lat: p.lat, lng: p.lng }, title: p.label,
              icon: points.length > 1
                ? { path: gm.SymbolPath.CIRCLE, scale: 8, fillColor: BRAND, fillOpacity: 1, strokeColor: "#fff", strokeWeight: 3 }
                : { url: PIN_ICON, scaledSize: new gm.Size(40, 40), anchor: new gm.Point(20, 38) },
            });
            if (p.href) m.addListener("click", () => { window.location.href = p.href!; });
            drawn.push(m);
          }
        }
        if (points.length > 1) {
          const b = new gm.LatLngBounds();
          points.forEach((p) => b.extend({ lat: p.lat, lng: p.lng }));
          map.fitBounds(b, 48);
        }
      }).catch(() => !cancelled && setEngine("osm"));
      return () => { cancelled = true; drawn.forEach((d) => d.setMap(null)); };
    }

    let map: import("maplibre-gl").Map | undefined;
    void import("maplibre-gl").then(({ default: maplibregl }) => {
      if (cancelled) return;
      el.innerHTML = "";
      const host = document.createElement("div");
      host.style.cssText = "position:absolute;inset:0";
      el.appendChild(host);
      map = new maplibregl.Map({
        container: host, style: STYLE_URL, center: [first.lng, first.lat], zoom: startZoom,
        attributionControl: { compact: true }, cooperativeGestures: true,
      });
      map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
      map.on("error", () => setFailed(true));
      map.on("load", () => {
        if (!map) return;
        const areas = points.filter((p) => RADIUS_M[p.precision ?? ""]);
        if (areas.length) {
          map.addSource("areas", {
            type: "geojson",
            data: {
              type: "FeatureCollection",
              features: areas.map((p) => ({
                type: "Feature", properties: {},
                geometry: { type: "Polygon", coordinates: [circle(p.lat, p.lng, RADIUS_M[p.precision!]!)] },
              })),
            },
          });
          map.addLayer({ id: "areas-fill", type: "fill", source: "areas", paint: { "fill-color": BRAND, "fill-opacity": 0.14 } });
          map.addLayer({ id: "areas-line", type: "line", source: "areas", paint: { "line-color": BRAND, "line-width": 2 } });
        }
        for (const p of points.filter((q) => !RADIUS_M[q.precision ?? ""])) {
          const dot = document.createElement(p.href ? "a" : "div");
          dot.className = "block h-5 w-5 rounded-full border-[3px] border-white bg-cobalt shadow-lg";
          if (p.href) (dot as HTMLAnchorElement).href = p.href;
          if (p.label) dot.setAttribute("aria-label", p.label);
          new maplibregl.Marker({ element: dot }).setLngLat([p.lng, p.lat]).addTo(map);
        }
        if (points.length > 1) {
          const b = new maplibregl.LngLatBounds();
          points.forEach((p) => b.extend([p.lng, p.lat]));
          map.fitBounds(b, { padding: 48, maxZoom: 15, duration: 0 });
        }
      });
    }).catch(() => setFailed(true));
    return () => {
      cancelled = true;
      map?.remove();
    };
  }, [inView, points, zoom, engine, locale]);

  return (
    <div className={`relative overflow-hidden rounded-[var(--radius-card)] bg-line ${className}`} style={{ height }}>
      <div ref={box} role="region" aria-label={ariaLabel} className="absolute inset-0" />
      {failed && (
        <a className="absolute inset-0 flex items-center justify-center bg-canvas text-sm font-semibold text-cobalt"
           href={`https://www.google.com/maps/search/?api=1&query=${points[0]?.lat},${points[0]?.lng}`}
           target="_blank" rel="noopener noreferrer">
          Google Maps
        </a>
      )}
    </div>
  );
}
