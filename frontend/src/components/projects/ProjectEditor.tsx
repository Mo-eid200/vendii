"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft, Building2, CheckCircle2, ExternalLink, EyeOff, Hammer, Loader2, Plus, Rocket, Trash2, X,
} from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { PhotoUploader, type UploadedPhoto } from "@/components/PhotoUploader";
import { LocationPicker, type PinValue } from "@/components/sell/LocationPicker";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { formatMoney, pick } from "@/lib/format";
import {
  AMENITIES, PROJECT_STAGES, planTotal, type Amenity, type MyProject, type PlanStep, type ProjectStage, type UnitCandidate,
} from "@/lib/projects";
import type { Location } from "@/lib/types";

const PHOTO_LIMIT = 30;
const UPDATE_PHOTOS = 10;

interface Form {
  name: string; summary: string; description: string; stage: ProjectStage; progress: number;
  starts_on: string; handover_on: string; floors: string; units_total: string; address: string;
  amenities: Amenity[]; plan: PlanStep[]; video_url: string; tour_url: string;
}

function toForm(p: MyProject): Form {
  return {
    name: p.name, summary: p.summary ?? "", description: p.description ?? "", stage: p.stage, progress: p.progress,
    starts_on: p.starts_on ?? "", handover_on: p.handover_on ?? "", floors: p.floors ? String(p.floors) : "",
    units_total: p.units_total ? String(p.units_total) : "", address: p.address ?? "", amenities: p.amenities,
    plan: p.payment_plan, video_url: p.video_url ?? "", tour_url: p.tour_url ?? "",
  };
}

const int = (v: string) => (v.trim() ? Math.max(1, Math.round(Number(v))) : null);

