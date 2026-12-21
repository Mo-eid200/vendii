"use client";

import { useQuery, useQueryClient, type InfiniteData, type QueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useSyncExternalStore, type ReactNode } from "react";
import { useRouter } from "@/i18n/routing";
import { api } from "./api";
import { useAuth } from "./auth";
import { realtime, type LiveEvent } from "./realtime";
import { play, setMuted, unlock } from "./sound";

/*
 * The live hub. Every update in the app arrives on one socket and is routed from here, in one place:
 *   message        → inbox + thread refresh, "delivered" ack back to the sender, sound / desktop alert
 *   read/delivered → tick state in the open thread
 *   typing         → typing store (expires by itself)
 *   presence       → presence store (online / away / busy / offline + custom status)
 *   notification   → bell badge and list, sound
 *   offers, deals  → negotiation views
 *   session.revoked→ signed out on this device at once
 * Components read the stores with the hooks below and never talk to the socket themselves.
 */

export type Status = "online" | "away" | "busy" | "offline";
export interface Presence {
  status: Status;
  status_text: string | null;
  status_emoji: string | null;
  last_seen_at?: string | null;
}
export interface MyPresence extends Presence {
  mode: "auto" | "away" | "busy" | "invisible";
  status_until: string | null;
  show_last_seen: boolean;
  read_receipts: boolean;
  sound: boolean;
  desktop_alerts: boolean;
  /** This account's look for the messages bar; null follows the site's. */
  dock_skin: string | null;
}

class Store<V> {
  private map = new Map<string, V>();
  private subs = new Set<() => void>();
  private version = 0;
  get(k: string) { return this.map.get(k); }
  set(k: string, v: V | undefined) {
    if (v === undefined) this.map.delete(k);
    else this.map.set(k, v);
    this.version++;
    this.subs.forEach((s) => s());
  }
  subscribe = (fn: () => void) => { this.subs.add(fn); return () => { this.subs.delete(fn); }; };
  snapshot = () => this.version;
}

const presenceStore = new Store<Presence>();
const typingStore = new Store<Record<string, number>>(); // conversation → {account: expires_at}
const connectedStore = new Store<boolean>();
let viewing: string | null = null;

/** The conversation open on screen (no sound for messages you're already looking at). */
export function setViewing(conversationId: string | null) {
  viewing = conversationId;
}

export function usePresence(accountId: string | null | undefined): Presence | undefined {
  useSyncExternalStore(presenceStore.subscribe, presenceStore.snapshot, presenceStore.snapshot);
  return accountId ? presenceStore.get(accountId) : undefined;
}

/** Load presence for people on screen once; live changes then arrive on the socket. */
export function usePresenceFor(ids: string[]) {
  const key = [...new Set(ids)].sort().join(",");
  useQuery({
    queryKey: ["presence", key],
    enabled: key.length > 0,
    staleTime: 30_000,
    // People you talk to arrive live on the socket; anyone else (a seller on a listing page) is re-read every 30 s.
    refetchInterval: 30_000,
    queryFn: async () => {
      const out = await api<Record<string, Presence>>("/v1/presence", { query: { ids: key.split(",") } });
      Object.entries(out).forEach(([id, p]) => presenceStore.set(id, p));
      return out;
    },
  });
}

export function useTyping(conversationId: string | null | undefined): string[] {
  useSyncExternalStore(typingStore.subscribe, typingStore.snapshot, typingStore.snapshot);
  if (!conversationId) return [];
  const now = Date.now();
  return Object.entries(typingStore.get(conversationId) ?? {}).filter(([, until]) => until > now).map(([a]) => a);
}

export function useLiveConnected(): boolean {
  useSyncExternalStore(connectedStore.subscribe, connectedStore.snapshot, connectedStore.snapshot);
  return connectedStore.get("socket") ?? false;
}

export function useMyPresence() {
  const { session } = useAuth();
  return useQuery({ queryKey: ["me-presence"], enabled: Boolean(session), queryFn: () => api<MyPresence>("/v1/me/presence") });
}

/** Tell the others in a conversation you're typing (throttled server-side too). */
let lastTyping = 0;
export function sendTyping(conversationId: string) {
  if (Date.now() - lastTyping < 2500) return;
  lastTyping = Date.now();
  realtime.send({ type: "typing", conversation_id: conversationId });
}

type ThreadPage = { items: { id: string }[]; peer_read_id?: string | null; peer_delivered_id?: string | null };

function bumpPointer(qc: QueryClient, cid: string, field: "peer_read_id" | "peer_delivered_id", id: string) {
  qc.setQueryData<InfiniteData<ThreadPage>>(["messages", cid], (data) => {
    if (!data) return data;
    return {
      ...data,
      pages: data.pages.map((p) => {
        const cur = p[field];
        const next = !cur || cur < id ? id : cur;
        return field === "peer_read_id"
          ? { ...p, peer_read_id: next, peer_delivered_id: !p.peer_delivered_id || p.peer_delivered_id < next ? next : p.peer_delivered_id }
          : { ...p, peer_delivered_id: next };
      }),
    };
  });
}

