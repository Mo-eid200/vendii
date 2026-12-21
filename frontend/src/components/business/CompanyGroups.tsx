"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Archive, CheckCircle2, Clock, Loader2, Pencil, Plus, ShieldCheck, UsersRound } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";

interface GroupMember { user_id: string; admin: boolean; name: string | null }
interface Group {
  id: string; name: string; description: string | null; members: GroupMember[];
  synced_at: string | null; sync_error: string | null; updated_at: string;
}
interface Colleague { user_id: string; display_name: string | null; email: string | null; role: string; work_email?: string | null }

/** A business's internal groups (departments, branches, project teams), chosen from its team and sent to its team chat. */
export function CompanyGroups({ accountId }: { accountId: string }) {
  const t = useTranslations("communications.groups");
  const qc = useQueryClient();
  const key = ["business-groups", accountId];
  const q = useQuery({ queryKey: key, queryFn: () => api<{ items: Group[]; workspace: string }>("/v1/business/groups") });
  const team = useQuery({ queryKey: ["business-members", accountId], queryFn: () => api<{ items: Colleague[] }>("/v1/business/members") });
  const [editing, setEditing] = useState<Group | "new" | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const items = q.data?.items ?? [];
  const off = q.data?.workspace !== "active";

  async function archive(g: Group) {
    if (!window.confirm(t("archiveConfirm", { name: g.name }))) return;
    setBusy(g.id);
    setError(null);
    try {
      qc.setQueryData(key, await api(`/v1/business/groups/${g.id}`, { method: "DELETE" }));
    } catch (e) {
      setError(e instanceof ApiError ? e.problem.title : t("failed"));
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="card space-y-4 p-5">
      <div className="flex flex-wrap items-start gap-3">
        <div className="me-auto min-w-0">
          <h2 className="font-bold">{t("title")}</h2>
          <p className="text-sm text-ink-soft">{t("hint")}</p>
        </div>
        {editing === null && (
          <button type="button" className="btn-primary h-10 text-sm" onClick={() => setEditing("new")}><Plus size={16} /> {t("new")}</button>
        )}
      </div>
      {off && (
        <p className="flex flex-wrap items-center gap-2 rounded-lg bg-canvas p-3 text-sm text-ink-soft">
          <Clock size={16} className="text-cobalt" /> <span className="me-auto">{t("waitingForChat")}</span>
          <Link href="/account/workspace" className="font-semibold text-cobalt hover:underline">{t("turnOnChat")}</Link>
        </p>
      )}
      {error && <p className="rounded-lg bg-danger-tint p-3 text-sm text-danger" role="alert">{error}</p>}

      {editing !== null && (
        <GroupEditor key={editing === "new" ? "new" : editing.id} group={editing === "new" ? null : editing}
                     team={team.data?.items ?? []} onDone={async (saved) => {
                       setEditing(null);
                       if (saved) await qc.invalidateQueries({ queryKey: key });
                     }} />
      )}

      {q.isLoading ? <div className="skeleton h-20" /> : items.length === 0 && editing === null ? (
        <p className="rounded-xl border border-dashed border-line p-6 text-center text-sm text-ink-faint">{t("empty")}</p>
      ) : (
        <ul className="divide-y divide-line rounded-xl border border-line">
          {items.map((g) => (
            <li key={g.id} className="flex items-center gap-3 px-4 py-3">
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-cobalt-tint text-cobalt"><UsersRound size={19} /></span>
              <div className="min-w-0 flex-1">
                <p className="truncate font-semibold" dir="auto">{g.name}</p>
                <p className="truncate text-sm text-ink-soft">
                  {t("members", { count: g.members.length })}
                  {g.members.length > 0 && <> · <span dir="auto">{g.members.slice(0, 3).map((m) => m.name ?? "?").join(", ")}{g.members.length > 3 ? "…" : ""}</span></>}
                </p>
              </div>
              <div className="flex shrink-0 items-center gap-1">
              {!off && (g.sync_error ? (
                <span className="chip h-7 cursor-default text-xs text-danger" title={g.sync_error}><AlertTriangle size={13} /> {t("notSent")}</span>
              ) : g.synced_at ? (
                <span className="chip hidden h-7 cursor-default text-xs text-trust sm:inline-flex"><CheckCircle2 size={13} /> {t("inChat")}</span>
              ) : null)}
              <button type="button" className="btn-ghost h-9 text-sm" disabled={busy !== null} onClick={() => setEditing(g)}><Pencil size={15} /> {t("edit")}</button>
              <button type="button" className="btn-ghost h-9 text-sm text-danger" disabled={busy !== null} onClick={() => void archive(g)}>
                {busy === g.id ? <Loader2 size={15} className="animate-spin" /> : <Archive size={15} />} {t("archive")}
              </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function GroupEditor({ group, team, onDone }: { group: Group | null; team: Colleague[]; onDone: (saved: boolean) => void }) {
  const t = useTranslations("communications.groups");
  const tr = useTranslations("business");
  const [name, setName] = useState(group?.name ?? "");
  const [description, setDescription] = useState(group?.description ?? "");
  const [picked, setPicked] = useState<Map<string, boolean>>(() => new Map((group?.members ?? []).map((m) => [m.user_id, m.admin])));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const toggle = (id: string) => setPicked((p) => { const n = new Map(p); if (n.has(id)) n.delete(id); else n.set(id, false); return n; });
  const admin = (id: string) => setPicked((p) => { const n = new Map(p); n.set(id, !n.get(id)); return n; });

  async function save(e: FormEvent) {
    e.preventDefault();
    if (!picked.size) return setError(t("pickSomeone"));
    setBusy(true);
    setError(null);
    try {
      const body = { name: name.trim(), description: description.trim() || null, members: [...picked].map(([user_id, a]) => ({ user_id, admin: a })) };
      await api(group ? `/v1/business/groups/${group.id}` : "/v1/business/groups", { method: group ? "PUT" : "POST", body });
      onDone(true);
    } catch (err) {
      const c = err instanceof ApiError ? err.problem.code : "";
      setError(c === "group_name_taken" ? t("nameTaken") : c === "not_a_member" ? t("notOnTeam") : err instanceof ApiError ? err.problem.title : t("failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={save} className="appear space-y-4 rounded-xl border border-line bg-canvas p-4">
      <h3 className="font-semibold">{group ? t("editTitle") : t("newTitle")}</h3>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block">
          <span className="label">{t("name")}</span>
          <input className="field" required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} placeholder={t("namePlaceholder")} autoFocus />
        </label>
        <label className="block">
          <span className="label">{t("description")}</span>
          <input className="field" maxLength={500} value={description} onChange={(e) => setDescription(e.target.value)} placeholder={t("descriptionPlaceholder")} />
        </label>
      </div>
      <div className="space-y-2">
        <p className="label">{t("who", { count: picked.size })}</p>
        <ul className="max-h-72 divide-y divide-line overflow-y-auto rounded-xl border border-line bg-surface">
          {team.map((m) => {
            const on = picked.has(m.user_id);
            return (
              <li key={m.user_id} className="flex items-center gap-3 px-3 py-2.5 text-sm">
                <input type="checkbox" className="h-4 w-4 accent-[var(--cobalt)]" checked={on} onChange={() => toggle(m.user_id)}
                       id={`gm-${m.user_id}`} />
                <label htmlFor={`gm-${m.user_id}`} className="me-auto min-w-0 cursor-pointer">
                  <span className="block truncate font-medium">{m.display_name ?? m.work_email ?? m.email}</span>
                  <span className="block truncate text-xs text-ink-faint">{tr(`roles.${m.role}`)}</span>
                </label>
                {on && (
                  <button type="button" aria-pressed={picked.get(m.user_id)} onClick={() => admin(m.user_id)}
                          className={`chip h-8 text-xs ${picked.get(m.user_id) ? "border-cobalt text-cobalt" : "text-ink-soft"}`}>
                    <ShieldCheck size={14} /> {t("groupAdmin")}
                  </button>
                )}
              </li>
            );
          })}
        </ul>
      </div>
      {error && <p className="rounded-lg bg-danger-tint p-3 text-sm text-danger" role="alert">{error}</p>}
      <div className="flex gap-2">
        <button type="submit" className="btn-primary" disabled={busy || !name.trim()}>{busy && <Loader2 size={16} className="animate-spin" />} {t("save")}</button>
        <button type="button" className="btn-ghost" onClick={() => onDone(false)}>{t("cancel")}</button>
      </div>
    </form>
  );
}
