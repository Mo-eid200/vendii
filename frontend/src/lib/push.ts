"use client";

import { api } from "@/lib/api";

/** Browser push: the service worker shows notifications even when VENDII isn't open. */

export type PushState = "unsupported" | "off" | "denied" | "on";

export function pushSupported(): boolean {
  return typeof window !== "undefined" && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
}

function keyBytes(base64url: string): Uint8Array {
  const pad = "=".repeat((4 - (base64url.length % 4)) % 4);
  const raw = atob((base64url + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

let configCache: Promise<{ web: boolean; vapid_public_key: string }> | null = null;
function config() {
  configCache ??= api<{ web: boolean; vapid_public_key: string }>("/v1/push/config").catch(() => ({ web: false, vapid_public_key: "" }));
  return configCache;
}

export async function pushState(): Promise<PushState> {
  if (!pushSupported() || !(await config()).web) return "unsupported";
  if (Notification.permission === "denied") return "denied";
  const reg = await navigator.serviceWorker.getRegistration("/");
  const sub = await reg?.pushManager.getSubscription();
  return sub && Notification.permission === "granted" ? "on" : "off";
}

/** Ask once, subscribe this browser and tell the API where to reach it. */
export async function enablePush(): Promise<PushState> {
  const cfg = await config();
  if (!pushSupported() || !cfg.web) return "unsupported";
  const permission = await Notification.requestPermission();
  if (permission !== "granted") return permission === "denied" ? "denied" : "off";
  const reg = await navigator.serviceWorker.register("/sw.js", { scope: "/" });
  await navigator.serviceWorker.ready;
  const sub = (await reg.pushManager.getSubscription())
    ?? (await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(cfg.vapid_public_key) as BufferSource }));
  await sendToApi(sub);
  return "on";
}

export async function disablePush(): Promise<PushState> {
  const reg = await navigator.serviceWorker.getRegistration("/");
  const sub = await reg?.pushManager.getSubscription();
  if (sub) {
    await api("/v1/me/push-subscriptions/remove", { method: "POST", body: { endpoint: sub.endpoint } }).catch(() => undefined);
    await sub.unsubscribe().catch(() => undefined);
  }
  return "off";
}

/** Keep the API's copy fresh (after sign-in on a browser that already allowed notifications). */
export async function refreshPush(): Promise<void> {
  if ((await pushState()) !== "on") return;
  const reg = await navigator.serviceWorker.getRegistration("/");
  const sub = await reg?.pushManager.getSubscription();
  if (sub) await sendToApi(sub).catch(() => undefined);
}

async function sendToApi(sub: PushSubscription) {
  const j = sub.toJSON();
  await api("/v1/me/push-subscriptions", { method: "POST", body: { platform: "web", endpoint: j.endpoint, p256dh: j.keys?.p256dh, auth: j.keys?.auth } });
}
