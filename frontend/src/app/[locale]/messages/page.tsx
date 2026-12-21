"use client";

import { useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { Suspense } from "react";
import { HubChat } from "@/components/live/HubChat";
import { Link } from "@/i18n/routing";
import { useRequireAuth } from "@/lib/useRequireAuth";

/** The person's own messages on a full page: listing chats, their support chats, people and groups.
 *  VENDII staff answer customers in the support desk of the admin dashboard, not here. */
export default function MessagesRoute() {
  return <Suspense fallback={<div className="container-page py-6"><div className="skeleton h-[70vh]" /></div>}><MessagesPage /></Suspense>;
}

function MessagesPage() {
  const t = useTranslations("messagingDock");
  const { session } = useRequireAuth();
  const sp = useSearchParams();
  return (
    <div className="container-page space-y-3 py-6">
      <div className="flex flex-wrap items-end gap-3">
        <h1 className="me-auto text-2xl font-extrabold">{t("title")}</h1>
        <Link href="/inbox" className="text-sm font-semibold text-cobalt hover:underline">{t("olderChats")}</Link>
      </div>
      {session
        ? <HubChat inbox="personal" conversation={sp.get("c")} className="h-[calc(100dvh-12rem)] min-h-[520px]" />
        : <div className="skeleton h-[calc(100dvh-12rem)] min-h-[520px]" />}
    </div>
  );
}
