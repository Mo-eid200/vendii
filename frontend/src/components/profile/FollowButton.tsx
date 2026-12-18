"use client";

import { Bell, BellOff, Check, Plus } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { useRouter } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { FollowState } from "@/lib/types";

/**
 * Follow a business page as yourself (never as a company you are acting for). Following shows a bell that turns
 * the notes about the page's new listings and jobs off and on; pressing Following again stops following.
 */
export function FollowButton({ handle, next, followers }: { handle: string; next: string; followers: number }) {
  const t = useTranslations("profile");
  const { session } = useAuth();
  const router = useRouter();
  const [state, setState] = useState<FollowState>({ following: false, notify: false, followers });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const path = `/v1/profiles/${encodeURIComponent(handle)}/follow`;

  useEffect(() => {
    if (!session) return;
    let live = true;
    api<FollowState>(path).then((s) => { if (live) setState(s); }).catch(() => undefined);
    return () => { live = false; };
  }, [session, path]);

  async function send(method: "PUT" | "PATCH" | "DELETE", body?: { notify: boolean }) {
    if (!session) return router.push({ pathname: "/login", query: { next } });
    setBusy(true);
    setError(null);
    try {
      setState(await api<FollowState>(path, { method, body }));
    } catch (e) {
      setError(e instanceof ApiError ? e.problem.title : t("followFailed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-1">
      <div className="flex gap-2">
        {state.following ? (
          <button type="button" disabled={busy} onClick={() => void send("DELETE")} aria-pressed="true"
                  className="btn-outline group min-w-[136px]" title={t("unfollow")}>
            <Check size={16} className="group-hover:hidden" />
            <span className="group-hover:hidden">{t("following")}</span>
            <span className="hidden group-hover:inline">{t("unfollow")}</span>
          </button>
        ) : (
          <button type="button" disabled={busy} onClick={() => void send("PUT", { notify: true })} aria-pressed="false"
                  className="btn-primary min-w-[136px]">
            <Plus size={16} /> {t("follow")}
          </button>
        )}
        {state.following && (
          <button type="button" disabled={busy} onClick={() => void send("PATCH", { notify: !state.notify })}
                  className="btn-outline w-11 px-0" aria-pressed={state.notify}
                  aria-label={state.notify ? t("notesOff") : t("notesOn")} title={state.notify ? t("notesOff") : t("notesOn")}>
            {state.notify ? <Bell size={16} /> : <BellOff size={16} />}
          </button>
        )}
      </div>
      <p className="text-xs text-ink-soft tabular">{t("followers", { n: state.followers })}</p>
      {error && <p className="text-sm text-danger" role="alert">{error}</p>}
    </div>
  );
}
