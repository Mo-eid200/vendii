"use client";

import "maplibre-gl/dist/maplibre-gl.css";
import { Loader2, Search, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useRouter } from "@/i18n/routing";
import { formatMoney, pick } from "@/lib/format";
import { mediaUrl } from "@/lib/media";
import { pinPrice } from "@/lib/realEstate";
import type { ListingCard } from "@/lib/types";

const STYLE_URL = process.env.NEXT_PUBLIC_MAP_STYLE_URL ?? "https://tiles.openfreemap.org/styles/liberty";
const ALBANIA: [number, number] = [20.17, 41.15];
const CLUSTER_PX = 56;
const AUTO_KEY = "vendii_map_auto";
/** Params that a new map area makes stale: the page, the keyset cursor, and a place or radius the map replaces. */
const DROP_ON_MOVE = ["page", "cursor", "location", "near"];

export interface SearchMapLabels {
  searchArea: string;
  searchAsMove: string;
  mapEmpty: string;
  mapFailed: string;
  close: string;
  priceOnRequest: string;
  period: Record<string, string>;
}

type Pin = { id: string; lat: number; lng: number; item: ListingCard };
type Group = { pins: Pin[]; lat: number; lng: number };

/**
 * The search map: a price on every pin, nearby pins grouped into a count that zooms in when clicked,
 * a preview card for the chosen pin, and "Search this area" after the person moves the map (or on every move,
 * if they switch that on). Hovering a result in the list lights up its pin, and the other way round.
 */
