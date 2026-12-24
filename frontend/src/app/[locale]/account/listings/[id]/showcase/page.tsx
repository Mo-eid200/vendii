"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowLeft, ArrowUp, Box, CalendarClock, ImagePlus, LayoutPanelTop, Loader2, Minus, PlayCircle, Plus, Trash2 } from "lucide-react";
import { useParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { uploadImage } from "@/lib/media";
import type { Listing, Showcase } from "@/lib/types";

interface Plan { asset_id: string; label: string; thumb: string | null }
interface Range { start: string; end: string }
interface Hours { timezone: string; custom: boolean; slot_minutes: number; hours: { weekday: number; start: string; end: string }[] }

const MAX_PLANS = 10;
const LINK_FIELDS = new Set(["video_url", "tour_url"]);

/**
 * The property's extras and viewing hours, for the owner or the broker managing it: a video link, a 3D tour link,
 * up to ten floor plans, whether buyers can book viewings (and video viewings), and the weekly hours they can pick.
 */
export default function ShowcaseEditor() {
  const { id } = useParams<{ id: string }>();
  const t = useTranslations("showcaseEdit");
  const listing = useQuery({ queryKey: ["listing-edit", id], queryFn: () => api<Listing>(`/v1/listings/${id}`) });
  const hours = useQuery({ queryKey: ["viewing-hours", id], queryFn: () => api<Hours>(`/v1/listings/${id}/viewing-hours`), retry: false });

  if (listing.isLoading) return <div className="space-y-3"><div className="skeleton h-16" /><div className="skeleton h-64" /></div>;
  const l = listing.data;
  if (!l || (l.sector_key !== "real_estate" && l.sector_key !== "vehicles")) return <p className="panel p-6 text-ink-soft">{t("notFound")}</p>;
  const vehicle = l.sector_key === "vehicles";

  return (
    <div className="space-y-6">
      <Link href="/account/listings" className="inline-flex items-center gap-1.5 text-sm text-ink-soft hover:text-ink">
        <ArrowLeft size={15} className="rtl:rotate-180" /> {t("back")}
      </Link>
      <div className="flex items-start gap-3">
        <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-cobalt text-on-cobalt"><Box size={22} /></span>
        <div className="min-w-0">
          <h1 className="text-[28px] font-bold leading-tight">{t("title")}</h1>
          <p className="truncate text-ink-soft" dir="auto">{l.title}</p>
        </div>
      </div>
      <ShowcaseForm listingId={id} initial={l.showcase ?? null} vehicle={vehicle} />
      {hours.data && <HoursForm listingId={id} initial={hours.data} />}
    </div>
  );
}

/** A vehicle has no floor plans; its tour is a 360 view of the car and its viewings are inspections or test drives. */
const CAR_KEYS = new Set(["tourHint", "viewings", "viewingsHint", "virtualHint"]);

function ShowcaseForm({ listingId, initial, vehicle }: { listingId: string; initial: Showcase | null; vehicle: boolean }) {
  const ts = useTranslations("showcaseEdit");
  const t = (key: string, values?: Record<string, string | number>) => ts(vehicle && CAR_KEYS.has(key) ? `car.${key}` : key, values);
  const qc = useQueryClient();
  const [video, setVideo] = useState(initial?.video?.url ?? "");
  const [tour, setTour] = useState(initial?.tour?.url ?? "");
  const [enabled, setEnabled] = useState(initial?.viewings.enabled ?? true);
  const [virtual, setVirtual] = useState(initial?.viewings.virtual ?? true);
  const [plans, setPlans] = useState<Plan[]>(() => (initial?.floor_plans ?? []).map((p) => ({
    asset_id: p.asset_id, label: p.label ?? "", thumb: p.urls.card_640 ?? p.urls.thumb_320 ?? p.urls.full_1600 ?? null,
  })));
  const [uploading, setUploading] = useState(0);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [bad, setBad] = useState<Set<string>>(new Set());
  const file = useRef<HTMLInputElement>(null);

  async function add(files: FileList | null) {
    if (!files?.length) return;
    const room = MAX_PLANS - plans.length;
    const list = [...files].slice(0, room);
    if (files.length > room) setError(t("tooMany", { n: MAX_PLANS }));
    else setError(null);
    setUploading((n) => n + list.length);
    await Promise.all(list.map(async (f) => {
      try {
        if (!f.type.startsWith("image/")) throw new Error("type");
        const up = await uploadImage(f, "listing", api);
        setPlans((cur) => cur.length >= MAX_PLANS ? cur : [...cur, {
          asset_id: up.asset_id, label: "", thumb: up.urls.card_640 ?? up.urls.thumb_320 ?? URL.createObjectURL(f),
        }]);
      } catch {
        setError(t("uploadFailed"));
      } finally {
        setUploading((n) => n - 1);
      }
    }));
    if (file.current) file.current.value = "";
  }

  function move(i: number, d: number) {
    setPlans((cur) => {
      const j = i + d;
      if (j < 0 || j >= cur.length) return cur;
      const next = [...cur];
      [next[i], next[j]] = [next[j]!, next[i]!];
      return next;
    });
  }

  async function save() {
    setBusy(true);
    setError(null);
    setBad(new Set());
    setSaved(false);
    try {
      const out = await api<Showcase>(`/v1/listings/${listingId}/showcase`, {
        method: "PUT",
        body: {
          video_url: video.trim() || null, tour_url: tour.trim() || null, viewings_enabled: enabled, virtual_viewings: virtual,
          floor_plans: plans.map((p) => ({ asset_id: p.asset_id, label: p.label.trim() || null })),
        },
      });
      setVideo(out.video?.url ?? "");
      setTour(out.tour?.url ?? "");
      setSaved(true);
      await qc.invalidateQueries({ queryKey: ["listing-edit", listingId] });
    } catch (err) {
      if (err instanceof ApiError) {
        const fields = Object.keys(err.fieldErrors()).filter((f) => LINK_FIELDS.has(f));
        setBad(new Set(fields));
        const c = err.problem.code;
        setError(c === "unsupported_link" ? t("badLink") : c === "bad_media" ? t("badMedia") : c === "too_many_plans" ? t("tooMany", { n: MAX_PLANS }) : err.problem.title);
      } else {
        setError(t("failed"));
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel space-y-6 p-5 sm:p-6">
      <div className="grid gap-5 sm:grid-cols-2">
        <label className="block">
          <span className="label inline-flex items-center gap-1.5"><Box size={15} className="text-cobalt" /> {t("tour")}</span>
          <input className={`field ${bad.has("tour_url") ? "border-danger" : ""}`} type="url" inputMode="url" dir="ltr" value={tour}
                 placeholder="https://my.matterport.com/show/?m=…" onChange={(e) => { setTour(e.target.value); setSaved(false); }} />
          <span className="mt-1 block text-xs text-ink-soft">{t("tourHint")}</span>
        </label>
        <label className="block">
          <span className="label inline-flex items-center gap-1.5"><PlayCircle size={15} className="text-cobalt" /> {t("video")}</span>
          <input className={`field ${bad.has("video_url") ? "border-danger" : ""}`} type="url" inputMode="url" dir="ltr" value={video}
                 placeholder="https://www.youtube.com/watch?v=…" onChange={(e) => { setVideo(e.target.value); setSaved(false); }} />
          <span className="mt-1 block text-xs text-ink-soft">{t("videoHint")}</span>
        </label>
      </div>

      {!vehicle && <div>
        <div className="mb-2 flex items-center gap-2">
          <h2 className="inline-flex items-center gap-1.5 font-semibold"><LayoutPanelTop size={16} className="text-cobalt" /> {t("plans")}</h2>
          <span className="text-sm text-ink-soft tabular">{plans.length}/{MAX_PLANS}</span>
          <button type="button" className="chip ms-auto" disabled={plans.length >= MAX_PLANS || uploading > 0} onClick={() => file.current?.click()}>
            {uploading > 0 ? <Loader2 size={15} className="animate-spin" /> : <ImagePlus size={15} />} {t("addPlans")}
          </button>
          <input ref={file} type="file" accept="image/jpeg,image/png,image/webp" multiple hidden onChange={(e) => void add(e.target.files)} />
        </div>
        {plans.length === 0 && uploading === 0 && <p className="text-sm text-ink-soft">{t("plansHint")}</p>}
        <ul className="space-y-2">
          {plans.map((p, i) => (
            <li key={p.asset_id} className="flex items-center gap-3 rounded-[var(--radius-control)] border border-line p-2">
              <span className="h-14 w-20 shrink-0 overflow-hidden rounded bg-white">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                {p.thumb && <img src={p.thumb} alt="" className="h-full w-full object-contain" />}
              </span>
              <input className="field h-10" maxLength={60} value={p.label} placeholder={t("labelPlaceholder")} dir="auto"
                     aria-label={t("label")}
                     onChange={(e) => setPlans((cur) => cur.map((x, j) => j === i ? { ...x, label: e.target.value } : x))} />
              <div className="flex shrink-0 gap-1">
                <button type="button" className="btn-ghost h-9 w-9 p-0" disabled={i === 0} onClick={() => move(i, -1)} aria-label={t("up")}><ArrowUp size={16} /></button>
                <button type="button" className="btn-ghost h-9 w-9 p-0" disabled={i === plans.length - 1} onClick={() => move(i, 1)} aria-label={t("down")}><ArrowDown size={16} /></button>
                <button type="button" className="btn-ghost h-9 w-9 p-0 text-danger" onClick={() => setPlans((cur) => cur.filter((_, j) => j !== i))} aria-label={t("remove")}><Trash2 size={16} /></button>
              </div>
            </li>
          ))}
        </ul>
      </div>}

      <div className="space-y-3 border-t border-line pt-5">
        <label className="flex items-start gap-3">
          <input type="checkbox" className="mt-1 h-4 w-4 accent-[var(--color-cobalt)]" checked={enabled} onChange={(e) => { setEnabled(e.target.checked); setSaved(false); }} />
          <span><span className="font-semibold">{t("viewings")}</span><span className="block text-sm text-ink-soft">{t("viewingsHint")}</span></span>
        </label>
        <label className={`flex items-start gap-3 ${enabled ? "" : "opacity-50"}`}>
          <input type="checkbox" className="mt-1 h-4 w-4 accent-[var(--color-cobalt)]" disabled={!enabled} checked={virtual} onChange={(e) => { setVirtual(e.target.checked); setSaved(false); }} />
          <span><span className="font-semibold">{t("virtual")}</span><span className="block text-sm text-ink-soft">{t("virtualHint")}</span></span>
        </label>
      </div>

      {error && <p className="text-sm text-danger" role="alert">{error}</p>}
      <div className="flex items-center gap-3">
        <button className="btn-primary" disabled={busy || uploading > 0} onClick={() => void save()}>
          {busy && <Loader2 size={16} className="animate-spin" />} {t("save")}
        </button>
        {saved && <span className="text-sm text-trust" role="status">{t("saved")}</span>}
      </div>
    </section>
  );
}

function HoursForm({ listingId, initial }: { listingId: string; initial: Hours }) {
  const t = useTranslations("showcaseEdit");
  const locale = useLocale();
  const qc = useQueryClient();
  const toDays = (h: Hours) => Array.from({ length: 7 }, (_, w) => h.hours.filter((r) => r.weekday === w).map((r) => ({ start: r.start, end: r.end })));
  const [days, setDays] = useState<Range[][]>(() => toDays(initial));
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => setDays(toDays(initial)), [initial]);

  // weekday 0 is Monday; 1 Jan 2024 was a Monday.
  const names = useMemo(() => Array.from({ length: 7 }, (_, w) =>
    new Intl.DateTimeFormat(locale, { weekday: "long", timeZone: "UTC" }).format(new Date(Date.UTC(2024, 0, 1 + w)))), [locale]);
  const count = days.reduce((n, d) => n + d.length, 0);

  function edit(w: number, fn: (cur: Range[]) => Range[]) {
    setSaved(false);
    setDays((cur) => cur.map((d, i) => (i === w ? fn(d) : d)));
  }

  async function save() {
    setBusy(true);
    setError(null);
    setSaved(false);
    try {
      const out = await api<Hours>(`/v1/listings/${listingId}/viewing-hours`, {
        method: "PUT",
        body: { hours: days.flatMap((d, weekday) => d.map((r) => ({ weekday, start: r.start, end: r.end }))) },
      });
      setDays(toDays(out));
      setSaved(true);
      await qc.invalidateQueries({ queryKey: ["viewing-slots", listingId] });
    } catch (err) {
      const c = err instanceof ApiError ? err.problem.code : "";
      setError(["too_many_hours", "end_before_start", "hours_overlap"].includes(c) ? t(`hoursErrors.${c}`) : err instanceof ApiError ? err.problem.title : t("failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel space-y-4 p-5 sm:p-6">
      <div>
        <h2 className="inline-flex items-center gap-1.5 text-lg font-semibold"><CalendarClock size={18} className="text-cobalt" /> {t("hours")}</h2>
        <p className="text-sm text-ink-soft">{t("hoursHint", { minutes: initial.slot_minutes, tz: initial.timezone })}</p>
      </div>
      <ul className="divide-y divide-line">
        {days.map((ranges, w) => (
          <li key={w} className="flex flex-wrap items-start gap-3 py-3">
            <span className="w-28 shrink-0 pt-2 font-medium">{names[w]}</span>
            <div className="min-w-0 flex-1 space-y-2">
              {ranges.length === 0 && <p className="pt-2 text-sm text-ink-faint">{t("closed")}</p>}
              {ranges.map((r, i) => (
                <div key={i} className="flex items-center gap-2">
                  <input type="time" className="field h-10 w-32" step={300} value={r.start} aria-label={t("from")}
                         onChange={(e) => edit(w, (cur) => cur.map((x, j) => (j === i ? { ...x, start: e.target.value } : x)))} />
                  <span className="text-ink-soft">–</span>
                  <input type="time" className="field h-10 w-32" step={300} value={r.end} aria-label={t("to")}
                         onChange={(e) => edit(w, (cur) => cur.map((x, j) => (j === i ? { ...x, end: e.target.value } : x)))} />
                  <button type="button" className="btn-ghost h-9 w-9 p-0" aria-label={t("removeRange")}
                          onClick={() => edit(w, (cur) => cur.filter((_, j) => j !== i))}><Minus size={16} /></button>
                </div>
              ))}
            </div>
            <button type="button" className="btn-ghost h-9 w-9 p-0" disabled={count >= 21 || ranges.length >= 3} aria-label={t("addRange")}
                    onClick={() => edit(w, (cur) => [...cur, cur.length ? { start: cur[cur.length - 1]!.end, end: "19:00" } : { start: "09:00", end: "19:00" }])}>
              <Plus size={16} />
            </button>
          </li>
        ))}
      </ul>
      {count === 0 && <p className="text-sm text-ink-soft">{t("noHours")}</p>}
      {error && <p className="text-sm text-danger" role="alert">{error}</p>}
      <div className="flex items-center gap-3">
        <button className="btn-primary" disabled={busy || count === 0} onClick={() => void save()}>
          {busy && <Loader2 size={16} className="animate-spin" />} {t("saveHours")}
        </button>
        {saved && <span className="text-sm text-trust" role="status">{t("saved")}</span>}
      </div>
    </section>
  );
}
