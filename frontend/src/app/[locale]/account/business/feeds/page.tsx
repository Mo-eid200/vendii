"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle, CheckCircle2, ChevronDown, Clock3, FileCode2, Loader2, Pause, Play, Plus, RefreshCw, Rss, Trash2, X,
} from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useState, type FormEvent } from "react";
import { Collapse } from "@/components/motion/Collapse";
import { Link, useRouter } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { errorCode, FEED_INTERVALS, feedHealth, isManager, type Feed, type FeedItem, type FeedRun } from "@/lib/agency";
import { useWorkspace } from "@/lib/workspace";

interface FeedList { feeds: Feed[]; limit: number; max_items: number }

const EMPTY = { name: "", url: "", format: "auto", interval_hours: 12, auto_publish: true, on_missing: "pause" };
const HEALTH_STYLE: Record<ReturnType<typeof feedHealth>, string> = {
  ok: "bg-trust-tint text-trust", warn: "bg-signal-tint text-ink", failing: "bg-danger-tint text-danger",
  paused: "bg-canvas text-ink-soft", waiting: "bg-cobalt-tint text-cobalt",
};

/** An agency's own XML or CSV export, read every few hours: new listings appear, changes follow, sold ones pause. */
export default function FeedsPage() {
  const t = useTranslations("agency");
  const ws = useWorkspace();
  const router = useRouter();
  const qc = useQueryClient();
  const manager = isManager(ws.business?.role);
  const key = ["business-feeds", ws.business?.account_id];
  const q = useQuery({
    queryKey: key, queryFn: () => api<FeedList>("/v1/business/feeds"), enabled: ws.mode === "business" && manager,
    // While a file is being read, look again shortly so the result shows without a reload.
    refetchInterval: (query) => (query.state.data?.feeds.some((f) => f.run_requested) ? 15_000 : false),
  });
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState(EMPTY);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);

  useEffect(() => {
    if (ws.ready && ws.mode !== "business") router.replace("/account");
  }, [ws.ready, ws.mode, router]);

  function explain(err: unknown): string {
    if (!(err instanceof ApiError)) return t("errors.network");
    const c = err.problem.code ?? "";
    if (t.has(`errors.${c}`)) return t(`errors.${c}`, { limit: String(err.problem.details?.limit ?? "") });
    return err.problem.title;
  }

  async function call(id: string, fn: () => Promise<unknown>) {
    setBusy(id);
    setError(null);
    try {
      await fn();
      await qc.invalidateQueries({ queryKey: key });
      return true;
    } catch (err) {
      setError(explain(err));
      return false;
    } finally {
      setBusy(null);
    }
  }

  async function add(e: FormEvent) {
    e.preventDefault();
    const ok = await call("new", () => api("/v1/business/feeds", { method: "POST", body: { ...form, name: form.name.trim() || t("defaultName") } }));
    if (ok) {
      setForm(EMPTY);
      setAdding(false);
    }
  }

  if (ws.ready && ws.mode === "business" && !manager) {
    return <p className="panel p-8 text-center text-ink-soft">{t("feeds.managersOnly")}</p>;
  }

  const data = q.data;
  const full = data ? data.feeds.length >= data.limit : false;

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-center gap-3">
        <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-ink/5"><Rss size={22} /></span>
        <div className="me-auto">
          <h1 className="text-[28px] font-bold leading-tight">{t("feeds.title")}</h1>
          <p className="text-sm text-ink-soft">{t("feeds.intro")}</p>
        </div>
        {data && !adding && (
          <button type="button" className="btn-primary" disabled={full} onClick={() => setAdding(true)}
                  title={full ? t("errors.feed_limit", { limit: String(data.limit) }) : undefined}>
            <Plus size={18} /> {t("feeds.add")}
          </button>
        )}
      </header>

      {error && <p className="rounded-lg bg-danger-tint p-3 text-sm text-danger" role="alert">{error}</p>}

      <Collapse open={adding}>
        <form onSubmit={add} className="card space-y-4 p-5">
          <div className="flex items-center gap-2">
            <h2 className="me-auto text-lg font-bold">{t("feeds.addTitle")}</h2>
            <button type="button" className="btn-ghost h-9 w-9 p-0" aria-label={t("cancel")} onClick={() => setAdding(false)}><X size={18} /></button>
          </div>
          <div className="grid gap-4 sm:grid-cols-[1fr_2fr]">
            <label className="block">
              <span className="label">{t("feeds.name")}</span>
              <input className="field" maxLength={80} value={form.name} placeholder={t("defaultName")}
                     onChange={(e) => setForm({ ...form, name: e.target.value })} />
            </label>
            <label className="block">
              <span className="label">{t("feeds.url")}</span>
              <input className="field" type="url" dir="ltr" required maxLength={1000} value={form.url}
                     placeholder="https://www.agency.al/export/vendii.xml" onChange={(e) => setForm({ ...form, url: e.target.value })} />
              <span className="mt-1 block text-xs text-ink-faint">{t("feeds.urlHint")}</span>
            </label>
          </div>
          <div className="grid gap-4 sm:grid-cols-3">
            <label className="block">
              <span className="label">{t("feeds.format")}</span>
              <select className="field" value={form.format} onChange={(e) => setForm({ ...form, format: e.target.value })}>
                {(["auto", "xml", "csv"] as const).map((f) => <option key={f} value={f}>{t(`feeds.formats.${f}`)}</option>)}
              </select>
            </label>
            <label className="block">
              <span className="label">{t("feeds.every")}</span>
              <select className="field" value={form.interval_hours} onChange={(e) => setForm({ ...form, interval_hours: Number(e.target.value) })}>
                {FEED_INTERVALS.map((h) => <option key={h} value={h}>{t("feeds.hours", { n: h })}</option>)}
              </select>
            </label>
            <label className="block">
              <span className="label">{t("feeds.whenMissing")}</span>
              <select className="field" value={form.on_missing} onChange={(e) => setForm({ ...form, on_missing: e.target.value })}>
                <option value="pause">{t("feeds.missing.pause")}</option>
                <option value="keep">{t("feeds.missing.keep")}</option>
              </select>
            </label>
          </div>
          <label className="flex items-start gap-3 text-sm">
            <input type="checkbox" className="mt-1" checked={form.auto_publish} onChange={(e) => setForm({ ...form, auto_publish: e.target.checked })} />
            <span><span className="font-semibold">{t("feeds.autoPublish")}</span><br /><span className="text-ink-soft">{t("feeds.autoPublishHint")}</span></span>
          </label>
          <div className="flex flex-wrap items-center gap-3">
            <button type="submit" className="btn-primary" disabled={busy === "new" || !/^https?:\/\//.test(form.url)}>
              {busy === "new" ? <Loader2 size={18} className="animate-spin" /> : <Rss size={18} />} {t("feeds.connect")}
            </button>
            <p className="text-sm text-ink-soft">{t("feeds.firstRead")}</p>
          </div>
        </form>
      </Collapse>

      {q.isLoading && <div className="space-y-3"><div className="skeleton h-28" /><div className="skeleton h-28" /></div>}

      {data && data.feeds.length === 0 && !adding && (
        <section className="panel space-y-3 p-8 text-center">
          <Rss size={28} className="mx-auto text-cobalt" />
          <h2 className="text-lg font-bold">{t("feeds.emptyTitle")}</h2>
          <p className="mx-auto max-w-xl text-ink-soft">{t("feeds.emptyBody")}</p>
          <button type="button" className="btn-primary mx-auto" onClick={() => setAdding(true)}><Plus size={18} /> {t("feeds.add")}</button>
        </section>
      )}

      <ul className="space-y-3">
        {data?.feeds.map((f) => (
          <FeedCard key={f.id} feed={f} busy={busy === f.id} open={open === f.id}
                    onToggle={() => setOpen(open === f.id ? null : f.id)}
                    onRun={() => void call(f.id, () => api(`/v1/business/feeds/${f.id}/run`, { method: "POST" }))}
                    onPause={(paused) => void call(f.id, () => api(`/v1/business/feeds/${f.id}`, { method: "PATCH", body: { paused } }))}
                    onChange={(body) => void call(f.id, () => api(`/v1/business/feeds/${f.id}`, { method: "PATCH", body }))}
                    onDelete={() => window.confirm(t("feeds.deleteConfirm", { name: f.name, n: f.listings }))
                      && void call(f.id, () => api(`/v1/business/feeds/${f.id}`, { method: "DELETE" }))} />
        ))}
      </ul>

      {data && <FormatGuide maxItems={data.max_items} />}
    </div>
  );
}

