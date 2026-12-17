"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, Construction, Loader2, Plus } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useSearchParams } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { ProjectEditor } from "@/components/projects/ProjectEditor";
import { useRouter } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { isManager } from "@/lib/agency";
import { relativeTime } from "@/lib/format";
import { PROJECT_ORG_KINDS, slugPreview, type MyProject, type MyProjectRow } from "@/lib/projects";
import { useWorkspace } from "@/lib/workspace";

/** A developer's or agency's new-build projects: the list, a quick start with just the name, then the editor. */
export default function BusinessProjectsPage() {
  const t = useTranslations("projects");
  const tm = useTranslations("projects.manage");
  const locale = useLocale();
  const ws = useWorkspace();
  const router = useRouter();
  const params = useSearchParams();
  const qc = useQueryClient();
  const allowed = isManager(ws.business?.role) && PROJECT_ORG_KINDS.includes(ws.business?.kind ?? "");
  const q = useQuery({
    queryKey: ["business-projects", ws.business?.account_id],
    queryFn: () => api<{ items: MyProjectRow[]; limit: number }>("/v1/business/projects"),
    enabled: ws.mode === "business" && allowed,
  });
  const open = params.get("open");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (ws.ready && ws.mode !== "business") router.replace("/account");
  }, [ws.ready, ws.mode, router]);

  const go = (id: string | null) => router.push(id ? `/account/business/projects?open=${id}` : "/account/business/projects");

  async function create(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const p = await api<MyProject>("/v1/business/projects", { method: "POST", body: { name: name.trim() } });
      await qc.invalidateQueries({ queryKey: ["business-projects"] });
      setName("");
      go(p.id);
    } catch (err) {
      const c = err instanceof ApiError ? err.problem.code ?? "" : "";
      setError(err instanceof ApiError
        ? tm.has(`errors.${c}`) ? tm(`errors.${c}`, { limit: String(err.problem.details?.limit ?? "") }) : err.problem.title
        : tm("errors.network"));
    } finally {
      setBusy(false);
    }
  }

  if (!ws.ready || ws.mode !== "business") return <div className="skeleton h-40" />;
  if (!allowed) {
    return (
      <div className="panel p-8 text-center">
        <Construction size={32} className="mx-auto text-ink-faint" aria-hidden />
        <p className="mt-3 font-semibold">{tm("notForYou")}</p>
        <p className="mt-1 text-sm text-ink-soft">{tm("notForYouHint")}</p>
      </div>
    );
  }
  if (open) return <ProjectEditor id={open} onClose={() => go(null)} />;

  const items = q.data?.items ?? [];
  const full = q.data ? items.length >= q.data.limit : false;
  const slug = slugPreview(name);
  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-bold">{tm("title")}</h1>
        <p className="mt-1 text-ink-soft">{tm("intro")}</p>
      </header>

      {!full && (
        <form onSubmit={create} className="panel flex flex-wrap items-end gap-3 p-4">
          <label className="min-w-[16rem] flex-1"><span className="label">{tm("newName")}</span>
            <input className="field" value={name} onChange={(e) => setName(e.target.value)} minLength={3} maxLength={120} required
                   placeholder={tm("newNameHint")} dir="auto" />
            {slug.length >= 3 && <span className="mt-1 block text-xs text-ink-faint" dir="ltr">vendii.net/projects/{slug}</span>}
          </label>
          <button type="submit" className="btn-primary h-11" disabled={busy || name.trim().length < 3}>
            {busy ? <Loader2 size={16} className="animate-spin" aria-hidden /> : <Plus size={16} aria-hidden />} {tm("create")}
          </button>
          {error && <p className="w-full text-sm text-danger" role="alert">{error}</p>}
        </form>
      )}
      {full && <p className="rounded-[var(--radius-control)] bg-signal-tint px-4 py-3 text-sm">{tm("errors.project_limit", { limit: String(q.data?.limit ?? "") })}</p>}

      {q.isLoading ? <div className="skeleton h-40" /> : items.length === 0 ? (
        <div className="panel p-10 text-center">
          <Building2 size={32} className="mx-auto text-ink-faint" aria-hidden />
          <p className="mt-3 font-semibold">{tm("emptyTitle")}</p>
          <p className="mt-1 text-sm text-ink-soft">{tm("emptyHint")}</p>
        </div>
      ) : (
        <ul className="panel divide-y divide-line overflow-hidden">
          {items.map((p) => (
            <li key={p.id}>
              <button type="button" onClick={() => go(p.id)} className="flex w-full items-center gap-4 p-4 text-start transition hover:bg-ink/5">
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-semibold" dir="auto">{p.name}</span>
                  <span className="block text-sm text-ink-soft">
                    {t(`stage.${p.stage}`)}{p.stage !== "planned" ? ` · ${p.progress}%` : ""} · {tm("unitsShort", { n: p.units, live: p.units_public })}
                  </span>
                </span>
                <span className={`rounded-full px-2.5 py-1 text-xs font-semibold ${
                  p.status === "published" ? "bg-trust-tint text-trust" : p.status === "hidden" ? "bg-danger-tint text-danger" : "bg-canvas text-ink-soft"}`}>
                  {tm(`status.${p.status}`)}
                </span>
                <span className="hidden w-28 text-end text-xs text-ink-faint sm:block">{relativeTime(p.updated_at, locale)}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
