"use client";

import { useLocale, useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";
import { useDockConfig } from "@/components/live/MessagingDock";
import { api } from "@/lib/api";
import { loadQpip, qpipTheme, type QpipHandle } from "@/lib/qpip";

/**
 * VENDII's hub chat on a full page. `inbox` splits a support agent's chats over two pages:
 * "personal" (their own messages, no support desk) and "support" (only the support desk).
 * Customers and other people see the same chat whatever it says.
 */
export function HubChat({ inbox, conversation, className = "" }: { inbox: "personal" | "support"; conversation?: string | null; className?: string }) {
  const t = useTranslations("messagingDock");
  const locale = useLocale();
  const cfg = useDockConfig();
  const host = useRef<HTMLDivElement>(null);
  const handle = useRef<QpipHandle | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const hub = cfg.data?.spaces.find((s) => s.kind === "hub");
  const base = cfg.data?.embed_base;

  useEffect(() => {
    if (!hub || !base) return;
    let gone = false;
    setState("loading");
    loadQpip(base).then((sdk) => {
      if (gone || !host.current) return;
      host.current.replaceChildren();
      handle.current = sdk.mount(host.current, {
        tenantId: hub.tenant_id, view: "chat", inbox, lang: locale, theme: qpipTheme(), title: t("title"),
        getSsoToken: () => api<{ token: string }>("/v1/messaging/dock/token", { method: "POST", body: { space: hub.id } }).then((r) => r.token),
        onReady: () => { setState("ready"); if (conversation) handle.current?.open(conversation); },
        onError: () => setState((s) => (s === "loading" ? "error" : s)),
      });
    }).catch(() => !gone && setState("error"));
    const slow = setTimeout(() => !gone && setState((s) => (s === "loading" ? "error" : s)), 20_000);
    return () => { gone = true; clearTimeout(slow); handle.current?.destroy(); handle.current = null; };
    // hub.id and tenant_id identify the space; the object itself changes on every refetch.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hub?.id, hub?.tenant_id, base, locale, conversation, inbox, t]);

  useEffect(() => {
    const mo = new MutationObserver(() => handle.current?.setTheme(qpipTheme()));
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => mo.disconnect();
  }, []);

  const off = cfg.isSuccess && (!hub || !base);
  return (
    <div className={`relative overflow-hidden rounded-[var(--radius-card)] bg-surface shadow-[var(--shadow-card)] ring-1 ring-line ${className}`}>
      <div ref={host} className="h-full w-full" />
      {(state !== "ready" || off) && (
        <div className="absolute inset-0 flex items-center justify-center bg-surface motion-fade">
          {off ? <p className="max-w-sm p-6 text-center text-sm text-ink-soft">{t("notYet")}</p>
            : state === "loading" ? <div className="skeleton h-full w-full" />
              : <p className="max-w-sm p-6 text-center text-sm text-ink-soft">{t("unreachable")}</p>}
        </div>
      )}
    </div>
  );
}