function FeedCard({ feed: f, busy, open, onToggle, onRun, onPause, onChange, onDelete }: {
  feed: Feed; busy: boolean; open: boolean; onToggle(): void; onRun(): void; onPause(paused: boolean): void;
  onChange(body: Record<string, unknown>): void; onDelete(): void;
}) {
  const t = useTranslations("agency");
  const locale = useLocale();
  const health = feedHealth(f);
  const when = (iso: string | null) => (iso ? new Date(iso).toLocaleString(locale, { dateStyle: "medium", timeStyle: "short" }) : "—");
  const lastError = errorCode(f.last_error);
  const run = f.last_run;

  return (
    <li className="card">
      <div className="flex flex-wrap items-center gap-3 p-4 sm:px-5">
        <span className={`badge h-6 px-2 text-xs ${HEALTH_STYLE[health]}`}>{t(`feeds.health.${health}`)}</span>
        <div className="min-w-0 flex-1">
          <p className="truncate font-semibold">{f.name}</p>
          <p className="truncate text-sm text-ink-soft" dir="ltr">{f.url}</p>
        </div>
        <div className="flex items-center gap-4 text-sm text-ink-soft tabular">
          <span title={t("feeds.listings")}>{t("feeds.listingsN", { n: f.listings })}</span>
          {f.problems > 0 && <span className="font-semibold text-danger">{t("feeds.problemsN", { n: f.problems })}</span>}
        </div>
        <div className="flex items-center gap-1.5">
          {f.status !== "paused" && (
            <button type="button" className="chip" disabled={busy || f.run_requested} onClick={onRun}>
              {f.run_requested ? <Loader2 size={14} className="animate-spin" /> : <RefreshCw size={14} />}
              {f.run_requested ? t("feeds.reading") : t("feeds.readNow")}
            </button>
          )}
          <button type="button" className="chip" disabled={busy} onClick={() => onPause(f.status !== "paused")}>
            {f.status === "paused" ? <Play size={14} /> : <Pause size={14} />} {f.status === "paused" ? t("feeds.resume") : t("feeds.pause")}
          </button>
          <button type="button" className="btn-ghost h-9 w-9 p-0" aria-expanded={open} aria-label={t("feeds.details")} onClick={onToggle}>
            <ChevronDown size={18} className={`transition-transform ${open ? "rotate-180" : ""}`} />
          </button>
        </div>
      </div>

      <div className="flex flex-wrap gap-x-6 gap-y-1 border-t border-line px-4 py-3 text-sm text-ink-soft sm:px-5">
        <span className="inline-flex items-center gap-1.5"><Clock3 size={14} /> {t("feeds.lastRead", { when: when(f.last_run_at) })}</span>
        {f.status !== "paused" && <span>{t("feeds.nextRead", { when: when(f.next_run_at) })}</span>}
        {run && run.status !== "running" && (
          <span>{t("feeds.lastResult", { created: run.created, updated: run.updated, removed: run.removed, failed: run.failed })}</span>
        )}
      </div>
      {f.status === "failing" && (
        <p className="mx-4 mb-3 flex items-start gap-2 rounded-lg bg-danger-tint px-3 py-2 text-sm text-danger sm:mx-5">
          <AlertTriangle size={16} className="mt-0.5 shrink-0" />
          {t("feeds.failing", { n: f.failures, reason: lastError && t.has(`codes.${lastError}`) ? t(`codes.${lastError}`) : (f.last_error ?? "") })}
        </p>
      )}

      <Collapse open={open}>{open && <FeedDetails feed={f} busy={busy} onChange={onChange} onDelete={onDelete} />}</Collapse>
    </li>
  );
}