export function LiveProvider({ children }: { children: ReactNode }) {
  const { session, signOut } = useAuth();
  const qc = useQueryClient();
  const router = useRouter();
  const tn = useTranslations("notify");
  const me = useMyPresence();
  const prefs = useRef<MyPresence | undefined>(undefined);
  prefs.current = me.data;

  useEffect(() => setMuted(me.data ? !me.data.sound : false), [me.data]);

  // Audio may only start after a gesture: unlock on the first one.
  useEffect(() => {
    const go = () => { unlock(); window.removeEventListener("pointerdown", go); window.removeEventListener("keydown", go); };
    window.addEventListener("pointerdown", go);
    window.addEventListener("keydown", go);
    return () => { window.removeEventListener("pointerdown", go); window.removeEventListener("keydown", go); };
  }, []);

  useEffect(() => {
    if (!session) return;
    const offState = realtime.onState((c) => connectedStore.set("socket", c));
    const alert = (title: string, tag: string) => {
      if (!prefs.current?.desktop_alerts || !document.hidden || typeof Notification === "undefined") return;
      if (Notification.permission === "granted") new Notification(title, { tag, icon: "/icon-192.png", silent: true });
    };
    const off = realtime.subscribe((ev: LiveEvent) => {
      const cid = typeof ev.conversation_id === "string" ? ev.conversation_id : null;
      switch (ev.type) {
        case "ready":
          void qc.invalidateQueries({ queryKey: ["inbox"] });
          void qc.invalidateQueries({ queryKey: ["notifications"] });
          break;
        case "message": {
          void qc.invalidateQueries({ queryKey: ["inbox"] });
          if (cid) {
            void qc.invalidateQueries({ queryKey: ["messages", cid] });
            if (typeof ev.message_id === "string") realtime.send({ type: "delivered", conversation_id: cid, message_id: ev.message_id });
            const t = typingStore.get(cid);
            if (t) typingStore.set(cid, {}); // a message ends "typing…"
          }
          const looking = cid === viewing && !document.hidden;
          if (!looking) {
            play("message");
            alert(tn("new_message"), `c-${cid}`);
          }
          break;
        }
        case "message.translated":
          // A translation arrived after the message: show it in place, no refetch.
          if (cid && typeof ev.message_id === "string" && typeof ev.text === "string") {
            qc.setQueryData<InfiniteData<{ items: { id: string; translation?: string | null }[] }>>(["messages", cid], (data) => data && ({
              ...data,
              pages: data.pages.map((p) => ({ ...p, items: p.items.map((m) => (m.id === ev.message_id ? { ...m, translation: ev.text as string } : m)) })),
            }));
          }
          break;
        case "read":
        case "delivered":
          if (cid && typeof ev.message_id === "string") bumpPointer(qc, cid, ev.type === "read" ? "peer_read_id" : "peer_delivered_id", ev.message_id);
          void qc.invalidateQueries({ queryKey: ["inbox"] });
          break;
        case "typing":
          if (cid && typeof ev.account_id === "string") {
            typingStore.set(cid, { ...(typingStore.get(cid) ?? {}), [ev.account_id]: Date.now() + 4500 });
            setTimeout(() => typingStore.set(cid, { ...(typingStore.get(cid) ?? {}) }), 4600); // re-render to expire
          }
          break;
        case "presence":
          if (typeof ev.account_id === "string") {
            const prev = presenceStore.get(ev.account_id);
            presenceStore.set(ev.account_id, { ...prev, status: ev.status as Status,
              status_text: (ev.status_text as string | null) ?? null, status_emoji: (ev.status_emoji as string | null) ?? null,
              last_seen_at: ev.status === "offline" ? new Date().toISOString() : prev?.last_seen_at });
          }
          break;
        case "my_presence":
          // This person's own status changed (another tab, idle → away, back → online): move the dot at once.
          qc.setQueryData<MyPresence>(["me-presence"], (old) => old ? { ...old, status: ev.status as Status,
            status_text: (ev.status_text as string | null) ?? null, status_emoji: (ev.status_emoji as string | null) ?? null } : old);
          break;
        case "notification":
          void qc.invalidateQueries({ queryKey: ["notifications"] });
          if (ev.kind !== "new_message") {
            play("notification");
            alert(tn.has(String(ev.title_key).replace(/^notify\./, "")) ? tn(String(ev.title_key).replace(/^notify\./, ""), ev.params as Record<string, string>) : "VENDII", String(ev.id));
          }
          if (String(ev.kind).startsWith("negotiation") || ev.kind === "confirm_needed" || ev.kind === "offer_received") {
            void qc.invalidateQueries({ queryKey: ["negotiations"] });
          }
          break;
        case "offer":
        case "negotiation.confirmation_needed":
        case "negotiation.agreed":
        case "negotiation.declined":
          void qc.invalidateQueries({ queryKey: ["negotiations"] });
          if (typeof ev.negotiation_id === "string") void qc.invalidateQueries({ queryKey: ["negotiation", ev.negotiation_id] });
          break;
        case "session.revoked":
          void signOut().then(() => router.replace("/login"));
          break;
      }
    });
    return () => { off(); offState(); };
  }, [session, qc, signOut, router, tn]);

  // Away when the tab is hidden or untouched for 3 minutes; back to online on the next touch.
  useEffect(() => {
    if (!session) return;
    let idle = false;
    let lastInput = Date.now();
    const set = (v: boolean) => { if (v !== idle) { idle = v; realtime.send({ type: v ? "idle" : "active" }); } };
    const onInput = () => { lastInput = Date.now(); if (!document.hidden) set(false); };
    const onVis = () => set(document.hidden);
    const timer = setInterval(() => set(document.hidden || Date.now() - lastInput > 180_000), 20_000);
    window.addEventListener("pointermove", onInput, { passive: true });
    window.addEventListener("keydown", onInput);
    document.addEventListener("visibilitychange", onVis);
    return () => {
      clearInterval(timer);
      window.removeEventListener("pointermove", onInput);
      window.removeEventListener("keydown", onInput);
      document.removeEventListener("visibilitychange", onVis);
    };
  }, [session]);

  return <>{children}</>;
}
