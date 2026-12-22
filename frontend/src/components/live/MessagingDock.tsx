"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";
import { usePathname, useRouter } from "@/i18n/routing";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useMyPresence, type MyPresence } from "@/lib/live";
import { useWorkspace } from "@/lib/workspace";
import { EMBED_WIRE, insideBar, loadQpip, OPEN_CHAT_EVENT, qpipTheme, type DockSettingsRow, type DockStatus, type OpenChatDetail, type QpipDock } from "@/lib/qpip";
import { AgentSheet } from "./AgentSheet";

// Places with their own chat, or a composer at the bottom: the bar steps aside there.
const HIDDEN = [/^\/inbox/, /^\/messages/, /^\/admin/, /^\/account\/workspace/, /^\/account\/deals\/./];

// Each person can hide the bar on their own device (Communications center); support stays on /messages and the inbox.
const HIDE_KEY = "vendii_dock_hidden";
const PREF_EVENT = "vendii:dock-pref";
export function dockHidden(): boolean {
  try { return typeof window !== "undefined" && window.localStorage.getItem(HIDE_KEY) === "1"; } catch { return false; }
}
export function setDockHidden(on: boolean): void {
  try {
    if (on) window.localStorage.setItem(HIDE_KEY, "1"); else window.localStorage.removeItem(HIDE_KEY);
  } catch { /* private mode */ }
  window.dispatchEvent(new Event(PREF_EVENT));
}

export interface DockConfig {
  enabled: boolean;
  embed_base: string | null;
  /** `scope` is the account being acted for: the hub then shows only that account's listing and support chats. */
  spaces: { id: string; tenant_id: string; label: string; kind: "hub" | "team"; scope?: string | null; as?: { name: string; avatar?: string | null } | null }[];
  /** Where "Message the seller" opens: "hub" opens the bar at once, "vendii" keeps the box on the listing page. */
  listing_chats?: "hub" | "vendii";
  /** The bar's look: this account's choice, or the site's default. */
  skin?: string;
  site_skin?: string;
  my_skin?: string | null;
}

export function useDockConfig() {
  const { session } = useAuth();
  // The bar follows the account being acted for (personal, or a business from the sidebar switch).
  const ws = useWorkspace();
  const acting = ws.mode === "business" ? ws.business?.account_id ?? null : "personal";
  return useQuery({
    queryKey: ["messaging-dock", session?.account_id ?? null, acting],
    queryFn: () => api<DockConfig>("/v1/messaging/dock"),
    enabled: Boolean(session) && ws.ready,
    staleTime: 5 * 60_000,
    retry: false,
  });
}

/**
 * The messages bar at the bottom of every page, like LinkedIn's: support from VENDII, chats with buyers and
 * sellers about listings, and each business's team chat. One VENDII sign-in; tokens last five minutes.
 */
