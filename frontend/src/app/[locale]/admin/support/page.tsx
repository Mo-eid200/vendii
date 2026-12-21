"use client";

import { useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { Suspense } from "react";
import { HubChat } from "@/components/live/HubChat";
import { Link } from "@/i18n/routing";

/** VENDII's support desk: customers' conversations with the team (Mine, Waiting, All), assignment and closing. */
export default function SupportDeskRoute() {
  return <Suspense fallback={<div className="skeleton h-[70vh]" />}><SupportDesk /></Suspense>;
}

function SupportDesk() {
  const t = useTranslations("admin.supportDesk");
  const sp = useSearchParams();
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-3">
        <div className="me-auto">
          <h1 className="text-2xl font-extrabold">{t("title")}</h1>
          <p className="text-sm text-ink-soft">{t("intro")}</p>
        </div>
        <Link href="/admin/messaging" className="text-sm font-semibold text-cobalt hover:underline">{t("settings")}</Link>
      </div>
      <HubChat inbox="support" conversation={sp.get("c")} className="h-[calc(100dvh-11rem)] min-h-[520px]" />
    </div>
  );
}
