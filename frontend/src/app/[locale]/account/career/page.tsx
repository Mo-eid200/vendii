"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, FileText, Loader2, MapPin, Plane, Sparkles, Trash2, Upload, X } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Floating } from "@/components/Floating";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import {
  CAREER_KEY, EMPLOYMENT_TYPES, mergeProfile, splitList, WORK_MODES,
  type CareerInput, type CareerProfile, type CvProfile, type EmploymentType, type WorkMode,
} from "@/lib/career";
import { uploadMedia } from "@/lib/media";
import type { Location } from "@/lib/types";

const MAX_PLACES = 5;
const MAX_ROLES = 5;

/**
 * The private career profile: the CV read by the AI and checked by the person, and what they are looking for.
 * It powers "Jobs for you", the fit shown on every job, and fills the form when they apply.
 */
export default function CareerPage() {
  const t = useTranslations("career");
  const ta = useTranslations("apply");
  const locale = useLocale();
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: [...CAREER_KEY, locale],
    queryFn: () => api<{ career: CareerProfile | null }>("/v1/me/career", { locale }).then((r) => r.career),
  });

  const [loaded, setLoaded] = useState(false);
  const [p, setP] = useState<CvProfile>({});
  const [skills, setSkills] = useState("");
  const [languages, setLanguages] = useState("");
  const [cvAsset, setCvAsset] = useState<string | null>(null);
  const [cvName, setCvName] = useState<string | null>(null);
  const [roles, setRoles] = useState("");
  const [places, setPlaces] = useState<{ id: string; name: string }[]>([]);
  const [placeQuery, setPlaceQuery] = useState("");
  const [placesHidden, setPlacesHidden] = useState(false);
  const placeInput = useRef<HTMLInputElement>(null);
  const [modes, setModes] = useState<WorkMode[]>([]);
  const [types, setTypes] = useState<EmploymentType[]>([]);
  const [needsVisa, setNeedsVisa] = useState(false);
  const [reading, setReading] = useState(false);
  const [filled, setFilled] = useState(false);
  const [busy, setBusy] = useState<"save" | "delete" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  // Fill the form once from what is saved.
  useEffect(() => {
    if (loaded || q.isPending || q.isError) return;
    const c = q.data;
    if (c) {
      setP(c.profile);
      setSkills((c.profile.skills ?? []).join(", "));
      setLanguages(languageText(c.profile.languages));
      setCvAsset(c.cv_asset_id);
      setCvName(c.cv_name);
      setRoles(c.target_roles.join(", "));
      setPlaces(c.locations);
      setModes(c.work_modes);
      setTypes(c.employment_types);
      setNeedsVisa(c.needs_visa);
    }
    setLoaded(true);
  }, [loaded, q.isPending, q.isError, q.data]);

  const found = useQuery({
    queryKey: ["loc", placeQuery, locale],
    queryFn: () => api<Location[]>("/v1/geo/locations", { query: { q: placeQuery, limit: 8 }, locale }),
    enabled: placeQuery.trim().length >= 2 && places.length < MAX_PLACES,
  });

  async function onCv(file: File | undefined) {
    if (!file) return;
    if (file.size > 10 * 1024 * 1024) return setError(ta("cvTooLarge"));
    setError(null);
    setSaved(false);
    setReading(true);
    setCvName(file.name);
    try {
      const mime = file.type || (file.name.endsWith(".docx") ? "application/vnd.openxmlformats-officedocument.wordprocessingml.document" : "application/pdf");
      const up = await uploadMedia(file, "document", mime, api);
      setCvAsset(up.asset_id);
      const out = await api<{ profile: CvProfile; source: "ai" | "rules"; readable: boolean }>("/v1/jobs/cv/parse", { method: "POST", body: { asset_id: up.asset_id } });
      const typed = { ...p, skills: splitList(skills), languages: parseLanguages(languages, p.languages) };
      const merged = mergeProfile(out.profile, typed);
      setP(merged);
      setSkills((merged.skills ?? []).join(", "));
      setLanguages(languageText(merged.languages));
      setFilled(out.readable);
      if (!out.readable) setError(ta("cvUnreadable"));
    } catch {
      setError(ta("cvFailed"));
    } finally {
      setReading(false);
    }
  }

  function toggle<T>(list: T[], v: T): T[] {
    return list.includes(v) ? list.filter((x) => x !== v) : [...list, v];
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSaved(false);
    const targetRoles = splitList(roles);
    if (targetRoles.length > MAX_ROLES) return setError(t("tooManyRoles", { n: MAX_ROLES }));
    const body: CareerInput = {
      profile: { ...p, skills: splitList(skills), languages: parseLanguages(languages, p.languages) },
      cv_asset_id: cvAsset, cv_name: cvAsset ? cvName : null, target_roles: targetRoles,
      location_ids: places.map((x) => x.id), work_modes: modes, employment_types: types, needs_visa: needsVisa,
    };
    setBusy("save");
    try {
      const out = await api<{ career: CareerProfile }>("/v1/me/career", { method: "PUT", body, locale });
      qc.setQueryData([...CAREER_KEY, locale], out.career);
      await qc.invalidateQueries({ queryKey: ["jobs-for-you"] });
      await qc.invalidateQueries({ queryKey: ["job-match"] });
      setSaved(true);
    } catch (err) {
      setError(explain(err));
    } finally {
      setBusy(null);
    }
  }

  async function remove() {
    if (!window.confirm(t("deleteConfirm"))) return;
    setBusy("delete");
    setError(null);
    try {
      await api("/v1/me/career", { method: "DELETE" });
      qc.setQueryData([...CAREER_KEY, locale], null);
      await qc.invalidateQueries({ queryKey: ["jobs-for-you"] });
      await qc.invalidateQueries({ queryKey: ["job-match"] });
      setP({}); setSkills(""); setLanguages(""); setCvAsset(null); setCvName(null); setRoles("");
      setPlaces([]); setModes([]); setTypes([]); setNeedsVisa(false); setFilled(false); setSaved(false);
    } catch (err) {
      setError(explain(err));
    } finally {
      setBusy(null);
    }
  }

  function explain(err: unknown): string {
    if (!(err instanceof ApiError)) return t("failed");
    const code = err.problem.code ?? "";
    if (code === "bad_cv") return t("badCv");
    if (code === "bad_location") return t("badPlace");
    if (code === "no_personal_account") return t("noPersonalAccount");
    return err.problem.title;
  }

  const field = (key: keyof CvProfile, label: string, opts: { type?: string; dir?: "ltr" } = {}) => (
    <label className="block">
      <span className="label">{label}</span>
      <input className="field" type={opts.type ?? "text"} dir={opts.dir} min={opts.type === "number" ? 0 : undefined}
             value={(p[key] as string | number | undefined) ?? ""}
             onChange={(e) => setP({ ...p, [key]: key === "years_experience" ? (e.target.value ? Math.max(0, Math.round(Number(e.target.value))) : undefined) : e.target.value })} />
    </label>
  );

  if (q.isPending) {
    return <div className="space-y-4" aria-busy="true">{[0, 1, 2].map((i) => <div key={i} className="panel h-32 animate-pulse" />)}</div>;
  }
  if (q.isError) {
    const code = q.error instanceof ApiError ? q.error.problem.code : null;
    return <p className="panel p-6 text-ink-soft">{code === "no_personal_account" ? t("noPersonalAccount") : t("loadFailed")}</p>;
  }

  return (
    <form onSubmit={save} className="space-y-6">
      <div className="flex flex-wrap items-end gap-3">
        <div className="me-auto">
          <h1 className="text-[30px] font-bold">{t("title")}</h1>
          <p className="max-w-2xl text-ink-soft">{t("intro")}</p>
        </div>
        {q.data && <Link href="/account/jobs" className="btn-outline"><Sparkles size={17} /> {t("seeJobs")}</Link>}
      </div>

      <Card title={t("cvTitle")} hint={t("cvHint")}>
        {cvName ? (
          <div className="flex items-center gap-3 rounded-[var(--radius-control)] bg-canvas p-3 text-sm">
            {reading ? <Loader2 size={18} className="animate-spin text-cobalt" /> : <FileText size={18} className="text-cobalt" />}
            <span className="min-w-0 flex-1 truncate" dir="auto">{cvName}</span>
            {reading ? <span className="text-ink-soft">{ta("reading")}</span>
              : filled && <span className="inline-flex items-center gap-1 font-semibold text-trust"><Sparkles size={14} /> {t("filled")}</span>}
            {!reading && (
              <>
                <label className="btn-ghost h-8 cursor-pointer px-3 text-sm">
                  {t("replaceCv")}
                  <input type="file" className="sr-only" accept={CV_ACCEPT} onChange={(e) => { void onCv(e.target.files?.[0]); e.target.value = ""; }} />
                </label>
                <button type="button" className="btn-ghost h-8 w-8 p-0" aria-label={ta("removeCv")}
                        onClick={() => { setCvAsset(null); setCvName(null); setFilled(false); }}>
                  <X size={15} />
                </button>
              </>
            )}
          </div>
        ) : (
          <label className="flex cursor-pointer flex-col items-center gap-2 rounded-[var(--radius-card)] border-2 border-dashed border-line-strong p-6 text-center hover:border-cobalt">
            <Upload size={22} className="text-cobalt" />
            <span className="font-semibold">{ta("uploadCv")}</span>
            <span className="text-sm text-ink-soft">{t("uploadHint")}</span>
            <input type="file" className="sr-only" accept={CV_ACCEPT} onChange={(e) => { void onCv(e.target.files?.[0]); e.target.value = ""; }} />
          </label>
        )}
      </Card>

      <Card title={t("aboutTitle")} hint={t("aboutHint")}>
        <div className="grid gap-3 sm:grid-cols-2">
          {field("full_name", ta("fullName"))}
          {field("headline", ta("headline"))}
          {field("email", ta("email"), { type: "email", dir: "ltr" })}
          {field("phone", ta("phone"), { type: "tel", dir: "ltr" })}
          {field("location", ta("location"))}
          {field("years_experience", ta("years"), { type: "number" })}
          <label className="block sm:col-span-2">
            <span className="label">{ta("skills")}</span>
            <input className="field" value={skills} onChange={(e) => setSkills(e.target.value)} placeholder={ta("skillsPlaceholder")} dir="auto" />
          </label>
          <label className="block sm:col-span-2">
            <span className="label">{t("languages")}</span>
            <input className="field" value={languages} onChange={(e) => setLanguages(e.target.value)} placeholder={t("languagesPlaceholder")} dir="auto" />
          </label>
          <label className="block sm:col-span-2">
            <span className="label">{t("summary")}</span>
            <textarea className="field h-28 py-3" value={p.summary ?? ""} maxLength={2000} dir="auto"
                      onChange={(e) => setP({ ...p, summary: e.target.value })} />
          </label>
        </div>
        {(p.experience?.length || p.education?.length) ? (
          <div className="mt-3 space-y-2 rounded-[var(--radius-control)] bg-canvas p-3 text-sm">
            <p className="text-xs font-semibold uppercase tracking-wide text-ink-faint">{t("fromCv")}</p>
            {p.experience?.slice(0, 6).map((x, i) => (
              <p key={`x${i}`} dir="auto"><b>{x.title}</b>{x.company && ` · ${x.company}`} <span className="text-ink-faint">{[x.from, x.to].filter(Boolean).join(" – ")}</span></p>
            ))}
            {p.education?.slice(0, 4).map((x, i) => <p key={`e${i}`} className="text-ink-soft" dir="auto">{[x.degree, x.school, x.year].filter(Boolean).join(" · ")}</p>)}
          </div>
        ) : null}
      </Card>

      <Card title={t("wantTitle")} hint={t("wantHint")}>
        <div className="space-y-5">
          <label className="block">
            <span className="label">{t("roles")}</span>
            <input className="field" value={roles} onChange={(e) => setRoles(e.target.value)} placeholder={t("rolesPlaceholder")} dir="auto" />
            <span className="mt-1 block text-xs text-ink-faint">{t("rolesHint", { n: MAX_ROLES })}</span>
          </label>

          <div>
            <span className="label">{t("places")}</span>
            {places.length > 0 && (
              <div className="mb-2 flex flex-wrap gap-2">
                {places.map((pl) => (
                  <button key={pl.id} type="button" className="chip chip-on h-10 px-4" aria-label={t("removePlace", { name: pl.name })}
                          onClick={() => setPlaces(places.filter((x) => x.id !== pl.id))}>
                    <MapPin size={14} /> <span dir="auto">{pl.name}</span> ×
                  </button>
                ))}
              </div>
            )}
            {places.length < MAX_PLACES && (
              <div className="relative">
                <input ref={placeInput} className="field" value={placeQuery} onChange={(e) => { setPlaceQuery(e.target.value); setPlacesHidden(false); }} placeholder={t("placesPlaceholder")}
                       aria-autocomplete="list" dir="auto" />
                <Floating anchor={placeInput} open={!placesHidden && (found.data?.length ?? 0) > 0 && placeQuery.trim().length >= 2}
                          onDismiss={() => setPlacesHidden(true)} matchWidth maxHeight={256}>
                  <ul className="overflow-y-auto p-1" role="listbox">
                    {(found.data ?? []).filter((l) => !places.some((x) => x.id === l.id)).map((l) => (
                      <li key={l.id}>
                        <button type="button" role="option" aria-selected={false}
                                className="w-full rounded-[var(--radius-control)] px-3 py-2 text-start text-sm hover:bg-canvas"
                                onClick={() => { setPlaces([...places, { id: l.id, name: l.name }]); setPlaceQuery(""); }}>
                          <span dir="auto">{l.name}</span> <span className="text-xs text-ink-faint">{l.level}</span>
                        </button>
                      </li>
                    ))}
                  </ul>
                </Floating>
              </div>
            )}
            <span className="mt-1 block text-xs text-ink-faint">{t("placesHint")}</span>
          </div>

          <fieldset>
            <legend className="label">{t("workModes")}</legend>
            <div className="flex flex-wrap gap-2">
              {WORK_MODES.map((m) => (
                <button key={m} type="button" aria-pressed={modes.includes(m)} onClick={() => setModes(toggle(modes, m))}
                        className={`chip h-10 px-4 ${modes.includes(m) ? "chip-on" : ""}`}>{t(`mode.${m}`)}</button>
              ))}
            </div>
          </fieldset>

          <fieldset>
            <legend className="label">{t("types")}</legend>
            <div className="flex flex-wrap gap-2">
              {EMPLOYMENT_TYPES.map((x) => (
                <button key={x} type="button" aria-pressed={types.includes(x)} onClick={() => setTypes(toggle(types, x))}
                        className={`chip h-10 px-4 ${types.includes(x) ? "chip-on" : ""}`}>{t(`type.${x}`)}</button>
              ))}
            </div>
          </fieldset>

          <label className="flex items-start gap-3 rounded-[var(--radius-control)] bg-canvas p-3">
            <input type="checkbox" className="mt-1 accent-[var(--cobalt)]" checked={needsVisa} onChange={(e) => setNeedsVisa(e.target.checked)} />
            <span>
              <b className="inline-flex items-center gap-1.5"><Plane size={15} className="text-cobalt" /> {t("needsVisa")}</b>
              <span className="block text-sm text-ink-soft">{t("needsVisaHint")}</span>
            </span>
          </label>
        </div>
      </Card>

      <div className="panel sticky bottom-4 z-10 flex flex-wrap items-center gap-3 p-4 shadow-[var(--shadow-float)]">
        {error ? <p className="me-auto text-sm text-danger" role="alert">{error}</p>
          : saved ? <p className="me-auto inline-flex items-center gap-1.5 text-sm font-semibold text-trust" role="status"><CheckCircle2 size={16} /> {t("saved")}</p>
            : <p className="me-auto text-sm text-ink-soft">{t("private")}</p>}
        {q.data && (
          <button type="button" className="btn-ghost text-danger" disabled={busy !== null} onClick={() => void remove()}>
            {busy === "delete" ? <Loader2 size={16} className="animate-spin" /> : <Trash2 size={16} />} {t("delete")}
          </button>
        )}
        {saved && <Link href="/account/jobs" className="btn-outline"><Sparkles size={16} /> {t("seeJobs")}</Link>}
        <button type="submit" className="btn-primary" disabled={busy !== null || reading}>
          {busy === "save" ? <Loader2 size={17} className="animate-spin" /> : <CheckCircle2 size={17} />} {t("save")}
        </button>
      </div>
    </form>
  );
}

const CV_ACCEPT = ".pdf,.docx,.txt,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain";

function languageText(langs: CvProfile["languages"]): string {
  return (langs ?? []).map((l) => l.language).filter(Boolean).join(", ");
}

/** The typed language names, keeping each one's level from the CV when the name is unchanged. */
function parseLanguages(text: string, before: CvProfile["languages"]): CvProfile["languages"] {
  const levels = new Map((before ?? []).map((l) => [l.language.toLowerCase(), l.level]));
  return splitList(text, 8).map((language) => ({ language, level: levels.get(language.toLowerCase()) ?? "" }));
}

function Card({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
  return (
    <section className="panel space-y-4 p-5 sm:p-6">
      <div>
        <h2 className="text-lg font-bold">{title}</h2>
        {hint && <p className="text-sm text-ink-soft">{hint}</p>}
      </div>
      {children}
    </section>
  );
}