export function MessagingDock() {
  const t = useTranslations("messagingDock");
  const locale = useLocale();
  const pathname = usePathname();
  const router = useRouter();
  const { session } = useAuth();
  const cfg = useDockConfig();
  const qc = useQueryClient();
  const presence = useMyPresence();
  const mode = presence.data?.mode;
  const modeRef = useRef(mode);
  modeRef.current = mode;
  // A chime for new messages in the bar, following Sounds in the Communications center (on until turned off).
  const sound = presence.data?.sound;
  const soundRef = useRef(sound);
  soundRef.current = sound;
  const dock = useRef<QpipDock | null>(null);
  const [mine, setMine] = useState(false);
  const [agentOpen, setAgentOpen] = useState(false);
  const ws = useWorkspace();
  const tb = useTranslations("barSettings");
  // The gear in the bar: VENDII's own rows, for the account being acted as.
  // The AI agent opens inside the bar itself (a VENDII page the bar frames); an older bar calls onSettings instead.
  const agentUrl = typeof window !== "undefined" ? `${window.location.origin}/embed/${locale}/agent` : undefined;
  const settingsRows: DockSettingsRow[] = [
    { id: "agent", label: tb("agentRow"), hint: tb("agentRowHint"), icon: "bot", url: agentUrl },
    { id: "all", label: tb("allRow"), hint: tb("allRowHint"), icon: "gear" },
  ];
  const rowsRef = useRef(settingsRows);
  rowsRef.current = settingsRows;
  // Sound and look picked in the bar are kept per account, like the Communications center keeps them.
  const savePresence = (patch: Partial<MyPresence> & { dock_skin?: string }) => {
    void api<MyPresence>("/v1/me/presence", { method: "PUT", body: patch })
      .then((out) => qc.setQueryData(["me-presence"], out))
      .then(() => qc.invalidateQueries({ queryKey: ["messaging-dock"] }))
      .catch(() => void qc.invalidateQueries({ queryKey: ["me-presence"] }));
  };
  useEffect(() => {
    const read = () => setMine(dockHidden());
    read();
    window.addEventListener(PREF_EVENT, read);
    window.addEventListener("storage", read);
    return () => { window.removeEventListener(PREF_EVENT, read); window.removeEventListener("storage", read); };
  }, []);
  // Never a bar inside a page that is itself shown in the bar (or framed anywhere else).
  const hidden = mine || HIDDEN.some((r) => r.test(pathname)) || insideBar();
  const on = Boolean(session && cfg.data?.enabled && cfg.data.embed_base && cfg.data.spaces.length);
  const spacesKey = (cfg.data?.spaces ?? []).map((s) => `${s.id}:${s.tenant_id}:${s.scope ?? ""}:${s.as?.name ?? ""}:${s.as?.avatar ?? ""}`).join(",");

  useEffect(() => {
    if (!on || hidden) return;
    let gone = false;
    const w = window as unknown as { __vendiiDock?: boolean };
    loadQpip(cfg.data!.embed_base!).then((sdk) => {
      if (gone || !sdk.dock) return;
      dock.current = sdk.dock({
        title: t("title"), lang: locale, theme: qpipTheme(), skin: cfg.data!.skin, sound: soundRef.current !== false, position: locale === "ar" ? "left" : "right",
        spaces: cfg.data!.spaces.map((s) => ({
          id: s.id, tenantId: s.tenant_id, label: s.label, scope: s.scope ?? undefined, as: s.as ?? undefined,
          getSsoToken: () => api<{ token: string }>("/v1/messaging/dock/token", { method: "POST", body: { space: s.id } }).then((r) => r.token),
        })),
        settings: rowsRef.current,
        onSound: (on: boolean) => {
          if (on === soundRef.current) return;
          qc.setQueryData<MyPresence>(["me-presence"], (old) => (old ? { ...old, sound: on } : old));
          savePresence({ sound: on });
        },
        onSkin: (skin: string) => savePresence({ dock_skin: skin }),
        onSettings: ({ id }: { id: string }) => {
          if (id === "agent") setAgentOpen(true);
          else if (id === "all") router.push("/account/communications");
        },
        // Mark as sold in a listing chat (the bar asked "are you sure?" first). The owner's press takes the listing
        // down and closes its chats; a buyer's asks the owner to confirm. The bar shows what happened as a note.
        onDealAction: ({ conversationId, action }) => {
          if (action !== "sold") return;
          void api(`/v1/messaging/listing-chats/${encodeURIComponent(conversationId)}/sold`, { method: "POST" })
            .then(() => Promise.all([
              qc.invalidateQueries({ queryKey: ["my-listing-agents"] }),
              qc.invalidateQueries({ queryKey: ["mine"] }),
            ]))
            .catch(() => undefined);
        },
        // The listing card in a chat: stay inside VENDII when it points here.
        onNavigate: ({ url }) => {
          try {
            const u = new URL(url, window.location.origin);
            if (u.origin === window.location.origin) router.push(u.pathname.replace(/^\/(en|sq|it|ar)(?=\/|$)/, "") || "/");
            else window.open(u.toString(), "_blank", "noopener");
          } catch { /* not a link */ }
        },
        // A status picked in the bar becomes the person's VENDII status (the one in the header), and the other way
        // round below: VENDII's presence is the one source.
        onStatus: (status: DockStatus) => {
          if (status === modeRef.current) return;
          qc.setQueryData<MyPresence>(["me-presence"], (old) => (old ? { ...old, mode: status } : old));
          void api<MyPresence>("/v1/me/presence", { method: "PUT", body: { mode: status } })
            .then((out) => qc.setQueryData(["me-presence"], out))
            .catch(() => void qc.invalidateQueries({ queryKey: ["me-presence"] }));
        },
      });
      if (modeRef.current) dock.current.setStatus?.(modeRef.current);
      w.__vendiiDock = true;
    }).catch(() => { /* the bar is a convenience: the inbox and /messages still work */ });
    return () => {
      gone = true;
      w.__vendiiDock = false;
      dock.current?.destroy();
      dock.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- rebuilt only when the spaces or the language change
  }, [on, hidden, spacesKey, locale]);

  // The gear's rows follow the language.
  useEffect(() => { dock.current?.setSettings?.(rowsRef.current); }, [locale]);

  // The header's status (or the Communications center's) shows in the bar too.
  useEffect(() => { if (mode) dock.current?.setStatus?.(mode); }, [mode]);

  useEffect(() => { if (sound !== undefined) dock.current?.setSound?.(sound); }, [sound]);

  // A new look chosen in the Communications center applies at once.
  const skin = cfg.data?.skin;
  useEffect(() => { if (skin) dock.current?.setSkin?.(skin); }, [skin]);

  // Sign-out ends the Q-pip sessions too.
  useEffect(() => { if (!session) dock.current?.logout(); }, [session]);

  // "Message the seller" and notifications open a chat here.
  useEffect(() => {
    const open = (e: Event) => {
      const d = (e as CustomEvent<OpenChatDetail>).detail;
      if (d?.space && d.conversationId) dock.current?.open(d.space, d.conversationId, d.draft ? { draft: d.draft } : undefined);
    };
    // A VENDII page inside the bar (the AI agent's Accept) asks for a chat the same way, by message.
    const fromBar = (e: MessageEvent) => {
      const d = e.data as ({ source?: string; type?: string } & Partial<OpenChatDetail>) | null;
      if (e.origin !== window.location.origin || d?.source !== EMBED_WIRE || d.type !== "open-chat") return;
      if (typeof d.space === "string" && typeof d.conversationId === "string") dock.current?.open(d.space, d.conversationId);
    };
    window.addEventListener(OPEN_CHAT_EVENT, open);
    window.addEventListener("message", fromBar);
    return () => { window.removeEventListener(OPEN_CHAT_EVENT, open); window.removeEventListener("message", fromBar); };
  }, []);

  // Follow the site's theme.
  useEffect(() => {
    const mo = new MutationObserver(() => dock.current?.setTheme(qpipTheme()));
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => mo.disconnect();
  }, []);

  if (!agentOpen) return null;
  const acting = ws.business?.display_name ?? ws.personalName ?? "";
  return <AgentSheet actingName={acting} onClose={() => setAgentOpen(false)} />;
}
