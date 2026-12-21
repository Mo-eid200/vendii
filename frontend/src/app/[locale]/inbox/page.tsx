"use client";

import { ArrowLeft, MessagesSquare, Settings2 } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { Suspense, useEffect } from "react";
import { ConversationList } from "@/components/inbox/ConversationList";
import { Thread } from "@/components/inbox/Thread";
import { Link, useRouter } from "@/i18n/routing";
import { useAuth } from "@/lib/auth";
import { useLiveConnected } from "@/lib/live";
import { useWorkspace } from "@/lib/workspace";

export default function InboxPage() {
  return (
    <Suspense>
      <Inbox />
    </Suspense>
  );
}

/** Two panes on wide screens; on phones the thread slides in over the list. */
function Inbox() {
  const t = useTranslations("inbox");
  const { session, ready } = useAuth();
  const router = useRouter();
  const params = useSearchParams();
  const active = params.get("c");
  const focus = params.get("m");
  const connected = useLiveConnected();
  const ws = useWorkspace();

  useEffect(() => {
    if (ready && !session) router.replace({ pathname: "/login", query: { next: "/inbox" } });
  }, [ready, session, router]);
  if (!session) return <div className="container-page py-6"><div className="skeleton h-[70vh] rounded-[var(--radius-card)]" /></div>;
  // Messages of the account you are acting as: yours, or the business chosen in the dashboard.
  const me = ws.business?.account_id ?? session.account_id;

  return (
    <div className="container-page py-4 sm:py-6">
      <div className="mb-3 flex items-center gap-3">
        {/* Back to the dashboard (the inbox lives outside it, full width). */}
        <Link href="/account" className="btn-ghost h-9 w-9 shrink-0 p-0" aria-label={t("back")} title={t("back")}>
          <ArrowLeft size={19} className="rtl:rotate-180" />
        </Link>
        <h1 className="text-2xl font-bold">{t("title")}</h1>
        {ws.business && <span className="chip chip-on h-8 cursor-default">{ws.business.display_name}</span>}
        <span className={`inline-flex items-center gap-1.5 text-xs font-semibold transition-colors duration-[var(--d-slow)] ${connected ? "text-trust" : "text-ink-faint"}`}
              role="status" aria-live="polite">
          <span className={`h-2 w-2 rounded-full ${connected ? "bg-trust" : "animate-pulse bg-ink-faint"}`} />
          {connected ? t("live") : t("connecting")}
        </span>
        {/* Status, read receipts, sounds and alerts live in the account; this is the quick way there. */}
        <Link href="/account/communications" className="btn-ghost ms-auto h-9 w-9 shrink-0 p-0" aria-label={t("settings")} title={t("settings")}>
          <Settings2 size={18} />
        </Link>
      </div>
      <div className="relative grid h-[calc(100dvh-150px)] min-h-[480px] overflow-hidden rounded-[var(--radius-card)] bg-surface shadow-[var(--shadow-card)] ring-1 ring-line md:grid-cols-[360px_1fr]">
        <div className={`min-h-0 border-e border-line ${active ? "hidden md:flex" : "flex"} flex-col`}>
          <ConversationList key={me} me={me} active={active} />
        </div>
        {active ? (
          <div key={active} className="thread-in flex min-h-0 flex-col">
            <Thread conversationId={active} me={me} focusMessage={focus} />
          </div>
        ) : (
          <div className="hidden flex-col items-center justify-center gap-3 p-10 text-center text-ink-soft md:flex">
            <span className="flex h-16 w-16 items-center justify-center rounded-full bg-cobalt-tint text-cobalt"><MessagesSquare size={28} /></span>
            <p className="text-lg font-semibold text-ink">{t("pickTitle")}</p>
            <p className="max-w-sm text-sm">{t("pickBody")}</p>
          </div>
        )}
      </div>
    </div>
  );
}
