"use client";

import { useSearchParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { Suspense, useEffect, useRef, useState } from "react";
import { useDockConfig } from "@/components/live/MessagingDock";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { loadQpip, qpipTheme, type QpipHandle } from "@/lib/qpip";
import { useRequireAuth } from "@/lib/useRequireAuth";

/** VENDII's messages on a full page: support and listing chats (and, for staff, the support desk). */
export default function MessagesRoute() {
  return <Suspense fallback={<div className="container-page py-6"><div className="skeleton h-[70vh]" /></div>}><MessagesPage /></Suspense>;
}

function MessagesPage() {
  const t = useTranslations("messagingDock");
  const locale = useLocale();
  const { session } = useRequireAuth();
  const sp = useSearchParams();
  const conversation = sp.get("c");
  const cfg = useDockConfig();
  const host = useRef<HTMLDivElement>(null);
  const handle = useRef<QpipHandle | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const hub = cfg.data?.spaces.find((s) => s.kind === "hub");
  const base = cfg.data?.embed_base;

  useEffect(() => {
    if (!session || !hub || !base) return;
    let gone = false;
    setState("loading");
    loadQpip(base).then((sdk) => {
      if (gone || !host.current) return;
      host.current.replaceChildren();
      handle.current = sdk.mount(host.current, {
        tenantId: hub.tenant_id, view: "chat", lang: locale, theme: qpipTheme(), title: t("title"),
        getSsoToken: () => api<{ token: string }>("/v1/messaging/dock/token", { method: "POST", body: { space: hub.id } }).then((r) => r.token),
        onReady: () => { setState("ready"); if (conversation) handle.current?.open(conversation); },
        onError: () => setState((s) => (s === "loading" ? "error" : s)),
      });
    }).catch(() => !gone && setState("error"));
    const slow = setTimeout(() => !gone && setState((s) => (s === "loading" ? "error" : s)), 20_000);
    return () => { gone = true; clearTimeout(slow); handle.current?.destroy(); handle.current = null; };
  }, [session, hub, base, locale, conversation, t]);

  useEffect(() => {
    const mo = new MutationObserver(() => handle.current?.setTheme(qpipTheme()));
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => mo.disconnect();
  }, []);

  const off = cfg.isSuccess && (!hub || !base);
  return (
    <div className="container-page space-y-3 py-6">
      <div className="flex flex-wrap items-end gap-3">
        <h1 className="me-auto text-2xl font-extrabold">{t("title")}</h1>
        <Link href="/inbox" className="text-sm font-semibold text-cobalt hover:underline">{t("olderChats")}</Link>
      </div>
      <div className="relative h-[calc(100dvh-12rem)] min-h-[520px] overflow-hidden rounded-[var(--radius-card)] bg-surface shadow-[var(--shadow-card)] ring-1 ring-line">
        <div ref={host} className="h-full w-full" />
        {(state !== "ready" || off) && (
          <div className="absolute inset-0 flex items-center justify-center bg-surface motion-fade">
            {off ? <p className="max-w-sm p-6 text-center text-sm text-ink-soft">{t("notYet")}</p>
              : state === "loading" ? <div className="skeleton h-full w-full" />
                : <p className="max-w-sm p-6 text-center text-sm text-ink-soft">{t("unreachable")}</p>}
          </div>
        )}
      </div>
    </div>
  );
}
