"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Flag, Headset, Link2, MessagesSquare, RefreshCw, UsersRound } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useState, type ReactNode } from "react";
import { Badge, useToast } from "@/components/admin/ui";
import { DockSkinPicker, type DockSkin } from "@/components/live/DockSkinPicker";
import { Segmented } from "@/components/motion/Segmented";
import { Switch } from "@/components/motion/Switch";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { useAdminMeta } from "@/lib/admin";
import { relativeTime } from "@/lib/format";

interface HubStatus {
  available: boolean;
  embed_base: string | null;
  connected: boolean;
  tenant_id: string | null;
  last_synced_at: string | null;
  last_error: string | null;
  provider: "vendii" | "qpip";
  dock: boolean;
  dock_skin: DockSkin;
  support_tenant_id: string | null;
  listing_chats: { open: number; closed: number } | null;
  workspaces: number;
}
interface StaffRow {
  id: string; external_id: string | null; name: string; role: "admin" | "agent";
  presence: "online" | "away" | "offline" | string; status_text: string | null; open: number; teams: { id: string; name: string }[];
}
interface TeamRow { id: string; name: string; agents: number; online: number; open: number; waiting: number }
interface Overview {
  people: { customers: number; staff: number; staff_online: number };
  support: { open: number; pending: number; waiting: number; with_ai: number; closed_7d: number; first_response_ms_7d: number | null };
  deals: { active: number; closed: number; reported: number; messages_7d: number };
  teams: TeamRow[];
  staff: StaffRow[];
  vendii_staff: { user_id: string; name: string; role: "admin" | "agent" }[];
}
interface Reported {
  id: string; key: string; title: string; reason: string; reported_at: number; locked: boolean;
  context: { title: string | null; url: string | null };
  reported_by: { name: string } | null;
  members: { name: string; side: string }[];
}
interface WorkspaceRow { account_id: string; display_name: string; plan_id: string; status: string; last_synced_at: string | null; last_error: string | null }

// Q-pip's live statuses: online on its own, or what the person set (busy, away, on a call, in a meeting).
const PRESENCE_DOT: Record<string, string> = {
  online: "bg-trust", busy: "bg-danger", oncall: "bg-danger", meeting: "bg-cobalt", away: "bg-sun", offline: "bg-line-strong",
};

/**
 * Control of VENDII's messaging on Q-pip: the hub (support and listing chats), who answers support and in which
 * team, chats people reported, where new listing chats open, the messages bar, and the business team spaces.
 */