export function SearchMap({ items, query, locale, labels, className = "", pathname = "/search", center = ALBANIA, linkQuery }: {
  items: ListingCard[];
  query: Record<string, string>;
  locale: string;
  labels: SearchMapLabels;
  className?: string;
  /** The search page the map belongs to: a new map area reloads that page with `bbox` (the rental search has its own). */
  pathname?: "/search" | "/rent" | "/stays";
  /** Carried into the listing's link from the card under a pin (the dates and guests of a stay). */
  linkQuery?: Record<string, string>;
  /** Where the map opens when there are no pins: the middle of the visitor's country ([lng, lat]). */
  center?: [number, number];
}) {
  const router = useRouter();
  const box = useRef<HTMLDivElement>(null);
  const mapRef = useRef<import("maplibre-gl").Map | null>(null);
  const libRef = useRef<typeof import("maplibre-gl") | null>(null);
  const markers = useRef<import("maplibre-gl").Marker[]>([]);
  const pinEls = useRef<Map<string, HTMLElement>>(new Map());
  const [ready, setReady] = useState(false);
  const [failed, setFailed] = useState(false);
  const [moved, setMoved] = useState(false);
  const [busy, setBusy] = useState(false);
  const [auto, setAuto] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const autoTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const centerRef = useRef(center);
  centerRef.current = center;

  const pins = useMemo<Pin[]>(() => items.filter((i) => i.map).map((i) => ({ id: i.id, lat: i.map!.lat, lng: i.map!.lng, item: i })), [items]);
  const bbox = query.bbox;

  useEffect(() => {
    try { setAuto(window.localStorage.getItem(AUTO_KEY) === "1"); } catch { /* private mode */ }
  }, []);

  // A new result set has arrived: the area it was searched for is the one on screen.
  useEffect(() => { setBusy(false); setMoved(false); setSelected(null); }, [items]);

  const apply = useCallback(() => {
    const map = mapRef.current;
    if (!map) return;
    const b = map.getBounds();
    const r = (n: number) => n.toFixed(4);
    const next: Record<string, string> = {};
    for (const [k, v] of Object.entries(query)) if (!DROP_ON_MOVE.includes(k)) next[k] = v;
    next.bbox = [r(b.getWest()), r(b.getSouth()), r(b.getEast()), r(b.getNorth())].join(",");
    next.view = "map";
    setBusy(true);
    router.push({ pathname, query: next }, { scroll: false });
  }, [query, router, pathname]);

  const applyRef = useRef(apply);
  applyRef.current = apply;
  const autoRef = useRef(auto);
  autoRef.current = auto;

  // Pins: rebuilt after every move/zoom, grouping those that would overlap on screen.
  const draw = useCallback(() => {
    const map = mapRef.current;
    const lib = libRef.current;
    if (!map || !lib) return;
    markers.current.forEach((m) => m.remove());
    markers.current = [];
    pinEls.current.clear();
    const groups: (Group & { x: number; y: number })[] = [];
    for (const p of pins) {
      const pt = map.project([p.lng, p.lat]);
      const near = groups.find((g) => Math.hypot(g.x - pt.x, g.y - pt.y) < CLUSTER_PX);
      if (near) {
        near.pins.push(p);
        near.lat = near.pins.reduce((s, q) => s + q.lat, 0) / near.pins.length;
        near.lng = near.pins.reduce((s, q) => s + q.lng, 0) / near.pins.length;
      } else {
        groups.push({ pins: [p], lat: p.lat, lng: p.lng, x: pt.x, y: pt.y });
      }
    }
    for (const g of groups) {
      const el = document.createElement("button");
      el.type = "button";
      if (g.pins.length === 1) {
        const p = g.pins[0]!;
        const text = pinPrice(p.item.price, locale) ?? "•";
        el.className = "vendii-pin";
        el.textContent = text;
        el.setAttribute("aria-label", `${text} ${p.item.title}`);
        el.dataset.pin = p.id;
        el.addEventListener("click", (e) => { e.stopPropagation(); setSelected(p.id); });
        el.addEventListener("mouseenter", () => card(p.id)?.classList.add("map-hover"));
        el.addEventListener("mouseleave", () => card(p.id)?.classList.remove("map-hover"));
        pinEls.current.set(p.id, el);
      } else {
        el.className = "vendii-cluster";
        el.textContent = String(g.pins.length);
        el.setAttribute("aria-label", String(g.pins.length));
        el.addEventListener("click", (e) => {
          e.stopPropagation();
          const b = new lib.LngLatBounds();
          g.pins.forEach((q) => b.extend([q.lng, q.lat]));
          map.fitBounds(b, { padding: 80, maxZoom: 17, duration: 400 });
        });
        for (const q of g.pins) pinEls.current.set(q.id, el);
      }
      markers.current.push(new lib.Marker({ element: el }).setLngLat([g.lng, g.lat]).addTo(map));
    }
  }, [pins, locale]);

  const drawRef = useRef(draw);
  drawRef.current = draw;

  // The map itself: made once, kept across result sets so the view does not jump.
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    let cancelled = false;
    void import("maplibre-gl").then(({ default: lib }) => {
      if (cancelled) return;
      libRef.current = lib;
      const coarse = window.matchMedia("(pointer: coarse)").matches;
      const map = new lib.Map({
        container: el, style: STYLE_URL, center: centerRef.current, zoom: 7,
        attributionControl: { compact: true }, cooperativeGestures: coarse, dragRotate: false, pitchWithRotate: false,
      });
      map.touchZoomRotate.disableRotation();
      map.addControl(new lib.NavigationControl({ showCompass: false }), "top-right");
      map.on("error", (e) => { if (!map.loaded() && (e as { error?: { status?: number } }).error) setFailed(true); });
      map.on("load", () => { mapRef.current = map; setReady(true); });
      map.on("moveend", (e) => {
        drawRef.current();
        if (!(e as { originalEvent?: unknown }).originalEvent) return;   // our own fitBounds: not a search
        setMoved(true);
        if (autoRef.current) {
          if (autoTimer.current) clearTimeout(autoTimer.current);
          autoTimer.current = setTimeout(() => applyRef.current(), 600);
        }
      });
      map.on("click", () => setSelected(null));
    }).catch(() => setFailed(true));
    return () => {
      cancelled = true;
      if (autoTimer.current) clearTimeout(autoTimer.current);
      mapRef.current?.remove();
      mapRef.current = null;
    };
  }, []);

  // Frame the results: the searched area if there is one, else the pins, else the country.
  useEffect(() => {
    const map = mapRef.current;
    const lib = libRef.current;
    if (!ready || !map || !lib) return;
    const parts = bbox?.split(",").map(Number);
    if (parts && parts.length === 4 && parts.every(Number.isFinite)) {
      const [w, s, e, n] = parts as [number, number, number, number];
      const cur = map.getBounds();
      const same = Math.abs(cur.getWest() - w) < 1e-3 && Math.abs(cur.getSouth() - s) < 1e-3
        && Math.abs(cur.getEast() - e) < 1e-3 && Math.abs(cur.getNorth() - n) < 1e-3;
      if (!same) map.fitBounds([[w, s], [e, n]], { padding: 0, duration: 0 });
    } else if (pins.length) {
      const b = new lib.LngLatBounds();
      pins.forEach((p) => b.extend([p.lng, p.lat]));
      map.fitBounds(b, { padding: 64, maxZoom: 15, duration: 0 });
    } else {
      map.jumpTo({ center: centerRef.current, zoom: 7 });
    }
    draw();
  }, [ready, bbox, pins, draw]);

  // Hovering a card in the list lights up its pin.
  useEffect(() => {
    const over = (e: Event) => {
      const id = (e.target as HTMLElement | null)?.closest?.<HTMLElement>("[data-map-id]")?.dataset.mapId;
      pinEls.current.forEach((el) => el.classList.remove("is-hot"));
      if (id) pinEls.current.get(id)?.classList.add("is-hot");
    };
    document.addEventListener("mouseover", over);
    return () => document.removeEventListener("mouseover", over);
  }, []);

  useEffect(() => {
    pinEls.current.forEach((el, id) => el.classList.toggle("is-on", id === selected));
  }, [selected]);

  const toggleAuto = (on: boolean) => {
    setAuto(on);
    try { window.localStorage.setItem(AUTO_KEY, on ? "1" : "0"); } catch { /* private mode */ }
    if (on && moved) apply();
  };

  const chosen = selected ? pins.find((p) => p.id === selected)?.item : undefined;
  const cover = chosen ? mediaUrl(chosen.images?.[0]?.key ?? chosen.cover?.url ?? chosen.cover?.key) : null;
  const chosenPrice = chosen ? formatMoney(chosen.price, locale) : null;

  return (
    <div className={`relative overflow-hidden rounded-[var(--radius-card)] bg-line ${className}`}>
      <div ref={box} role="region" aria-label={labels.searchArea} className="absolute inset-0" />

      <div className="pointer-events-none absolute inset-x-0 top-3 flex flex-col items-center gap-2 px-14">
        {moved && !auto && (
          <button type="button" onClick={apply} disabled={busy}
                  className="pointer-events-auto inline-flex h-10 items-center gap-2 rounded-full bg-ink px-4 text-sm font-semibold text-on-ink shadow-lg">
            {busy ? <Loader2 size={16} className="animate-spin" aria-hidden /> : <Search size={16} aria-hidden />} {labels.searchArea}
          </button>
        )}
        {busy && auto && (
          <span className="pointer-events-auto inline-flex h-9 items-center rounded-full bg-surface px-3 shadow"><Loader2 size={16} className="animate-spin" aria-hidden /></span>
        )}
      </div>
      <label className="absolute start-3 top-3 inline-flex cursor-pointer items-center gap-2 rounded-full bg-surface/95 px-3 py-2 text-[13px] font-medium shadow">
        <input type="checkbox" className="h-4 w-4 accent-[var(--color-cobalt)]" checked={auto} onChange={(e) => toggleAuto(e.target.checked)} />
        {labels.searchAsMove}
      </label>

      {ready && pins.length === 0 && (
        <p className="pointer-events-none absolute inset-x-6 bottom-6 rounded-xl bg-surface/95 p-3 text-center text-sm text-ink-soft shadow">{labels.mapEmpty}</p>
      )}

      {chosen && (
        <div className="absolute inset-x-3 bottom-3 sm:inset-x-auto sm:end-3 sm:w-[340px]">
          <div className="relative flex overflow-hidden rounded-2xl bg-surface shadow-xl ring-1 ring-line">
            <Link href={linkQuery ? { pathname: `/l/${chosen.code}`, query: linkQuery } : `/l/${chosen.code}`} className="flex min-w-0 flex-1">
              {cover ? (
                // eslint-disable-next-line @next/next/no-img-element -- media worker variant
                <img src={cover} alt="" className="h-28 w-28 shrink-0 object-cover" />
              ) : <div className="h-28 w-28 shrink-0 bg-line" />}
              <div className="min-w-0 space-y-1 p-3">
                <p className="font-bold tabular">{chosenPrice ?? labels.priceOnRequest}
                  {chosenPrice && chosen.price.period && chosen.price.period !== "once" && (
                    <span className="text-sm font-medium text-ink-soft"> {labels.period[chosen.price.period]}</span>
                  )}
                </p>
                <p className="line-clamp-2 text-sm leading-snug">{chosen.title}</p>
                {chosen.location?.name && <p className="truncate text-xs text-ink-soft">{pick(chosen.location.name, locale)}</p>}
              </div>
            </Link>
            <button type="button" onClick={() => setSelected(null)} aria-label={labels.close}
                    className="absolute end-1.5 top-1.5 rounded-full bg-surface/90 p-1 text-ink-soft"><X size={14} /></button>
          </div>
        </div>
      )}

      {failed && (
        <p className="absolute inset-0 flex items-center justify-center bg-canvas p-6 text-center text-sm text-ink-soft">{labels.mapFailed}</p>
      )}
    </div>
  );
}

function card(id: string): HTMLElement | null {
  return document.querySelector<HTMLElement>(`[data-map-id="${CSS.escape(id)}"]`);
}
