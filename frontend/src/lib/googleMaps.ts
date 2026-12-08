/**
 * Google Maps loader. The key is public by design (it is restricted to vendii.net in Google Cloud),
 * so it ships as NEXT_PUBLIC_GOOGLE_MAPS_KEY. Without a key, or if Google refuses it, every map
 * falls back to the free OpenStreetMap style, so the site never shows a broken map.
 */

/* eslint-disable @typescript-eslint/no-explicit-any */
export type GMaps = any;

const KEY = process.env.NEXT_PUBLIC_GOOGLE_MAPS_KEY ?? "";
export const hasGoogleMaps = KEY.length > 0;

let loading: Promise<GMaps> | null = null;
let refused = false;
const refusedListeners = new Set<() => void>();

/** Called when Google rejects the key (wrong referrer, billing off, API not enabled). */
export function onGoogleRefused(fn: () => void): () => void {
  refusedListeners.add(fn);
  return () => refusedListeners.delete(fn);
}

export function googleRefused(): boolean {
  return refused;
}

export function loadGoogleMaps(language?: string): Promise<GMaps> {
  if (!hasGoogleMaps || refused) return Promise.reject(new Error("google maps unavailable"));
  if (typeof window === "undefined") return Promise.reject(new Error("server"));
  const w = window as any;
  if (w.google?.maps?.Map) return Promise.resolve(w.google.maps);
  if (!loading) {
    loading = new Promise((resolve, reject) => {
      w.__vendiiGoogleMapsReady = () => resolve(w.google.maps);
      w.gm_authFailure = () => {
        refused = true;
        refusedListeners.forEach((fn) => fn());
      };
      const s = document.createElement("script");
      const params = new URLSearchParams({ key: KEY, v: "weekly", loading: "async", callback: "__vendiiGoogleMapsReady" });
      if (language) params.set("language", language);
      s.src = `https://maps.googleapis.com/maps/api/js?${params.toString()}`;
      s.async = true;
      s.onerror = () => {
        loading = null;
        reject(new Error("google maps failed to load"));
      };
      document.head.appendChild(s);
    });
  }
  return loading;
}

/** VENDII's pin, as an image Google can draw. */
export const PIN_ICON =
  "data:image/svg+xml;charset=UTF-8," +
  encodeURIComponent(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="40" height="40"><path fill="#2747d6" stroke="white" stroke-width="1.5" d="M12 22s7-6.2 7-12a7 7 0 1 0-14 0c0 5.8 7 12 7 12z"/><circle cx="12" cy="10" r="2.6" fill="white"/></svg>',
  );