/** Everything a developer edits on one project, in the order buyers read it, with publish and delete at the end. */
export function ProjectEditor({ id, onClose }: { id: string; onClose(): void }) {
  const t = useTranslations("projects");
  const tm = useTranslations("projects.manage");
  const locale = useLocale();
  const qc = useQueryClient();
  const key = ["business-project", id];
  const q = useQuery({ queryKey: key, queryFn: () => api<MyProject>(`/v1/business/projects/${id}`) });
  const [form, setForm] = useState<Form | null>(null);
  const [photos, setPhotos] = useState<UploadedPhoto[]>([]);
  const [cover, setCover] = useState<string | null>(null);
  const [location, setLocation] = useState<{ id: string; name: string; lat?: number | null; lng?: number | null } | null>(null);
  const [locQuery, setLocQuery] = useState("");
  const [pin, setPin] = useState<PinValue>({ point: null, precision: "exact", street: "", building: "" });
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  // Load the server's copy into the form once (and again after a publish or a units change replaces it).
  const p = q.data;
  useEffect(() => {
    if (!p) return;
    setForm(toForm(p));
    setPhotos(p.photo_ids.map((pid) => ({ assetId: pid, previewUrl: p.photos[pid]?.thumb ?? p.photos[pid]?.card ?? "", status: "done" })));
    setCover(p.cover_media_id);
    setLocation(p.location ? { id: p.location.id, name: pick(p.location.name_i18n, locale) } : null);
    const lat = p.lat != null ? Number(p.lat) : null, lng = p.lng != null ? Number(p.lng) : null;
    setPin({ point: lat != null && lng != null ? { lat, lng } : null, precision: "exact", street: p.address ?? "", building: "" });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only when a new copy arrives from the server
  }, [p?.updated_at, p?.id]);

  const places = useQuery({
    queryKey: ["loc", locQuery],
    queryFn: () => api<Location[]>("/v1/geo/locations", { query: { q: locQuery, limit: 8 }, locale }),
    enabled: locQuery.length >= 2 && !location,
  });

  function explain(err: unknown): string {
    if (!(err instanceof ApiError)) return tm("errors.network");
    const c = err.problem.code ?? "";
    if (c === "project_incomplete") {
      const missing = (err.problem.details?.missing as string[] | undefined) ?? [];
      return tm("errors.project_incomplete", { list: missing.map((m) => tm(`missing.${m}`)).join(", ") });
    }
    if (tm.has(`errors.${c}`)) return tm(`errors.${c}`, { limit: String(err.problem.details?.limit ?? "") });
    return err.problem.title;
  }

  async function call<T>(name: string, fn: () => Promise<T>): Promise<T | null> {
    setBusy(name);
    setError(null);
    setSaved(false);
    try {
      const out = await fn();
      if (out && typeof out === "object" && "id" in (out as object)) qc.setQueryData(key, out);
      await qc.invalidateQueries({ queryKey: ["business-projects"] });
      return out;
    } catch (err) {
      setError(explain(err));
      return null;
    } finally {
      setBusy(null);
    }
  }

  if (q.isLoading || !form || !p) return <div className="skeleton h-96" />;
  if (q.isError) return <div className="panel p-6 text-danger" role="alert">{explain(q.error)}</div>;

  const set = <K extends keyof Form>(k: K, v: Form[K]) => setForm((f) => (f ? { ...f, [k]: v } : f));
  const total = planTotal(form.plan);
  const readyPhotos = photos.filter((x) => x.status === "done").map((x) => x.assetId);
  const uploading = photos.some((x) => x.status === "uploading");

  async function save(e?: FormEvent) {
    e?.preventDefault();
    if (!form) return false;
    if (form.plan.length > 0 && total !== 100) {
      setError(tm("planMustBe100", { n: total }));
      return false;
    }
    const body = {
      name: form.name.trim(), summary: form.summary, description: form.description, stage: form.stage,
      progress: form.progress, starts_on: form.starts_on || null, handover_on: form.handover_on || null,
      floors: int(form.floors), units_total: int(form.units_total),
      address: pin.street.trim() || form.address || null, location_id: location?.id ?? null,
      lat: pin.point?.lat ?? null, lng: pin.point?.lng ?? null, amenities: form.amenities,
      payment_plan: form.plan.map((s) => ({ label: s.label.trim(), percent: s.percent, when: s.when?.trim() || null })),
      video_url: form.video_url.trim() || null, tour_url: form.tour_url.trim() || null,
      photo_ids: readyPhotos, cover_media_id: cover && readyPhotos.includes(cover) ? cover : null,
    };
    const ok = await call("save", () => api<MyProject>(`/v1/business/projects/${id}`, { method: "PATCH", body }));
    if (ok) setSaved(true);
    return Boolean(ok);
  }

  async function publish() {
    if (!(await save())) return;
    await call("publish", () => api<MyProject>(`/v1/business/projects/${id}/publish`, { method: "POST" }));
  }

  async function remove() {
    if (!window.confirm(tm("deleteConfirm", { name: p!.name }))) return;
    const ok = await call("delete", () => api(`/v1/business/projects/${id}`, { method: "DELETE" }).then(() => ({ deleted: true })));
    if (ok) onClose();
  }

  const statusTone = p.status === "published" ? "bg-trust-tint text-trust" : p.status === "hidden" ? "bg-danger-tint text-danger" : "bg-canvas text-ink-soft";

  return (
    <form onSubmit={save} className="space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <button type="button" onClick={onClose} className="btn-ghost h-10 px-3"><ArrowLeft size={16} className="rtl:rotate-180" aria-hidden /> {tm("back")}</button>
        <h2 className="me-auto min-w-0 truncate text-2xl font-bold" dir="auto">{p.name}</h2>
        <span className={`rounded-full px-3 py-1 text-sm font-semibold ${statusTone}`}>{tm(`status.${p.status}`)}</span>
        {p.status === "published" && (
          <Link href={`/projects/${p.slug}`} target="_blank" className="btn-outline h-10"><ExternalLink size={16} aria-hidden /> {tm("viewPage")}</Link>
        )}
      </div>

      {p.status === "hidden" && (
        <div className="rounded-[var(--radius-control)] bg-danger-tint px-4 py-3 text-sm" role="status">
          <p className="font-semibold text-danger">{tm("hiddenTitle")}</p>
          {p.hidden_reason && <p className="mt-1" dir="auto">{p.hidden_reason}</p>}
        </div>
      )}

      <section className="panel space-y-4 p-5">
        <h3 className="text-lg font-bold">{tm("basics")}</h3>
        <label className="block"><span className="label">{tm("name")}</span>
          <input className="field" value={form.name} onChange={(e) => set("name", e.target.value)} minLength={3} maxLength={120} required dir="auto" />
          <span className="mt-1 block text-xs text-ink-faint" dir="ltr">vendii.net/projects/{p.slug}</span>
        </label>
        <label className="block"><span className="label">{tm("summary")}</span>
          <input className="field" value={form.summary} onChange={(e) => set("summary", e.target.value)} maxLength={300} placeholder={tm("summaryHint")} dir="auto" />
        </label>
        <label className="block"><span className="label">{tm("description")}</span>
          <textarea className="field min-h-36" value={form.description} onChange={(e) => set("description", e.target.value)} maxLength={8000} dir="auto" />
        </label>
        <div>
          <span className="label">{tm("stage")}</span>
          <div className="flex flex-wrap gap-1.5">
            {PROJECT_STAGES.map((s) => (
              <button key={s} type="button" onClick={() => { set("stage", s); if (s === "completed") set("progress", 100); }}
                      className={`chip h-10 px-4 ${form.stage === s ? "chip-on" : ""}`} aria-pressed={form.stage === s}>{t(`stage.${s}`)}</button>
            ))}
          </div>
        </div>
        {form.stage !== "planned" && (
          <label className="block"><span className="label">{tm("progress", { n: form.progress })}</span>
            <input type="range" min={0} max={100} step={5} value={form.progress} onChange={(e) => set("progress", Number(e.target.value))} className="w-full accent-[var(--color-cobalt)]" />
            <span className="text-xs text-ink-faint">{tm("progressHint")}</span>
          </label>
        )}
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block"><span className="label">{tm("startsOn")}</span>
            <input type="date" className="field" value={form.starts_on} onChange={(e) => set("starts_on", e.target.value)} /></label>
          <label className="block"><span className="label">{tm("handoverOn")}</span>
            <input type="date" className="field" value={form.handover_on} onChange={(e) => set("handover_on", e.target.value)}
                   required={form.stage !== "completed" && p.status === "published"} /></label>
          <label className="block"><span className="label">{tm("floors")}</span>
            <input type="number" inputMode="numeric" min={1} max={200} className="field" value={form.floors} onChange={(e) => set("floors", e.target.value)} /></label>
          <label className="block"><span className="label">{tm("unitsTotal")}</span>
            <input type="number" inputMode="numeric" min={1} max={100000} className="field" value={form.units_total} onChange={(e) => set("units_total", e.target.value)} /></label>
        </div>
      </section>

      <section className="panel space-y-4 p-5">
        <h3 className="text-lg font-bold">{tm("where")}</h3>
        {location ? (
          <>
            <button type="button" className="chip chip-on h-11 px-4" onClick={() => { setLocation(null); setLocQuery(""); }}>{location.name} ×</button>
            <p className="text-sm text-ink-soft">{tm("pinHint")}</p>
            <LocationPicker value={pin} onChange={(v) => setPin({ ...v, precision: "exact" })}
                            center={pin.point ?? (location.lat != null && location.lng != null ? { lat: location.lat, lng: location.lng } : null)} />
          </>
        ) : (
          <>
            <input className="field" value={locQuery} onChange={(e) => setLocQuery(e.target.value)} placeholder={tm("whereSearch")} />
            <ul className="divide-y divide-line">
              {(places.data ?? []).map((x) => (
                <li key={x.id}>
                  <button type="button" className="w-full py-2.5 text-start hover:text-brand" onClick={() => setLocation(x)}>
                    {x.name} <span className="text-sm text-ink-faint">{x.path.split(".").slice(1, -1).join(" · ")}</span>
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>

      <section className="panel space-y-3 p-5">
        <h3 className="text-lg font-bold">{tm("photos")}</h3>
        <p className="text-sm text-ink-soft">{tm("photosHint")}</p>
        <PhotoUploader photos={photos} onChange={setPhotos} cover={cover} onCover={setCover} fixedLimit={PHOTO_LIMIT} />
      </section>

      <PlanEditor plan={form.plan} onChange={(v) => set("plan", v)} />

      <section className="panel space-y-3 p-5">
        <h3 className="text-lg font-bold">{t("amenities")}</h3>
        <div className="flex flex-wrap gap-1.5">
          {AMENITIES.map((a) => {
            const on = form.amenities.includes(a);
            return (
              <button key={a} type="button" aria-pressed={on} className={`chip h-10 px-3.5 ${on ? "chip-on" : ""}`}
                      onClick={() => set("amenities", on ? form.amenities.filter((x) => x !== a) : [...form.amenities, a])}>
                {t(`amenity.${a}`)}
              </button>
            );
          })}
        </div>
      </section>

      <section className="panel space-y-4 p-5">
        <h3 className="text-lg font-bold">{tm("media")}</h3>
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block"><span className="label">{tm("videoUrl")}</span>
            <input className="field" inputMode="url" dir="ltr" value={form.video_url} onChange={(e) => set("video_url", e.target.value)} placeholder="https://www.youtube.com/watch?v=…" /></label>
          <label className="block"><span className="label">{tm("tourUrl")}</span>
            <input className="field" inputMode="url" dir="ltr" value={form.tour_url} onChange={(e) => set("tour_url", e.target.value)} placeholder="https://my.matterport.com/show/?m=…" /></label>
        </div>
      </section>

      <div className="sticky bottom-3 z-10 flex flex-wrap items-center gap-3 rounded-[var(--radius-card)] border border-line bg-surface/95 p-3 shadow-lg backdrop-blur">
        {error ? <p className="me-auto text-sm text-danger" role="alert">{error}</p>
          : saved ? <p className="me-auto inline-flex items-center gap-1.5 text-sm text-trust" role="status"><CheckCircle2 size={16} aria-hidden /> {tm("saved")}</p>
          : p.status !== "published" && p.missing.length > 0
            ? <p className="me-auto text-sm text-ink-soft">{tm("stillNeeds", { list: p.missing.map((m) => tm(`missing.${m}`)).join(", ") })}</p>
            : <span className="me-auto" />}
        <button type="submit" className="btn-outline h-11" disabled={busy !== null || uploading}>
          {busy === "save" ? <Loader2 size={16} className="animate-spin" aria-hidden /> : null} {tm("save")}
        </button>
        {p.status === "published" ? (
          <button type="button" className="btn-outline h-11" disabled={busy !== null}
                  onClick={() => void call("unpublish", () => api<MyProject>(`/v1/business/projects/${id}/unpublish`, { method: "POST" }))}>
            <EyeOff size={16} aria-hidden /> {tm("unpublish")}
          </button>
        ) : p.status === "draft" ? (
          <button type="button" className="btn-primary h-11" disabled={busy !== null || uploading} onClick={() => void publish()}>
            {busy === "publish" ? <Loader2 size={16} className="animate-spin" aria-hidden /> : <Rocket size={16} aria-hidden />} {tm("publish")}
          </button>
        ) : null}
      </div>

      <UnitsEditor project={p} onSaved={(out) => qc.setQueryData(key, out)} explain={explain} />
      <UpdatesEditor project={p} onSaved={(out) => qc.setQueryData(key, out)} explain={explain} />

      {p.status !== "hidden" && (
        <div className="flex justify-end">
          <button type="button" className="btn-ghost h-10 text-danger" disabled={busy !== null} onClick={() => void remove()}>
            <Trash2 size={16} aria-hidden /> {tm("delete")}
          </button>
        </div>
      )}
    </form>
  );
}

/** Steps that add up to 100%: label, share and when (free text, e.g. "On signing", "Q3 2027"). */
function PlanEditor({ plan, onChange }: { plan: PlanStep[]; onChange(v: PlanStep[]): void }) {
  const t = useTranslations("projects");
  const tm = useTranslations("projects.manage");
  const total = planTotal(plan);
  const edit = (i: number, patch: Partial<PlanStep>) => onChange(plan.map((s, j) => (j === i ? { ...s, ...patch } : s)));
  return (
    <section className="panel space-y-3 p-5">
      <div className="flex flex-wrap items-center gap-3">
        <h3 className="me-auto text-lg font-bold">{t("paymentPlan")}</h3>
        {plan.length > 0 && (
          <span className={`rounded-full px-3 py-1 text-sm font-semibold tabular ${total === 100 ? "bg-trust-tint text-trust" : "bg-signal-tint text-ink"}`}>
            {tm("planTotal", { n: total })}
          </span>
        )}
      </div>
      <p className="text-sm text-ink-soft">{tm("planHint")}</p>
      <ol className="space-y-2">
        {plan.map((s, i) => (
          <li key={i} className="grid grid-cols-[5rem_minmax(0,1fr)] gap-2 sm:grid-cols-[5rem_minmax(0,1fr)_12rem_auto]">
            <label className="relative"><span className="sr-only">{tm("planPercent")}</span>
              <input type="number" min={1} max={100} inputMode="numeric" className="field pe-7 tabular" value={Number.isFinite(s.percent) ? s.percent : ""}
                     onChange={(e) => edit(i, { percent: Math.round(Number(e.target.value)) })} required />
              <span className="pointer-events-none absolute end-3 top-1/2 -translate-y-1/2 text-ink-soft">%</span>
            </label>
            <label><span className="sr-only">{tm("planLabel")}</span>
              <input className="field" maxLength={60} value={s.label} placeholder={tm("planLabelHint")} onChange={(e) => edit(i, { label: e.target.value })} required dir="auto" /></label>
            <label><span className="sr-only">{tm("planWhen")}</span>
              <input className="field" maxLength={60} value={s.when ?? ""} placeholder={tm("planWhenHint")} onChange={(e) => edit(i, { when: e.target.value })} dir="auto" /></label>
            <button type="button" className="btn-ghost h-11 w-11 p-0" aria-label={tm("planRemove")} onClick={() => onChange(plan.filter((_, j) => j !== i))}><X size={16} /></button>
          </li>
        ))}
      </ol>
      {plan.length < 12 && (
        <button type="button" className="btn-outline h-10" onClick={() => onChange([...plan, { label: "", percent: Math.max(1, 100 - total), when: "" }])}>
          <Plus size={16} aria-hidden /> {tm("planAdd")}
        </button>
      )}
    </section>
  );
}

/** Which of the account's own property listings are units of this project. */
function UnitsEditor({ project, onSaved, explain }: { project: MyProject; onSaved(p: MyProject): void; explain(e: unknown): string }) {
  const tm = useTranslations("projects.manage");
  const locale = useLocale();
  const qc = useQueryClient();
  const all = useQuery({ queryKey: ["project-candidates"], queryFn: () => api<{ items: UnitCandidate[] }>("/v1/business/projects/candidates") });
  const current = useMemo(() => new Set(project.units.map((u) => u.id)), [project.units]);
  const [picked, setPicked] = useState<Set<string>>(current);
  const [filter, setFilter] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => setPicked(new Set(current)), [current]);

  const items = (all.data?.items ?? []).filter((u) => !u.project_id || u.project_id === project.id)
    .filter((u) => !filter.trim() || `${u.title} ${u.public_code}`.toLowerCase().includes(filter.trim().toLowerCase()));
  const otherProject = (all.data?.items ?? []).filter((u) => u.project_id && u.project_id !== project.id).length;
  const changed = picked.size !== current.size || [...picked].some((x) => !current.has(x));

  async function save() {
    setBusy(true);
    setError(null);
    try {
      onSaved(await api<MyProject>(`/v1/business/projects/${project.id}/units`, { method: "PUT", body: { listing_ids: [...picked] } }));
      await qc.invalidateQueries({ queryKey: ["project-candidates"] });
      await qc.invalidateQueries({ queryKey: ["business-projects"] });
    } catch (e) {
      setError(explain(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel space-y-3 p-5">
      <div className="flex flex-wrap items-center gap-3">
        <h3 className="me-auto text-lg font-bold">{tm("units", { n: current.size })}</h3>
        <Link href="/sell" className="btn-outline h-10"><Plus size={16} aria-hidden /> {tm("newUnit")}</Link>
      </div>
      <p className="text-sm text-ink-soft">{tm("unitsHint")}</p>
      {all.isLoading ? <div className="skeleton h-40" /> : (all.data?.items.length ?? 0) === 0 ? (
        <p className="rounded-[var(--radius-control)] bg-canvas p-4 text-sm text-ink-soft">{tm("noCandidates")}</p>
      ) : (
        <>
          <input className="field" value={filter} onChange={(e) => setFilter(e.target.value)} placeholder={tm("unitsFilter")} />
          <ul className="max-h-96 divide-y divide-line overflow-y-auto rounded-[var(--radius-control)] border border-line">
            {items.map((u) => (
              <li key={u.id}>
                <label className="flex cursor-pointer items-center gap-3 px-3 py-2.5 hover:bg-ink/5">
                  <input type="checkbox" className="h-4 w-4 accent-[var(--color-cobalt)]" checked={picked.has(u.id)}
                         onChange={(e) => setPicked((s) => { const n = new Set(s); if (e.target.checked) n.add(u.id); else n.delete(u.id); return n; })} />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-medium" dir="auto">{u.title}</span>
                    <span className="block text-xs text-ink-faint">{u.public_code} · {tm(`listingStatus.${u.status}`)}</span>
                  </span>
                  {u.price_amount != null && u.price_currency && (
                    <span className="text-sm font-semibold tabular">{formatMoney({ amount: u.price_amount, currency: u.price_currency }, locale)}</span>
                  )}
                </label>
              </li>
            ))}
          </ul>
          {otherProject > 0 && <p className="text-xs text-ink-faint">{tm("inOtherProjects", { n: otherProject })}</p>}
        </>
      )}
      {error && <p className="text-sm text-danger" role="alert">{error}</p>}
      {changed && (
        <button type="button" className="btn-primary h-10" disabled={busy} onClick={() => void save()}>
          {busy ? <Loader2 size={16} className="animate-spin" aria-hidden /> : <Building2 size={16} aria-hidden />} {tm("saveUnits", { n: picked.size })}
        </button>
      )}
    </section>
  );
}

/** Construction updates: what happened, when, with photos; the newest one with a figure sets the progress. */
function UpdatesEditor({ project, onSaved, explain }: { project: MyProject; onSaved(p: MyProject): void; explain(e: unknown): string }) {
  const tm = useTranslations("projects.manage");
  const today = new Date().toISOString().slice(0, 10);
  const empty = { happened_on: today, title: "", body: "", progress: "" };
  const [form, setForm] = useState(empty);
  const [photos, setPhotos] = useState<UploadedPhoto[]>([]);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function add() {
    setBusy("add");
    setError(null);
    try {
      onSaved(await api<MyProject>(`/v1/business/projects/${project.id}/updates`, {
        method: "POST",
        body: {
          happened_on: form.happened_on, title: form.title.trim(), body: form.body.trim() || null,
          progress: form.progress === "" ? null : Math.max(0, Math.min(100, Math.round(Number(form.progress)))),
          photo_ids: photos.filter((x) => x.status === "done").map((x) => x.assetId),
        },
      }));
      setForm(empty);
      setPhotos([]);
      setOpen(false);
    } catch (err) {
      setError(explain(err));
    } finally {
      setBusy(null);
    }
  }

  async function remove(uid: string) {
    if (!window.confirm(tm("updateDeleteConfirm"))) return;
    setBusy(uid);
    try {
      onSaved(await api<MyProject>(`/v1/business/projects/${project.id}/updates/${uid}`, { method: "DELETE" }));
    } catch (err) {
      setError(explain(err));
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="panel space-y-3 p-5">
      <div className="flex flex-wrap items-center gap-3">
        <h3 className="me-auto text-lg font-bold">{tm("updates")}</h3>
        {!open && <button type="button" className="btn-outline h-10" onClick={() => setOpen(true)}><Hammer size={16} aria-hidden /> {tm("addUpdate")}</button>}
      </div>
      <p className="text-sm text-ink-soft">{tm("updatesHint")}</p>
      {open && (
        // A form inside the editor's form would nest, so this block sends with its own button.
        <div className="space-y-3 rounded-[var(--radius-control)] border border-line p-4">
          <div className="grid gap-3 sm:grid-cols-[12rem_minmax(0,1fr)_8rem]">
            <label><span className="label">{tm("updateDate")}</span>
              <input type="date" className="field" max={today} value={form.happened_on} onChange={(e) => setForm({ ...form, happened_on: e.target.value })} required /></label>
            <label><span className="label">{tm("updateTitle")}</span>
              <input className="field" minLength={3} maxLength={120} value={form.title} placeholder={tm("updateTitleHint")} onChange={(e) => setForm({ ...form, title: e.target.value })} dir="auto" /></label>
            <label><span className="label">{tm("updateProgress")}</span>
              <input type="number" min={0} max={100} className="field tabular" value={form.progress} onChange={(e) => setForm({ ...form, progress: e.target.value })} /></label>
          </div>
          <label className="block"><span className="label">{tm("updateBody")}</span>
            <textarea className="field min-h-24" maxLength={2000} value={form.body} onChange={(e) => setForm({ ...form, body: e.target.value })} dir="auto" /></label>
          <PhotoUploader photos={photos} onChange={setPhotos} cover={null} fixedLimit={UPDATE_PHOTOS} />
          {error && <p className="text-sm text-danger" role="alert">{error}</p>}
          <div className="flex gap-2">
            <button type="button" className="btn-primary h-10" disabled={busy !== null || form.title.trim().length < 3 || photos.some((x) => x.status === "uploading")}
                    onClick={() => void add()}>
              {busy === "add" && <Loader2 size={16} className="animate-spin" aria-hidden />} {tm("postUpdate")}
            </button>
            <button type="button" className="btn-ghost h-10" onClick={() => { setOpen(false); setForm(empty); setPhotos([]); setError(null); }}>{tm("cancel")}</button>
          </div>
        </div>
      )}
      {project.updates.length > 0 && (
        <ol className="divide-y divide-line">
          {project.updates.map((u) => (
            <li key={u.id} className="flex items-start gap-3 py-3">
              <span className="min-w-0 flex-1">
                <span className="block text-sm text-ink-soft"><time dateTime={u.happened_on}>{u.happened_on}</time>{u.progress != null && ` · ${u.progress}%`}</span>
                <span className="block font-semibold" dir="auto">{u.title}</span>
                {u.photos.length > 0 && <span className="block text-xs text-ink-faint">{tm("updatePhotos", { n: u.photos.length })}</span>}
              </span>
              <button type="button" className="btn-ghost h-9 w-9 p-0 text-danger" aria-label={tm("updateDelete")} disabled={busy !== null}
                      onClick={() => void remove(u.id)}>{busy === u.id ? <Loader2 size={14} className="animate-spin" /> : <Trash2 size={14} />}</button>
            </li>
          ))}
        </ol>
      )}
      {!open && error && <p className="text-sm text-danger" role="alert">{error}</p>}
    </section>
  );
}
