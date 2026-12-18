"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, FileText, FileUser, Loader2, Sparkles, Upload, X } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { useRouter } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { CAREER_KEY, toInput, type CareerProfile, type CvProfile } from "@/lib/career";
import { uploadMedia } from "@/lib/media";
import type { Listing } from "@/lib/types";

type Profile = CvProfile;

/** "Applied" state for this job, so the button can say so and open the conversation. */
export function useMyApplication(listingId: string, enabled: boolean) {
  return useQuery({
    queryKey: ["my-application", listingId],
    queryFn: () => api<{ application: { id: string; status: string; conversation_id: string | null } | null }>(`/v1/listings/${listingId}/my-application`)
      .then((r) => r.application),
    enabled,
  });
}

/**
 * Applying: upload the CV and the form fills itself (name, contact, role, experience, skills,
 * languages, education), the applicant checks and completes it, answers the employer's questions,
 * adds a note, and sends. Everything lands in one conversation with the employer, CV attached.
 */
export function ApplyPanel({ listing, onClose }: { listing: Listing; onClose(): void }) {
  const t = useTranslations("apply");
  const router = useRouter();
  const [cvAsset, setCvAsset] = useState<string | null>(null);
  const [cvName, setCvName] = useState<string | null>(null);
  const [reading, setReading] = useState(false);
  const [filled, setFilled] = useState<"ai" | "rules" | null>(null);
  const [p, setP] = useState<Profile>({});
  const [skills, setSkills] = useState("");
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [note, setNote] = useState("");
  const [needsVisa, setNeedsVisa] = useState<boolean | null>(null);   // null: not said
  const [error, setError] = useState<string | null>(null);
  const [bad, setBad] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const questions = listing.screening ?? [];
  const locale = useLocale();
  const qc = useQueryClient();
  // The saved career profile fills the form, so applying is one look and one tap.
  const career = useQuery({
    queryKey: [...CAREER_KEY, locale],
    queryFn: () => api<{ career: CareerProfile | null }>("/v1/me/career", { locale }).then((r) => r.career),
    retry: false,
  });
  const [prefilled, setPrefilled] = useState(false);
  const [keep, setKeep] = useState<boolean | null>(null);   // null: not chosen yet, follows whether a profile exists
  const keepInProfile = keep ?? (career.isSuccess && !career.data);

  useEffect(() => {
    if (prefilled || !career.data) return;
    const c = career.data;
    setP((cur) => (Object.keys(cur).length ? cur : c.profile));
    setSkills((cur) => cur || (c.profile.skills ?? []).join(", "));
    setNeedsVisa((cur) => cur ?? c.needs_visa);
    if (c.cv_asset_id) {
      setCvAsset((cur) => cur ?? c.cv_asset_id);
      setCvName((cur) => cur ?? c.cv_name);
    }
    setPrefilled(true);
  }, [prefilled, career.data]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => { document.removeEventListener("keydown", onKey); document.body.style.overflow = ""; };
  }, [onClose]);

  async function onCv(file: File | undefined) {
    if (!file) return;
    if (file.size > 10 * 1024 * 1024) return setError(t("cvTooLarge"));
    setError(null);
    setReading(true);
    setCvName(file.name);
    try {
      const mime = file.type || (file.name.endsWith(".docx") ? "application/vnd.openxmlformats-officedocument.wordprocessingml.document" : "application/pdf");
      const up = await uploadMedia(file, "document", mime, api);
      setCvAsset(up.asset_id);
      const out = await api<{ profile: Profile; source: "ai" | "rules"; readable: boolean }>("/v1/jobs/cv/parse", { method: "POST", body: { asset_id: up.asset_id } });
      setP((cur) => ({ ...out.profile, ...Object.fromEntries(Object.entries(cur).filter(([, v]) => v !== undefined && v !== "")) }));
      if (out.profile.skills?.length) setSkills((cur) => cur || out.profile.skills!.join(", "));
      setFilled(out.readable ? out.source : null);
      if (!out.readable) setError(t("cvUnreadable"));
    } catch {
      setError(t("cvFailed"));
    } finally {
      setReading(false);
    }
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    const missing = new Set(questions.filter((q) => q.required && !answers[q.id]).map((q) => q.id));
    setBad(missing);
    if (missing.size) return setError(t("answerAll"));
    if (!p.full_name?.trim()) return setError(t("nameNeeded"));
    setBusy(true);
    setError(null);
    try {
      const profile = { ...p, skills: skills.split(",").map((s) => s.trim()).filter(Boolean) };
      const out = await api<{ conversation_id: string }>(`/v1/listings/${listing.id}/apply`, {
        method: "POST",
        body: { profile, answers: Object.entries(answers).map(([id, answer]) => ({ id, answer })), cv_asset_id: cvAsset, note, needs_visa: needsVisa },
      });
      if (keepInProfile && career.isSuccess) {
        // The application is sent; keeping the profile is a bonus, so a failure here must not stop the person.
        const base = career.data ? toInput(career.data) : {
          target_roles: [], location_ids: [], work_modes: [], employment_types: [], needs_visa: false,
        };
        await api("/v1/me/career", {
          method: "PUT", locale,
          body: { ...base, profile, cv_asset_id: cvAsset, cv_name: cvAsset ? cvName : null, needs_visa: needsVisa ?? base.needs_visa },
        }).then(() => qc.invalidateQueries({ queryKey: CAREER_KEY }), () => undefined);
      }
      router.push(`/inbox?c=${out.conversation_id}`);
    } catch (err) {
      if (err instanceof ApiError && err.problem.code === "already_applied") setError(t("already"));
      else setError(err instanceof ApiError ? err.problem.title : t("failed"));
    } finally {
      setBusy(false);
    }
  }

  const field = (key: keyof Profile, label: string, opts: { type?: string; dir?: "ltr"; span?: boolean } = {}) => (
    <label className={`block ${opts.span ? "sm:col-span-2" : ""}`}>
      <span className="label">{label}</span>
      <input className="field" type={opts.type ?? "text"} dir={opts.dir} value={(p[key] as string | number | undefined) ?? ""}
             onChange={(e) => setP({ ...p, [key]: key === "years_experience" ? (e.target.value ? Number(e.target.value) : undefined) : e.target.value })} />
    </label>
  );

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/50 p-0 sm:items-center sm:p-6" role="dialog" aria-modal="true" aria-labelledby="apply-title"
         onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <form onSubmit={submit} className="appear flex max-h-[94vh] w-full max-w-2xl flex-col overflow-hidden rounded-t-[var(--radius-page)] bg-surface shadow-[var(--shadow-float)] sm:rounded-[var(--radius-page)]">
        <header className="flex items-start gap-3 border-b border-line p-5">
          <div className="me-auto min-w-0">
            <h2 id="apply-title" className="text-xl font-bold">{t("title")}</h2>
            <p className="truncate text-sm text-ink-soft">{listing.title}</p>
          </div>
          <button type="button" className="btn-ghost h-9 w-9 p-0" onClick={onClose} aria-label={t("close")}><X size={18} /></button>
        </header>

        <div className="flex-1 space-y-6 overflow-y-auto p-5">
          <Section n={1} title={t("cvTitle")}>
            {cvName ? (
              <div className="flex items-center gap-3 rounded-[var(--radius-control)] bg-canvas p-3 text-sm">
                {reading ? <Loader2 size={18} className="animate-spin text-cobalt" /> : <FileText size={18} className="text-cobalt" />}
                <span className="min-w-0 flex-1 truncate">{cvName}</span>
                {reading ? <span className="text-ink-soft">{t("reading")}</span>
                  : filled && <span className="inline-flex items-center gap-1 font-semibold text-trust"><Sparkles size={14} /> {t("filled")}</span>}
                {!reading && (
                  <button type="button" className="btn-ghost h-8 w-8 p-0" aria-label={t("removeCv")} onClick={() => { setCvAsset(null); setCvName(null); setFilled(null); }}>
                    <X size={15} />
                  </button>
                )}
              </div>
            ) : (
              <label className="flex cursor-pointer flex-col items-center gap-2 rounded-[var(--radius-card)] border-2 border-dashed border-line-strong p-6 text-center hover:border-cobalt">
                <Upload size={22} className="text-cobalt" />
                <span className="font-semibold">{t("uploadCv")}</span>
                <span className="text-sm text-ink-soft">{t("uploadCvHint")}</span>
                <input type="file" className="sr-only" accept=".pdf,.docx,.txt,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain"
                       onChange={(e) => { void onCv(e.target.files?.[0]); e.target.value = ""; }} />
              </label>
            )}
          </Section>

          <Section n={2} title={t("aboutYou")}>
            <div className="grid gap-3 sm:grid-cols-2">
              {field("full_name", t("fullName"))}
              {field("headline", t("headline"))}
              {field("email", t("email"), { type: "email", dir: "ltr" })}
              {field("phone", t("phone"), { type: "tel", dir: "ltr" })}
              {field("location", t("location"))}
              {field("years_experience", t("years"), { type: "number" })}
              <label className="block sm:col-span-2">
                <span className="label">{t("skills")}</span>
                <input className="field" value={skills} onChange={(e) => setSkills(e.target.value)} placeholder={t("skillsPlaceholder")} />
              </label>
            </div>
            {(p.experience?.length || p.education?.length || p.languages?.length) ? (
              <div className="mt-3 space-y-2 rounded-[var(--radius-control)] bg-canvas p-3 text-sm">
                {p.experience?.slice(0, 4).map((x, i) => (
                  <p key={`x${i}`}><b>{x.title}</b>{x.company && ` · ${x.company}`} <span className="text-ink-faint">{[x.from, x.to].filter(Boolean).join(" – ")}</span></p>
                ))}
                {p.education?.slice(0, 3).map((x, i) => <p key={`e${i}`} className="text-ink-soft">{[x.degree, x.school, x.year].filter(Boolean).join(" · ")}</p>)}
                {p.languages?.length ? <p className="text-ink-soft">{p.languages.map((l) => [l.language, l.level].filter(Boolean).join(" ")).join(", ")}</p> : null}
              </div>
            ) : null}
            <fieldset className="mt-3 rounded-[var(--radius-control)] bg-canvas p-3">
              <legend className="mb-2 px-0.5 text-sm font-semibold">{t("needsVisa")}</legend>
              <div className="flex flex-wrap gap-2">
                {([true, false] as const).map((v) => (
                  <button key={String(v)} type="button" aria-pressed={needsVisa === v} onClick={() => setNeedsVisa(needsVisa === v ? null : v)}
                          className={`chip h-10 px-5 ${needsVisa === v ? "chip-on" : ""}`}>{t(v ? "yes" : "no")}</button>
                ))}
              </div>
              <p className="mt-2 text-xs text-ink-soft">{t("needsVisaHint")}</p>
            </fieldset>
          </Section>

          {questions.length > 0 && (
            <Section n={3} title={t("questions")}>
              <div className="space-y-4">
                {questions.map((q) => {
                  const opts = q.kind === "yes_no" ? ["yes", "no"] : q.options;
                  return (
                    <fieldset key={q.id} className={`rounded-[var(--radius-control)] p-3 ${bad.has(q.id) ? "bg-danger/5 ring-1 ring-danger/40" : "bg-canvas"}`}>
                      <legend className="mb-2 px-0.5 text-sm font-semibold">{q.text}{q.required && <span className="text-danger"> *</span>}</legend>
                      <div className="flex flex-wrap gap-2">
                        {opts.map((o) => (
                          <button key={o} type="button" aria-pressed={answers[q.id] === o}
                                  onClick={() => { setAnswers({ ...answers, [q.id]: o }); setBad((b) => { const n = new Set(b); n.delete(q.id); return n; }); }}
                                  className={`chip h-10 px-5 ${answers[q.id] === o ? "chip-on" : ""}`}>
                            {q.kind === "yes_no" ? t(o as "yes" | "no") : o}
                          </button>
                        ))}
                      </div>
                    </fieldset>
                  );
                })}
              </div>
            </Section>
          )}

          <Section n={questions.length ? 4 : 3} title={t("note")}>
            <textarea className="field h-28 py-3" value={note} maxLength={2000} onChange={(e) => setNote(e.target.value)} placeholder={t("notePlaceholder")} dir="auto" />
          </Section>

          {career.isSuccess && (
            <label className="flex items-start gap-3 rounded-[var(--radius-control)] bg-canvas p-3 text-sm">
              <input type="checkbox" className="mt-0.5 accent-[var(--cobalt)]" checked={keepInProfile} onChange={(e) => setKeep(e.target.checked)} />
              <span>
                <b className="inline-flex items-center gap-1.5"><FileUser size={15} className="text-cobalt" /> {career.data ? t("updateProfile") : t("keepProfile")}</b>
                <span className="block text-ink-soft">{t("keepProfileHint")}</span>
              </span>
            </label>
          )}
        </div>

        <footer className="flex flex-wrap items-center gap-3 border-t border-line p-4">
          {error ? <p className="me-auto text-sm text-danger" role="alert">{error}</p> : <p className="me-auto text-sm text-ink-soft">{t("footer")}</p>}
          <button type="button" className="btn-ghost" onClick={onClose}>{t("cancel")}</button>
          <button type="submit" className="btn-primary" disabled={busy || reading}>
            {busy ? <Loader2 size={17} className="animate-spin" /> : <CheckCircle2 size={17} />} {t("send")}
          </button>
        </footer>
      </form>
    </div>
  );
}

function Section({ n, title, children }: { n: number; title: string; children: ReactNode }) {
  return (
    <section>
      <h3 className="mb-3 flex items-center gap-2 font-bold">
        <span className="flex h-6 w-6 items-center justify-center rounded-full bg-cobalt text-xs text-on-cobalt">{n}</span> {title}
      </h3>
      {children}
    </section>
  );
}
