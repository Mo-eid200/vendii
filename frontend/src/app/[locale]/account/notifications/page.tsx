"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { Switch } from "@/components/motion/Switch";
import { api, ApiError } from "@/lib/api";

interface Prefs { all: boolean; kinds: Record<string, boolean> }

// The order they're shown in; the server decides which kinds can be turned off at all.
const KINDS = [
  "new_message", "team_message", "offer_received", "confirm_needed", "deal_agreed", "saved_search_match",
  "listing_expiring", "listing_expired", "listing_published", "listing_in_review", "listing_closed", "job_update",
  "job_application", "team_joined",
] as const;

/** Which emails you get. Security emails (codes, sign-in alerts, receipts) always go out and aren't listed here. */
export default function EmailPreferences() {
  const t = useTranslations("emailPrefs");
  const qc = useQueryClient();
  const prefs = useQuery({ queryKey: ["email-prefs"], queryFn: () => api<Prefs>("/v1/me/email-preferences") });
  const [error, setError] = useState<string | null>(null);

  async function change(body: { all?: boolean; kinds?: Record<string, boolean> }) {
    setError(null);
    const before = prefs.data;
    if (before) {
      qc.setQueryData<Prefs>(["email-prefs"], {
        all: body.all ?? before.all, kinds: { ...before.kinds, ...(body.kinds ?? {}) },
      });
    }
    try {
      qc.setQueryData(["email-prefs"], await api<Prefs>("/v1/me/email-preferences", { method: "PUT", body: { kinds: {}, ...body } }));
    } catch (e) {
      if (before) qc.setQueryData(["email-prefs"], before);
      setError(e instanceof ApiError ? e.problem.title : t("saveFailed"));
    }
  }

  const data = prefs.data;
  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-[30px] font-bold">{t("title")}</h1>
        <p className="mt-1 text-ink-soft">{t("intro")}</p>
      </div>
      {prefs.isLoading && <div className="skeleton h-64" />}
      {prefs.isError && <p className="rounded-lg bg-danger-tint px-3 py-2 text-sm text-danger" role="alert">{t("loadFailed")}</p>}
      {error && <p className="rounded-lg bg-danger-tint px-3 py-2 text-sm text-danger" role="alert">{error}</p>}
      {data && (
        <div className="panel divide-y divide-line">
          <div className="flex items-center gap-4 p-4">
            <div className="min-w-0 flex-1">
              <p className="font-semibold">{t("all")}</p>
              <p className="text-sm text-ink-soft">{t("allHint")}</p>
            </div>
            <Switch on={data.all} label={t("all")} onChange={(v) => void change({ all: v })} />
          </div>
          {KINDS.filter((k) => k in data.kinds).map((k) => (
            <div key={k} className={`flex items-center gap-4 p-4 ${data.all ? "" : "opacity-50"}`}>
              <p className="min-w-0 flex-1">{t(`kinds.${k}`)}</p>
              <Switch on={data.all && data.kinds[k] === true} label={t(`kinds.${k}`)}
                      onChange={(v) => void change(v && !data.all ? { all: true, kinds: { [k]: true } } : { kinds: { [k]: v } })} />
            </div>
          ))}
        </div>
      )}
      {data && "news" in data.kinds && (
        // News and offers: off unless the person turns them on (consent), with its own switch.
        <div className="panel flex items-center gap-4 p-4">
          <div className="min-w-0 flex-1">
            <p className="font-semibold">{t("newsTitle")}</p>
            <p className="text-sm text-ink-soft">{t("newsHint")}</p>
          </div>
          <Switch on={data.all && data.kinds.news === true} label={t("kinds.news")}
                  onChange={(v) => void change(v && !data.all ? { all: true, kinds: { news: true } } : { kinds: { news: v } })} />
        </div>
      )}
      <p className="text-sm text-ink-soft">{t("alwaysSent")}</p>
    </div>
  );
}
