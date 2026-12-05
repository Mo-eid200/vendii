"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, Languages, MessagesSquare, PhoneCall, Settings2, UsersRound } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { Suspense, useEffect, useRef, useState } from "react";
import { ProblemNote } from "@/components/billing/bits";
import { Segmented } from "@/components/motion/Segmented";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { loadQpip, qpipTheme, type QpipHandle } from "@/lib/qpip";
import type { Workspace } from "@/lib/types";

/** The business's team chat (Q-pip) inside VENDII: one sign-in, the same people, the same notifications. */
export default function WorkspaceRoute() {
  return <Suspense fallback={<div className="skeleton h-[70vh]" />}><WorkspacePage /></Suspense>;
}

function WorkspacePage() {
  const t = useTranslations("workspace");
  const sp = useSearchParams();
  const qc = useQueryClient();
  const list = useQuery({ queryKey: ["workspaces"], queryFn: () => api<Workspace[]>("/v1/me/workspaces") });
  const [chosen, setChosen] = useState<string | null>(sp.get("business"));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const items = list.data ?? [];
  const w = items.find((x) => x.account_id === chosen) ?? items[0];

  async function enable() {
    if (!w) return;
    setBusy(true);
    setError(null);
    try {
      await api(`/v1/me/workspaces/${w.account_id}`, { method: "POST", body: {} });
      await qc.invalidateQueries({ queryKey: ["workspaces"] });
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  if (list.isLoading) return <div className="skeleton h-[70vh]" />;
  if (!w) {
    return (
      <div className="card mx-auto max-w-xl space-y-4 p-8 text-center">
        <Building2 size={40} className="mx-auto text-cobalt" />
        <h1 className="text-[26px] font-bold">{t("noBusinessTitle")}</h1>
        <p className="text-ink-soft">{t("noBusinessBody")}</p>
        <Link href="/pricing?for=business" className="btn-primary">{t("seeBusinessPlans")}</Link>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="me-auto text-[30px] font-bold">{t("title")}</h1>
        {items.length > 1 && (
          <select className="field h-11 w-auto" value={w.account_id} onChange={(e) => setChosen(e.target.value)} aria-label={t("whichBusiness")}>
            {items.map((x) => <option key={x.account_id} value={x.account_id}>{x.name}</option>)}
          </select>
        )}
      </div>

      {w.workspace?.status === "active" && w.embed_base ? (
        <Embedded key={w.account_id} w={w} conversation={sp.get("c")} />
      ) : (
        <section className="panel space-y-5 p-6">
          <div>
            <h2 className="text-xl font-bold">{t("introTitle", { name: w.name })}</h2>
            <p className="mt-1 text-ink-soft">{t("introBody")}</p>
          </div>
          <ul className="grid gap-3 text-sm sm:grid-cols-2">
            <li className="flex gap-2.5"><MessagesSquare size={18} className="mt-0.5 shrink-0 text-cobalt" /> {t("f.chat")}</li>
            <li className="flex gap-2.5"><Languages size={18} className="mt-0.5 shrink-0 text-cobalt" /> {t("f.translate")}</li>
            <li className="flex gap-2.5"><PhoneCall size={18} className="mt-0.5 shrink-0 text-cobalt" /> {t("f.calls")}</li>
            <li className="flex gap-2.5"><UsersRound size={18} className="mt-0.5 shrink-0 text-cobalt" /> {t("f.oneSignIn")}</li>
          </ul>
          {w.workspace?.status === "suspended" ? (
            <p className="rounded-lg bg-signal-tint p-3 text-sm">{t("paused")} <Link href={`/account/plan?account=${w.account_id}`} className="font-semibold underline">{t("checkPlan")}</Link></p>
          ) : !w.available ? (
            <p className="rounded-lg bg-canvas p-3 text-sm text-ink-soft ring-1 ring-line">{t("notOnThisServer")}</p>
          ) : !w.included ? (
            <div className="flex flex-wrap items-center gap-3">
              <p className="min-w-0 flex-1 text-sm text-ink-soft">{t("notIncluded")}</p>
              <Link href={`/account/plan?account=${w.account_id}`} className="btn-primary">{t("seeBusinessPlans")}</Link>
            </div>
          ) : w.can_manage ? (
            <button type="button" className="btn-primary" disabled={busy} onClick={() => void enable()}>
              <UsersRound size={17} /> {busy ? t("turningOn") : t("turnOn")}
            </button>
          ) : (
            <p className="text-sm text-ink-soft">{t("askOwner")}</p>
          )}
          <ProblemNote error={error} fallback={t("errorGeneric")} />
        </section>
      )}
    </div>
  );
}

function Embedded({ w, conversation }: { w: Workspace; conversation: string | null }) {
  const t = useTranslations("workspace");
  const locale = useLocale();
  const host = useRef<HTMLDivElement>(null);
  const handle = useRef<QpipHandle | null>(null);
  const [view, setView] = useState<"chat" | "admin">("chat");
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [unread, setUnread] = useState(0);

  useEffect(() => {
    let gone = false;
    setState("loading");
    loadQpip(w.embed_base!).then((sdk) => {
      if (gone || !host.current) return;
      host.current.replaceChildren();
      handle.current = sdk.mount(host.current, {
        tenantId: w.workspace!.tenant_id, view, lang: locale, theme: qpipTheme(), title: t("title"),
        getSsoToken: () => api<{ token: string }>(`/v1/me/workspaces/${w.account_id}/token`, { method: "POST", body: {} }).then((r) => r.token),
        onReady: () => { setState("ready"); if (conversation && view === "chat") handle.current?.open(conversation); },
        onUnread: (n: number) => setUnread(n),
        onError: () => setState((s) => (s === "loading" ? "error" : s)),
      });
    }).catch(() => !gone && setState("error"));
    const slow = setTimeout(() => !gone && setState((s) => (s === "loading" ? "error" : s)), 20_000);
    return () => { gone = true; clearTimeout(slow); handle.current?.destroy(); handle.current = null; };
  }, [w.account_id, w.embed_base, w.workspace, view, locale, conversation, t]);

  // Follow the site's theme when the person switches it.
  useEffect(() => {
    const mo = new MutationObserver(() => handle.current?.setTheme(qpipTheme()));
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => mo.disconnect();
  }, []);

  return (
    <section className="space-y-3">
      <div className="flex flex-wrap items-center gap-3">
        <p className="me-auto text-sm text-ink-soft">
          {t("signedInAs", { name: w.name })}{unread > 0 && <span className="badge-pop ms-2 inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-cobalt px-1.5 text-xs font-bold text-on-cobalt tabular">{unread}</span>}
        </p>
        {w.can_manage && (
          <div className="w-64">
            <Segmented<"chat" | "admin"> size="sm" value={view} onChange={setView} label={t("view")}
                       options={[{ value: "chat", label: <span className="inline-flex items-center gap-1.5"><MessagesSquare size={15} /> {t("viewChat")}</span> },
                                 { value: "admin", label: <span className="inline-flex items-center gap-1.5"><Settings2 size={15} /> {t("viewAdmin")}</span> }]} />
          </div>
        )}
      </div>
      <div className="relative h-[calc(100dvh-14rem)] min-h-[520px] overflow-hidden rounded-[var(--radius-card)] bg-surface shadow-[var(--shadow-card)] ring-1 ring-line">
        <div ref={host} className="h-full w-full" />
        {state !== "ready" && (
          <div className="absolute inset-0 flex items-center justify-center bg-surface motion-fade">
            {state === "loading" ? <div className="skeleton h-full w-full" />
              : <p className="max-w-sm p-6 text-center text-sm text-ink-soft">{t("unreachable")}</p>}
          </div>
        )}
      </div>
    </section>
  );
}