export default function MessagingAdminPage() {
  const t = useTranslations("messagingAdmin");
  const locale = useLocale();
  const toast = useToast();
  const qc = useQueryClient();
  const meta = useAdminMeta(true);
  const perms = new Set(meta.data?.permissions ?? []);
  const canWrite = perms.has("*") || perms.has("messaging.write") || perms.has("messaging.*");
  const [busy, setBusy] = useState<string | null>(null);
  // The support company's id in Q-pip (t_...), pasted before the first Connect; empty creates a new company.
  const [supportId, setSupportId] = useState<string | null>(null);

  const status = useQuery({ queryKey: ["admin-messaging"], queryFn: () => api<HubStatus>("/v1/admin/messaging") });
  const connected = Boolean(status.data?.connected);
  const overview = useQuery({
    queryKey: ["admin-messaging-overview"], queryFn: () => api<Overview>("/v1/admin/messaging/overview"),
    enabled: connected, refetchInterval: 30_000, retry: false,
  });
  const reported = useQuery({
    queryKey: ["admin-messaging-reported"], queryFn: () => api<Reported[]>("/v1/admin/messaging/reported"),
    enabled: connected, refetchInterval: 60_000, retry: false,
  });
  const workspaces = useQuery({ queryKey: ["admin-messaging-ws"], queryFn: () => api<WorkspaceRow[]>("/v1/admin/messaging/workspaces") });

  async function act(key: string, fn: () => Promise<unknown>, done: string) {
    setBusy(key);
    try {
      await fn();
      await qc.invalidateQueries({ queryKey: ["admin-messaging"] });
      await qc.invalidateQueries({ queryKey: ["admin-messaging-overview"] });
      toast(done);
    } catch (e) {
      toast(e instanceof ApiError ? e.problem.title : t("failed"), "error");
    } finally {
      setBusy(null);
    }
  }
  const save = (body: { provider?: string; dock?: boolean; dock_skin?: DockSkin }) =>
    act("settings", async () => {
      await api("/v1/admin/messaging/settings", { method: "PUT", body });
      if (body.dock_skin) await qc.invalidateQueries({ queryKey: ["messaging-dock"] }); // the bar on this page too
    }, t("saved"));

  const s = status.data;
  const o = overview.data;
  return (
    <div className="space-y-6">
      <header className="space-y-1">
        <h1 className="text-2xl font-extrabold">{t("title")}</h1>
        <p className="max-w-3xl text-sm text-ink-soft">{t("intro")}</p>
      </header>

      {/* Connection */}
      <section className="card space-y-3 p-5">
        <div className="flex flex-wrap items-center gap-3">
          <Link2 size={18} className="text-cobalt" />
          <h2 className="me-auto font-bold">{t("hub.title")}</h2>
          {s && <Badge tone={s.connected ? (s.last_error ? "warn" : "ok") : "neutral"}>{s.connected ? t("hub.connected") : t("hub.notConnected")}</Badge>}
        </div>
        {status.isLoading ? <div className="skeleton h-16" /> : s && (
          <>
            <p className="text-sm text-ink-soft">{s.available ? (s.connected ? t("hub.connectedText") : t("hub.notConnectedText")) : t("hub.unavailable")}</p>
            <dl className="grid gap-x-6 gap-y-1 text-sm sm:grid-cols-3">
              <Fact label={t("hub.company")} value={s.tenant_id ?? "—"} mono />
              <Fact label={t("hub.synced")} value={s.last_synced_at ? relativeTime(s.last_synced_at, locale) : "—"} />
              <Fact label={t("hub.listingChats")} value={s.listing_chats ? t("hub.openClosed", { open: s.listing_chats.open, closed: s.listing_chats.closed }) : "—"} />
            </dl>
            {s.last_error && <p className="rounded-md bg-danger/10 p-2 text-sm text-danger">{s.last_error}</p>}
            {canWrite && s.available && !s.connected && (
              <label className="block max-w-md space-y-1 text-sm">
                <span className="font-semibold">{t("hub.supportId")}</span>
                <input className="field h-10 font-mono" dir="ltr" placeholder="t_…" spellCheck={false} autoComplete="off"
                       value={supportId ?? s.support_tenant_id ?? ""} onChange={(e) => setSupportId(e.target.value)} />
                <span className="block text-xs text-ink-soft">{t("hub.supportIdHint")}</span>
              </label>
            )}
            {canWrite && s.available && (
              <div className="flex flex-wrap gap-2">
                <button className="btn-primary h-10" disabled={busy !== null}
                        onClick={() => void act("connect", () => api("/v1/admin/messaging/connect", {
                          method: "POST",
                          body: s.connected || supportId === null ? {} : { support_tenant_id: supportId.trim() },
                        }), t("hub.done"))}>
                  <Link2 size={16} /> {s.connected ? t("hub.repair") : ((supportId ?? s.support_tenant_id ?? "").trim() ? t("hub.connectAdopt") : t("hub.connect"))}
                </button>
                {s.connected && (
                  <button className="btn-outline h-10" disabled={busy !== null}
                          onClick={() => void act("sync", () => api("/v1/admin/messaging/sync-staff", { method: "POST", body: {} }), t("hub.syncDone"))}>
                    <RefreshCw size={16} className={busy === "sync" ? "animate-spin" : ""} /> {t("hub.syncStaff")}
                  </button>
                )}
              </div>
            )}
          </>
        )}
      </section>

      {/* Where chats open, and the messages bar */}
      {s?.connected && (
        <section className="card grid gap-5 p-5 md:grid-cols-2">
          <div className="space-y-2">
            <h2 className="font-bold">{t("provider.title")}</h2>
            <p className="text-sm text-ink-soft">{t("provider.text")}</p>
            <div className="max-w-sm">
              <Segmented<"vendii" | "qpip"> value={s.provider} label={t("provider.title")}
                                            onChange={(v) => canWrite && v !== s.provider && void save({ provider: v })}
                                            options={[{ value: "vendii", label: t("provider.vendii") }, { value: "qpip", label: t("provider.qpip") }]} />
            </div>
          </div>
          <div className="space-y-2">
            <h2 className="font-bold">{t("dock.title")}</h2>
            <p className="text-sm text-ink-soft">{t("dock.text")}</p>
            <label className="inline-flex items-center gap-3 text-sm font-semibold">
              <Switch on={s.dock} label={t("dock.title")} onChange={(v) => canWrite && void save({ dock: v })} />
              {s.dock ? t("dock.on") : t("dock.off")}
            </label>
          </div>
          <div className="space-y-3 md:col-span-2">
            <div>
              <h2 className="font-bold">{t("skin.title")}</h2>
              <p className="text-sm text-ink-soft">{t("skin.text")}</p>
            </div>
            <DockSkinPicker value={s.dock_skin ?? "neon"} disabled={!canWrite || busy !== null}
                            onChange={(v) => v && v !== s.dock_skin && void save({ dock_skin: v })} />
          </div>
        </section>
      )}

      {/* Numbers */}
      {o && (
        <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Stat icon={<Headset size={16} />} label={t("stats.waiting")} value={o.support.waiting} hint={t("stats.openPending", { open: o.support.open, pending: o.support.pending })} tone={o.support.waiting ? "warn" : undefined} />
          <Stat icon={<UsersRound size={16} />} label={t("stats.agentsOnline")} value={`${o.people.staff_online}/${o.people.staff}`} hint={t("stats.customers", { n: o.people.customers })} />
          <Stat icon={<MessagesSquare size={16} />} label={t("stats.listingChats")} value={o.deals.active} hint={t("stats.dealMessages", { n: o.deals.messages_7d })} />
          <Stat icon={<Flag size={16} />} label={t("stats.reported")} value={o.deals.reported} hint={o.support.first_response_ms_7d ? t("stats.firstResponse", { m: Math.max(1, Math.round(o.support.first_response_ms_7d / 60000)) }) : t("stats.noResponseYet")} tone={o.deals.reported ? "danger" : undefined} />
        </section>
      )}

      {/* Agents */}
      {o && (
        <section className="card space-y-3 p-5">
          <h2 className="font-bold">{t("agents.title")}</h2>
          <p className="text-sm text-ink-soft">{t("agents.text")}</p>
          {o.staff.length === 0 ? <p className="text-sm text-ink-faint">{t("agents.none")}</p> : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="text-start text-xs text-ink-faint">
                  <tr><th className="py-2 text-start">{t("agents.name")}</th><th className="text-start">{t("agents.status")}</th>
                    <th className="text-start">{t("agents.teams")}</th><th className="text-end">{t("agents.open")}</th></tr>
                </thead>
                <tbody>
                  {o.staff.map((a) => (
                    <tr key={a.id} className="border-t border-line">
                      <td className="py-2"><span className="font-semibold">{a.name}</span> <span className="text-xs text-ink-faint">{t(`agents.role.${a.role}`)}</span></td>
                      <td><span className="inline-flex items-center gap-1.5">
                        <span className={`h-2 w-2 rounded-full ${PRESENCE_DOT[a.presence] ?? "bg-line-strong"}`} />
                        {t(`agents.presence.${a.presence in PRESENCE_DOT ? a.presence : "offline"}`)}
                        {a.status_text && <span className="text-ink-faint">· {a.status_text}</span>}
                      </span></td>
                      <td className="text-ink-soft">{a.teams.map((x) => x.name).join(", ") || "—"}</td>
                      <td className="text-end tabular">{a.open}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {/* Teams */}
      {o && (
        <section className="card space-y-3 p-5">
          <h2 className="font-bold">{t("teams.title")}</h2>
          <p className="text-sm text-ink-soft">{t("teams.text")}</p>
          <div className="grid gap-3 md:grid-cols-2">
            {o.teams.map((team) => (
              <TeamCard key={team.id} team={team} staff={o.staff} people={o.vendii_staff} canWrite={canWrite}
                        onSave={(members) => act(`team:${team.name}`, () => api(`/v1/admin/messaging/teams/${encodeURIComponent(team.name)}`, { method: "PUT", body: { members } }), t("saved"))} />
            ))}
          </div>
        </section>
      )}

      {/* Reported chats */}
      {connected && (
        <section className="card space-y-3 p-5">
          <h2 className="font-bold">{t("reported.title")}</h2>
          <p className="text-sm text-ink-soft">{t("reported.text")}</p>
          {(reported.data ?? []).length === 0 ? <p className="text-sm text-ink-faint">{t("reported.none")}</p> : (
            <ul className="divide-y divide-line">
              {reported.data!.map((r) => (
                <li key={r.id} className="flex flex-wrap items-center gap-3 py-3 text-sm">
                  <div className="me-auto min-w-0">
                    <p className="truncate font-semibold">{r.context.title || r.title}</p>
                    <p className="text-ink-soft">
                      {t(`reported.reason.${["scam", "abuse", "spam", "payment_outside"].includes(r.reason) ? r.reason : "other"}`)}
                      {r.reported_by && ` · ${t("reported.by", { name: r.reported_by.name })}`}
                      {` · ${relativeTime(new Date(r.reported_at).toISOString(), locale)}`}
                    </p>
                    <p className="text-xs text-ink-faint">{r.members.map((m) => `${m.name} (${t(`reported.side.${["buyer", "seller", "broker"].includes(m.side) ? m.side : "staff"}`)})`).join(" · ")}</p>
                  </div>
                  {r.locked && <Badge>{t("reported.closed")}</Badge>}
                  <Link href={{ pathname: "/messages", query: { c: r.id } }} className="btn-outline h-9">{t("reported.open")}</Link>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {/* Business team spaces */}
      <section className="card space-y-3 p-5">
        <h2 className="font-bold">{t("workspaces.title")}</h2>
        <p className="text-sm text-ink-soft">{t("workspaces.text")}</p>
        {(workspaces.data ?? []).length === 0 ? <p className="text-sm text-ink-faint">{t("workspaces.none")}</p> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-xs text-ink-faint">
                <tr><th className="py-2 text-start">{t("workspaces.business")}</th><th className="text-start">{t("workspaces.plan")}</th>
                  <th className="text-start">{t("workspaces.state")}</th><th className="text-end">{t("hub.synced")}</th></tr>
              </thead>
              <tbody>
                {workspaces.data!.map((w) => (
                  <tr key={w.account_id} className="border-t border-line">
                    <td className="py-2 font-semibold">{w.display_name}</td>
                    <td>{w.plan_id}</td>
                    <td><Badge tone={w.status === "active" ? (w.last_error ? "warn" : "ok") : "neutral"}>{t(`workspaces.status.${w.status === "active" ? "active" : "paused"}`)}</Badge></td>
                    <td className="text-end text-ink-soft">{w.last_synced_at ? relativeTime(w.last_synced_at, locale) : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

function Fact({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  return (
    <div>
      <dt className="text-xs text-ink-faint">{label}</dt>
      <dd className={mono ? "font-mono text-xs" : "font-semibold"}>{value}</dd>
    </div>
  );
}

function Stat({ icon, label, value, hint, tone }: { icon: ReactNode; label: string; value: number | string; hint: string; tone?: "warn" | "danger" }) {
  return (
    <div className="card space-y-1 p-4">
      <p className="flex items-center gap-1.5 text-xs font-semibold text-ink-faint">{icon} {label}</p>
      <p className={`text-2xl font-extrabold tabular ${tone === "danger" ? "text-danger" : tone === "warn" ? "text-sun" : ""}`}>{value}</p>
      <p className="text-xs text-ink-soft">{hint}</p>
    </div>
  );
}

function TeamCard({ team, staff, people, canWrite, onSave }: {
  team: TeamRow; staff: StaffRow[]; people: Overview["vendii_staff"]; canWrite: boolean; onSave(members: string[]): Promise<void>;
}) {
  const t = useTranslations("messagingAdmin");
  const current = new Set(staff.filter((a) => a.teams.some((x) => x.id === team.id) && a.external_id?.startsWith("user:"))
    .map((a) => a.external_id!.slice(5)));
  const [picked, setPicked] = useState<Set<string> | null>(null);
  const chosen = picked ?? current;
  const changed = picked !== null && (picked.size !== current.size || [...picked].some((x) => !current.has(x)));
  return (
    <div className="rounded-[var(--radius-card)] p-4 ring-1 ring-line">
      <div className="flex items-center gap-2">
        <p className="me-auto font-semibold">{team.name}</p>
        {team.waiting > 0 && <Badge tone="warn">{t("teams.waiting", { n: team.waiting })}</Badge>}
      </div>
      <p className="mb-2 text-xs text-ink-soft">{t("teams.line", { agents: team.agents, online: team.online, open: team.open })}</p>
      {people.length === 0 ? <p className="text-xs text-ink-faint">{t("agents.none")}</p> : (
        <ul className="space-y-1">
          {people.map((p) => (
            <li key={p.user_id}>
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" disabled={!canWrite} checked={chosen.has(p.user_id)}
                       onChange={(e) => {
                         const next = new Set(chosen);
                         if (e.target.checked) next.add(p.user_id); else next.delete(p.user_id);
                         setPicked(next);
                       }} />
                {p.name} <span className="text-xs text-ink-faint">{t(`agents.role.${p.role}`)}</span>
              </label>
            </li>
          ))}
        </ul>
      )}
      {canWrite && changed && (
        <div className="mt-3 flex gap-2">
          <button className="btn-primary h-9" onClick={() => void onSave([...chosen]).then(() => setPicked(null))}>{t("teams.save")}</button>
          <button className="btn-outline h-9" onClick={() => setPicked(null)}>{t("teams.cancel")}</button>
        </div>
      )}
    </div>
  );
}
