"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Eye, EyeOff, Loader2, LogOut, Trash2, UserPlus, UsersRound } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useState, type FormEvent } from "react";
import { Link, useRouter } from "@/i18n/routing";
import { isManager, isSeller } from "@/lib/agency";
import { api, ApiError } from "@/lib/api";
import { mediaUrl } from "@/lib/media";
import { useWorkspace } from "@/lib/workspace";

const ROLES = ["admin", "manager", "agent", "member"] as const;
type Role = "owner" | (typeof ROLES)[number];

interface Member {
  user_id: string; role: Role; display_name: string | null; handle: string | null; email: string | null;
  avatar: string | null; joined_at: string; me: boolean; title: string | null; show_on_profile: boolean;
}

/** Colleagues who can act for the business: list, add by e-mail, change role, remove; leave yourself. */
export default function TeamPage() {
  const t = useTranslations("business");
  const ws = useWorkspace();
  const router = useRouter();
  const qc = useQueryClient();
  const key = ["business-members", ws.business?.account_id];
  const q = useQuery({ queryKey: key, queryFn: () => api<{ items: Member[] }>("/v1/business/members"), enabled: ws.mode === "business" });
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<(typeof ROLES)[number]>("agent");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (ws.ready && ws.mode !== "business") router.replace("/account");
  }, [ws.ready, ws.mode, router]);

  const manage = ws.canManageBusiness;
  const items = q.data?.items ?? [];
  const me = items.find((m) => m.me);
  const canHide = isManager(ws.business?.role);
  const [title, setTitle] = useState("");
  useEffect(() => setTitle(me?.title ?? ""), [me?.title]);

  async function teamCard(show: boolean) {
    setBusy(true);
    setError(null);
    try {
      await api("/v1/business/team/me", { method: "PUT", body: { show_on_profile: show, title: title.trim() || null } });
      await qc.invalidateQueries({ queryKey: key });
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.title : t("errors.network"));
    } finally {
      setBusy(false);
    }
  }

  async function hide(userId: string) {
    setBusy(true);
    setError(null);
    try {
      await api(`/v1/business/team/${userId}/hide`, { method: "POST" });
      await qc.invalidateQueries({ queryKey: key });
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.title : t("errors.network"));
    } finally {
      setBusy(false);
    }
  }

  async function call(fn: () => Promise<{ items: Member[] }>) {
    setBusy(true);
    setError(null);
    try {
      const out = await fn();
      qc.setQueryData(key, out);
      return true;
    } catch (err) {
      const c = err instanceof ApiError ? err.problem.code : "";
      setError(c === "user_not_found" ? t("team.noUser") : c === "already_member" ? t("team.already")
        : err instanceof ApiError ? err.problem.title : t("errors.network"));
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function add(e: FormEvent) {
    e.preventDefault();
    if (await call(() => api("/v1/business/members", { method: "POST", body: { email, role } }))) setEmail("");
  }

  async function leave(userId: string) {
    if (!window.confirm(t("team.leaveConfirm"))) return;
    await call(() => api(`/v1/business/members/${userId}`, { method: "DELETE" }));
    await ws.refresh();
    ws.switchToPersonal();
    router.push("/account");
  }

  return (
    <div className="space-y-6">
      <header className="flex items-center gap-3">
        <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-ink/5"><UsersRound size={22} /></span>
        <div>
          <h1 className="text-[28px] font-bold leading-tight">{t("team.title")}</h1>
          <p className="text-sm text-ink-soft">{t("team.intro")}</p>
        </div>
      </header>

      {manage && (
        <form onSubmit={add} className="card flex flex-col gap-3 p-5 sm:flex-row sm:items-end">
          <label className="block flex-1">
            <span className="label">{t("team.email")}</span>
            <input className="field" type="email" dir="ltr" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="name@company.al" />
          </label>
          <label className="block sm:w-44">
            <span className="label">{t("team.role")}</span>
            <select className="field" value={role} onChange={(e) => setRole(e.target.value as (typeof ROLES)[number])}>
              {ROLES.map((r) => <option key={r} value={r}>{t(`roles.${r}`)}</option>)}
            </select>
          </label>
          <button type="submit" className="btn-primary" disabled={busy || !email.includes("@")}>
            {busy ? <Loader2 size={18} className="animate-spin" /> : <UserPlus size={18} />} {t("team.add")}
          </button>
        </form>
      )}
      {error && <p className="rounded-lg bg-danger-tint p-3 text-sm text-danger" role="alert">{error}</p>}

      {me && isSeller(me.role) && (
        <section className="card space-y-3 p-5">
          <div className="flex flex-wrap items-start gap-3">
            <div className="me-auto min-w-0">
              <h2 className="font-bold">{t("team.cardTitle")}</h2>
              <p className="text-sm text-ink-soft">{t("team.cardIntro")}</p>
            </div>
            {me.show_on_profile && ws.business?.handle && (
              <Link href={`/u/${ws.business.handle}`} className="chip">{t("team.seePage")}</Link>
            )}
          </div>
          <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
            <label className="block flex-1">
              <span className="label">{t("team.jobTitle")}</span>
              <input className="field" maxLength={60} value={title} placeholder={t("team.jobTitlePlaceholder")} onChange={(e) => setTitle(e.target.value)} />
            </label>
            {me.show_on_profile ? (
              <div className="flex gap-2">
                <button type="button" className="btn-primary" disabled={busy || title.trim() === (me.title ?? "")} onClick={() => void teamCard(true)}>
                  {t("team.saveTitle")}
                </button>
                <button type="button" className="btn-ghost" disabled={busy} onClick={() => void teamCard(false)}>
                  <EyeOff size={16} /> {t("team.hideMe")}
                </button>
              </div>
            ) : (
              <button type="button" className="btn-primary" disabled={busy} onClick={() => void teamCard(true)}>
                <Eye size={16} /> {t("team.showMe")}
              </button>
            )}
          </div>
        </section>
      )}

      <section className="card divide-y divide-line">
        {q.isLoading && <div className="p-5"><div className="skeleton h-14" /></div>}
        {items.map((m) => (
          <div key={m.user_id} className="flex flex-wrap items-center gap-3 p-4 sm:px-5">
            <span className="flex h-11 w-11 shrink-0 items-center justify-center overflow-hidden rounded-full bg-cobalt-tint font-bold text-cobalt">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              {m.avatar ? <img src={mediaUrl(m.avatar) ?? ""} alt="" className="h-full w-full object-cover" /> : (m.display_name ?? "?")[0]?.toUpperCase()}
            </span>
            <div className="min-w-0 flex-1">
              <p className="truncate font-semibold">{m.display_name ?? m.email} {m.me && <span className="text-sm font-normal text-ink-faint">({t("team.you")})</span>}</p>
              {m.email && <p className="truncate text-sm text-ink-soft" dir="ltr">{m.email}</p>}
              {m.show_on_profile && (
                <p className="text-xs font-semibold text-trust">{m.title ? `${m.title} · ` : ""}{t("team.onPage")}</p>
              )}
            </div>
            {canHide && m.show_on_profile && !m.me && (
              <button type="button" className="btn-ghost h-10 text-sm" disabled={busy} onClick={() => void hide(m.user_id)}>
                <EyeOff size={16} /> {t("team.hideFromPage")}
              </button>
            )}
            {manage && m.role !== "owner" && !m.me ? (
              <select className="field h-10 w-auto" value={m.role} disabled={busy} aria-label={t("team.role")}
                      onChange={(e) => void call(() => api(`/v1/business/members/${m.user_id}`, { method: "PATCH", body: { role: e.target.value } }))}>
                {ROLES.map((r) => <option key={r} value={r}>{t(`roles.${r}`)}</option>)}
              </select>
            ) : (
              <span className="chip h-8 cursor-default">{t(`roles.${m.role}`)}</span>
            )}
            {manage && m.role !== "owner" && !m.me && (
              <button type="button" className="btn-ghost h-10 w-10 p-0 text-danger" disabled={busy} aria-label={t("team.remove")}
                      onClick={() => window.confirm(t("team.removeConfirm", { name: m.display_name ?? "" })) && void call(() => api(`/v1/business/members/${m.user_id}`, { method: "DELETE" }))}>
                <Trash2 size={17} />
              </button>
            )}
            {m.me && m.role !== "owner" && (
              <button type="button" className="btn-ghost h-10 text-danger" disabled={busy} onClick={() => void leave(m.user_id)}>
                <LogOut size={16} /> {t("team.leave")}
              </button>
            )}
          </div>
        ))}
      </section>
      <p className="text-sm text-ink-faint">{t("team.rolesHelp")}</p>
    </div>
  );
}
