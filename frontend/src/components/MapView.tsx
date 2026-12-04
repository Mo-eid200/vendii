"use client";

import "maplibre-gl/dist/maplibre-gl.css";
import { useEffect, useRef, useState } from "react";

/** OpenFreeMap: free vector tiles, no API key, OSM data. Swap STYLE_URL for a self-hosted style any time. */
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
 * Lazy map: maplibre loads only when the map scrolls into view, so listing pages stay fast.
 * Scroll-zoom is off until the user clicks the map (no hijacked page scrolling).
 */
export function MapView({ points, height = 320, zoom = 14, className = "", ariaLabel }: {
  points: MapPoint[]; height?: number; zoom?: number; className?: string; ariaLabel: string;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [inView, setInView] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const io = new IntersectionObserver(([e]) => e?.isIntersecting && setInView(true), { rootMargin: "200px" });
    io.observe(el);
    return () => io.disconnect();
  }, []);

  useEffect(() => {
    if (!inView || !box.current || !points.length) return;
    let map: import("maplibre-gl").Map | undefined;
    let cancelled = false;
    void import("maplibre-gl").then(({ default: maplibregl }) => {
      if (cancelled || !box.current) return;
      const first = points[0]!;
      map = new maplibregl.Map({
        container: box.current,
        style: STYLE_URL,
        center: [first.lng, first.lat],
        zoom: points.length > 1 ? 11 : first.precision === "area" ? zoom - 1.5 : zoom,
        attributionControl: { compact: true },
        cooperativeGestures: true,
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
          map.addLayer({ id: "areas-fill", type: "fill", source: "areas", paint: { "fill-color": "#2747d6", "fill-opacity": 0.14 } });
          map.addLayer({ id: "areas-line", type: "line", source: "areas", paint: { "line-color": "#2747d6", "line-width": 2 } });
        }
        for (const p of points.filter((q) => !RADIUS_M[q.precision ?? ""])) {
          const el = document.createElement(p.href ? "a" : "div");
          el.className = "block h-5 w-5 rounded-full border-[3px] border-white bg-cobalt shadow-lg";
          if (p.href) (el as HTMLAnchorElement).href = p.href;
          if (p.label) el.setAttribute("aria-label", p.label);
          new maplibregl.Marker({ element: el }).setLngLat([p.lng, p.lat]).addTo(map);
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
  }, [inView, points, zoom]);

  return (
    <div className={`relative overflow-hidden rounded-[var(--radius-card)] bg-line ${className}`} style={{ height }}>
      <div ref={box} role="region" aria-label={ariaLabel} className="absolute inset-0" />
      {failed && (
        <a className="absolute inset-0 flex items-center justify-center bg-canvas text-sm font-semibold text-cobalt"
           href={`https://www.openstreetmap.org/?mlat=${points[0]?.lat}&mlon=${points[0]?.lng}#map=15/${points[0]?.lat}/${points[0]?.lng}`}
           target="_blank" rel="noopener noreferrer">
          OpenStreetMap
        </a>
      )}
    </div>
  );
}