function FeedDetails({ feed: f, busy, onChange, onDelete }: {
  feed: Feed; busy: boolean; onChange(body: Record<string, unknown>): void; onDelete(): void;
}) {
  const t = useTranslations("agency");
  const locale = useLocale();
  const problems = useQuery({
    queryKey: ["feed-items", f.id, f.last_run_at], queryFn: () => api<{ items: FeedItem[] }>(`/v1/business/feeds/${f.id}/items`, { query: { problems: true, limit: 100 } }),
  });
  const runs = useQuery({
    queryKey: ["feed-runs", f.id, f.last_run_at], queryFn: () => api<{ items: FeedRun[] }>(`/v1/business/feeds/${f.id}/runs`, { query: { limit: 10 } }),
  });
  const reason = (code: string | null, detail: string | null) =>
    code && t.has(`codes.${code}`) ? t(`codes.${code}`) : detail ?? code ?? "";

  return (
    <div className="space-y-5 border-t border-line p-4 sm:p-5">
      <div className="grid gap-4 sm:grid-cols-3">
        <label className="block">
          <span className="label">{t("feeds.every")}</span>
          <select className="field" value={f.interval_hours} disabled={busy} onChange={(e) => onChange({ interval_hours: Number(e.target.value) })}>
            {FEED_INTERVALS.map((h) => <option key={h} value={h}>{t("feeds.hours", { n: h })}</option>)}
          </select>
        </label>
        <label className="block">
          <span className="label">{t("feeds.whenMissing")}</span>
          <select className="field" value={f.on_missing} disabled={busy} onChange={(e) => onChange({ on_missing: e.target.value })}>
            <option value="pause">{t("feeds.missing.pause")}</option>
            <option value="keep">{t("feeds.missing.keep")}</option>
          </select>
        </label>
        <label className="flex items-center gap-3 self-end pb-2 text-sm">
          <input type="checkbox" checked={f.auto_publish} disabled={busy} onChange={(e) => onChange({ auto_publish: e.target.checked })} />
          {t("feeds.autoPublish")}
        </label>
      </div>

      <section>
        <h3 className="mb-2 font-bold">{t("feeds.problemsTitle")}</h3>
        {problems.isLoading && <div className="skeleton h-16" />}
        {problems.data && problems.data.items.length === 0 && (
          <p className="flex items-center gap-2 text-sm text-trust"><CheckCircle2 size={16} /> {t("feeds.noProblems")}</p>
        )}
        {problems.data && problems.data.items.length > 0 && (
          <ul className="divide-y divide-line rounded-xl border border-line text-sm">
            {problems.data.items.map((i) => (
              <li key={i.external_id} className="flex flex-wrap items-baseline gap-x-3 gap-y-1 px-3 py-2">
                <span className="font-mono text-xs text-ink-soft" dir="ltr">{i.external_id}</span>
                {i.listing_id && i.title
                  ? <Link href={`/sell?edit=${i.listing_id}`} className="truncate font-semibold hover:text-cobalt">{i.title}</Link>
                  : null}
                <span className="text-danger">{reason(i.error_code, i.error_detail)}</span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section>
        <h3 className="mb-2 font-bold">{t("feeds.historyTitle")}</h3>
        {runs.data && runs.data.items.length === 0 && <p className="text-sm text-ink-soft">{t("feeds.noRuns")}</p>}
        {runs.data && runs.data.items.length > 0 && (
          <ul className="space-y-1.5 text-sm">
            {runs.data.items.map((r) => (
              <li key={r.id} className="flex flex-wrap gap-x-3">
                <span className="tabular text-ink-soft">{new Date(r.started_at).toLocaleString(locale, { dateStyle: "short", timeStyle: "short" })}</span>
                <span className="font-semibold">{t(`feeds.runStatus.${r.status}`)}</span>
                {r.status === "failed"
                  ? <span className="text-danger">{reason(errorCode(r.error), r.error)}</span>
                  : <span className="text-ink-soft">{t("feeds.lastResult", { created: r.created, updated: r.updated, removed: r.removed, failed: r.failed })}</span>}
                {r.errors.some((e) => e.code === "shrink_guard") && <span className="text-danger">{t("codes.shrink_guard")}</span>}
              </li>
            ))}
          </ul>
        )}
      </section>

      <div className="flex flex-wrap items-center gap-3 border-t border-line pt-4">
        <p className="me-auto text-sm text-ink-soft">{t("feeds.deleteHint")}</p>
        <button type="button" className="btn-ghost text-danger" disabled={busy} onClick={onDelete}><Trash2 size={16} /> {t("feeds.delete")}</button>
      </div>
    </div>
  );
}

function FormatGuide({ maxItems }: { maxItems: number }) {
  const t = useTranslations("agency");
  const [open, setOpen] = useState(false);
  const xml = `<listings>
  <listing>
    <id>A-1024</id>
    <category>apartment</category>
    <transaction>sale</transaction>
    <title>Apartament 2+1 ne Bllok</title>
    <description>…</description>
    <price>185000</price>
    <currency>EUR</currency>
    <location>al.tirana.tirana.blloku</location>
    <bedrooms>2</bedrooms>
    <area_m2>96</area_m2>
    <images>
      <image>https://www.agency.al/photos/a1024-1.jpg</image>
    </images>
    <agent_email>ana@agency.al</agent_email>
  </listing>
</listings>`;
  return (
    <section className="panel p-5">
      <button type="button" className="flex w-full items-center gap-2 text-start" aria-expanded={open} onClick={() => setOpen(!open)}>
        <FileCode2 size={18} className="text-cobalt" />
        <span className="me-auto font-bold">{t("feeds.guideTitle")}</span>
        <ChevronDown size={18} className={`transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      <Collapse open={open}>
        <div className="space-y-3 pt-4 text-sm">
          <p className="text-ink-soft">{t("feeds.guideIntro", { max: maxItems })}</p>
          <ul className="list-disc space-y-1 ps-5 text-ink-soft">
            <li>{t("feeds.guideRequired")}</li>
            <li>{t("feeds.guideOptional")}</li>
            <li>{t("feeds.guideCsv")}</li>
            <li>{t("feeds.guideRules")}</li>
          </ul>
          <pre className="overflow-x-auto rounded-xl bg-canvas p-4 text-xs" dir="ltr"><code>{xml}</code></pre>
        </div>
      </Collapse>
    </section>
  );
}
