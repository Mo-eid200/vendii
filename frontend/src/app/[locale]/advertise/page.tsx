"use client";

import { useQuery } from "@tanstack/react-query";
import { Building2, Check, Clock, Megaphone, Monitor, Palette, Smartphone, Sparkles } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { Suspense, useState } from "react";
import { ArtworkDrop } from "@/components/marketing/parts";
import { Link, useRouter } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatMoney } from "@/lib/format";

interface Size { w: number; h: number }
interface Plan { key: string; days: number; price: number; currency: string }
interface Placement { key: string; page: string; format: string; sizes: { desktop: Size; mobile: Size }; name: string; rotation: number; plans: Plan[] }
interface Service { key: string; kind: "design" | "social"; name: string; description: string; includes: string[]; channels: string[]; price: number; currency: string; delivery_hours: number; durations: { days: number; price: number; currency: string }[] }
interface Catalog { placements: Placement[]; services: Service[]; design_hours: number; can_order: boolean; launch: { pct: number; until: string | null }; vat?: { pct: number } }

export default function AdvertisePage() {
  return <Suspense fallback={<div className="container-page py-16"><div className="skeleton h-64" /></div>}><Advertise /></Suspense>;
}

function Advertise() {
  const t = useTranslations("marketing");
  const te = useTranslations("errors");
  const locale = useLocale();
  const router = useRouter();
  const { session } = useAuth();
  const cat = useQuery({ queryKey: ["mk-catalog", locale, session?.account_id], queryFn: () => api<Catalog>("/v1/marketing/catalog", { locale }) });
  const [booking, setBooking] = useState<Placement | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [inquiry, setInquiry] = useState("");
  const [sent, setSent] = useState(false);
  const money = (amount: number, currency: string) => formatMoney({ amount, currency }, locale) ?? "";
  const c = cat.data;
  const pct = c?.launch?.pct ?? 0;
  const off = (amount: number) => Math.round(amount * (100 - pct) / 100);
  /** Base price struck through, launch price beside it, while the launch offer runs. */
  const tag = (amount: number, currency: string, big = false) => pct
    ? <span className="inline-flex flex-wrap items-baseline justify-center gap-x-1.5"><s className="text-xs font-normal text-ink-faint">{money(amount, currency)}</s><span className={big ? "" : "text-trust"}>{money(off(amount), currency)}</span></span>
    : money(amount, currency);
  const [socialDays, setSocialDays] = useState<Record<string, number>>({});
  const design = c?.services.find((s) => s.key === "banner_design");
  const social = c?.services.filter((s) => s.kind === "social") ?? [];

  async function order(body: Record<string, unknown>) {
    if (!session) return router.push({ pathname: "/login", query: { next: "/advertise" } });
    setError(null); setBusy(String(body.service_key ?? body.plan_key ?? body.kind));
    try {
      const r = await api<{ order_id: string; status: string; redirect_url: string | null }>("/v1/marketing/orders", { method: "POST", body });
      if (r.redirect_url) window.location.href = r.redirect_url;
      else router.push(`/account/marketing/${r.order_id}`);
    } catch (e) {
      const code = e instanceof ApiError ? (e.problem.code ?? "") : "";
      setError(code && te.has(code) ? te(code) : e instanceof ApiError ? e.problem.title : String(e));
    } finally {
      setBusy(null);
    }
  }

  async function ask() {
    if (!inquiry.trim()) return;
    await order({ kind: "inquiry", brief: inquiry.trim() });
    setSent(true);
  }

  return (
    <div className="container-page space-y-14 py-10 sm:py-14">
      <header className="max-w-3xl">
        <span className="badge bg-cobalt-tint px-3 text-cobalt"><Megaphone size={14} /> VENDII Ads</span>
        <h1 className="mt-4 text-[36px] font-bold leading-tight sm:text-[48px]">{t("title")}</h1>
        <p className="mt-4 text-lg text-ink-soft">{t("subtitle")}</p>
        {/* Only a signed-in personal account is told to switch: a visitor signs in first, when they book. */}
        {c && session && !c.can_order && (
          <div className="mt-6 flex flex-wrap items-center gap-3 rounded-[var(--radius-card)] bg-signal-tint p-4">
            <Building2 size={20} />
            <p className="flex-1 text-sm"><b>{t("businessOnly")}</b> {t("switchBusiness")}</p>
            <Link href="/account/business" className="btn-primary h-10">{t("createBusiness")}</Link>
          </div>
        )}
        {pct > 0 && (
          <p className="mt-5 inline-flex items-center gap-2 rounded-full bg-signal px-4 py-1.5 text-sm font-bold text-[#182033]">
            <Sparkles size={15} /> {t("launchBanner", { pct, date: c?.launch.until ? new Date(c.launch.until).toLocaleDateString(locale, { day: "numeric", month: "long", year: "numeric" }) : "" })}
          </p>
        )}
        {c?.vat && c.vat.pct > 0 ? <p className="mt-3 text-sm text-ink-soft">{t("pricesInclVat", { pct: c.vat.pct })}</p> : null}
        {error && <p className="mt-4 rounded-lg bg-danger-tint px-3 py-2 text-sm text-danger" role="alert">{error}</p>}
      </header>

      {/* Banners */}
      <section className="space-y-6">
        <div className="max-w-2xl">
          <h2 className="text-[28px] font-bold">{t("bannersTitle")}</h2>
          <p className="mt-2 text-ink-soft">{t("bannersBody")}</p>
        </div>
        {!c ? <div className="skeleton h-72" /> : (
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {c.placements.map((p) => (
              <article key={p.key} className="panel flex flex-col overflow-hidden">
                <PlacementPreview placement={p} />
                <div className="flex flex-1 flex-col gap-3 p-5">
                  <h3 className="text-lg font-bold">{p.name}</h3>
                  <dl className="grid grid-cols-2 gap-2 text-sm">
                    <div className="rounded-lg bg-canvas px-3 py-2"><dt className="flex items-center gap-1.5 text-xs text-ink-faint"><Monitor size={13} /> {t("desktop")}</dt>
                      <dd className="font-semibold tabular" dir="ltr">{p.sizes.desktop.w}×{p.sizes.desktop.h} px</dd></div>
                    <div className="rounded-lg bg-canvas px-3 py-2"><dt className="flex items-center gap-1.5 text-xs text-ink-faint"><Smartphone size={13} /> {t("mobile")}</dt>
                      <dd className="font-semibold tabular" dir="ltr">{p.sizes.mobile.w}×{p.sizes.mobile.h} px</dd></div>
                  </dl>
                  <p className="text-xs text-ink-soft">{t("rotation", { n: p.rotation })}</p>
                  <ul className="mt-auto grid grid-cols-3 gap-2">
                    {p.plans.map((pl) => (
                      <li key={pl.key} className="rounded-lg border border-line px-2 py-2 text-center">
                        <p className="text-xs text-ink-soft">{t("days", { n: pl.days })}</p>
                        <p className="font-bold tabular">{tag(pl.price, pl.currency)}</p>
                      </li>
                    ))}
                  </ul>
                  <button type="button" className="btn-primary" onClick={() => (session ? setBooking(p) : router.push({ pathname: "/login", query: { next: "/advertise" } }))}
                          disabled={Boolean(session) && !c.can_order}>{t("book")}</button>
                </div>
              </article>
            ))}
          </div>
        )}
      </section>

      {/* Design service */}
      {design && (
        <section className="grid items-center gap-6 rounded-[var(--radius-page)] bg-gradient-to-br from-[#1b2a6b] to-[#2747d6] p-6 text-white sm:p-10 lg:grid-cols-[1.4fr_1fr]">
          <div>
            <Palette size={28} className="text-signal" />
            <h2 className="mt-3 text-[28px] font-bold">{t("designTitle")}</h2>
            <p className="mt-2 max-w-xl text-white/80">{t("designBody", { hours: c?.design_hours ?? 48 })}</p>
            <ul className="mt-4 grid gap-2 sm:grid-cols-2">
              {design.includes.map((x) => <li key={x} className="flex items-start gap-2 text-sm"><Check size={16} className="mt-0.5 text-signal" /> {x}</li>)}
            </ul>
          </div>
          <div className="rounded-[var(--radius-card)] bg-white/10 p-6 text-center backdrop-blur">
            <p className="text-sm text-white/70">{design.name}</p>
            {pct > 0 && <s className="block text-sm text-white/60 tabular">{money(design.price, design.currency)}</s>}
            <p className="mt-1 text-[36px] font-bold tabular">+{money(off(design.price), design.currency)}</p>
            <p className="mt-1 inline-flex items-center gap-1.5 text-sm text-white/80"><Clock size={14} /> {t("delivery", { hours: design.delivery_hours })}</p>
          </div>
        </section>
      )}

      {/* Social media */}
      {social.length > 0 && (
        <section className="space-y-6">
          <div className="max-w-2xl">
            <h2 className="text-[28px] font-bold">{t("socialTitle")}</h2>
            <p className="mt-2 text-ink-soft">{t("socialBody")}</p>
          </div>
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
            {social.map((s, i) => (
              <article key={s.key} className={`panel flex flex-col gap-3 p-5 ${i === 2 ? "ring-2 ring-cobalt" : ""}`}>
                <div className="flex gap-1.5">{s.channels.map((ch) => <ChannelMark key={ch} channel={ch} />)}</div>
                <h3 className="text-lg font-bold">{s.name}</h3>
                <p className="text-sm text-ink-soft">{s.description}</p>
                <ul className="space-y-1.5">
                  {s.includes.map((x) => <li key={x} className="flex items-start gap-2 text-sm"><Check size={15} className="mt-0.5 shrink-0 text-trust" /> {x}</li>)}
                </ul>
                {s.durations.length > 0 ? (
                  <div className="mt-auto grid grid-cols-3 gap-1.5 pt-2" role="radiogroup">
                    {s.durations.map((d) => {
                      const on = (socialDays[s.key] ?? s.durations[0]!.days) === d.days;
                      return (
                        <button key={d.days} type="button" role="radio" aria-checked={on} onClick={() => setSocialDays((x) => ({ ...x, [s.key]: d.days }))}
                                className={`rounded-lg border px-1 py-2 text-center ${on ? "border-cobalt bg-cobalt-tint" : "border-line"}`}>
                          <span className="block text-xs text-ink-soft">{t("days", { n: d.days })}</span>
                          <span className="block text-sm font-bold tabular">{tag(d.price, d.currency)}</span>
                        </button>
                      );
                    })}
                  </div>
                ) : (
                  <div className="mt-auto pt-2"><p className="text-[26px] font-bold tabular">{tag(s.price, s.currency, true)}</p></div>
                )}
                <p className="text-xs text-ink-faint">{t("delivery", { hours: s.delivery_hours })}</p>
                <button type="button" className="btn-primary" disabled={busy === s.key || (Boolean(session) && !c?.can_order)}
                        onClick={() => void order({ kind: "service", service_key: s.key, service_days: s.durations.length ? (socialDays[s.key] ?? s.durations[0]!.days) : null })}>{t("order")}</button>
              </article>
            ))}
          </div>
        </section>
      )}

      {/* Talk to the team */}
      <section className="panel grid gap-6 p-6 sm:p-8 lg:grid-cols-[1fr_1.2fr]">
        <div>
          <Sparkles size={26} className="text-cobalt" />
          <h2 className="mt-3 text-[24px] font-bold">{t("contactTitle")}</h2>
          <p className="mt-2 text-ink-soft">{t("contactBody")}</p>
        </div>
        {sent ? <p className="self-center rounded-lg bg-trust-tint px-4 py-3 text-trust">{t("sent")}</p> : (
          <div className="space-y-3">
            <textarea className="field min-h-32" value={inquiry} onChange={(e) => setInquiry(e.target.value)} placeholder={t("contactPlaceholder")} maxLength={4000} />
            <button type="button" className="btn-primary" onClick={() => void ask()} disabled={!inquiry.trim() || busy === "inquiry" || (Boolean(session) && !c?.can_order)}>{t("send")}</button>
          </div>
        )}
      </section>

      {booking && c && (
        <BookingForm placement={booking} designPrice={design ? money(off(design.price), design.currency) : ""} money={(a, cur) => money(off(a), cur)}
                     onCancel={() => setBooking(null)} onSubmit={order} busy={busy !== null} />
      )}
    </div>
  );
}

/** Where the slot sits on the page, drawn as a small wireframe with the slot highlighted. */
function PlacementPreview({ placement }: { placement: Placement }) {
  const k = placement.key;
  const slot = <div className="sc-slot rounded-md bg-cobalt shadow-[0_0_0_3px_rgb(39_71_214/0.25)]" style={{ height: k === "search.inline" || k === "listing.sidebar" ? 46 : 18 }} />;
  const line = (w: string) => <div className="h-2 rounded-full bg-ink/10" style={{ width: w }} />;
  const cards = (n: number) => <div className="grid grid-cols-3 gap-1.5">{Array.from({ length: n }, (_, i) => <div key={i} className="h-8 rounded bg-ink/10" />)}</div>;
  return (
    <div aria-hidden className="space-y-2 border-b border-line bg-canvas p-4">
      <div className="flex items-center justify-between">{line("28%")}{line("18%")}</div>
      {k.startsWith("home") && (<>{line("60%")}{cards(3)}{k === "home.after_homes" && slot}{cards(3)}{k === "home.after_vehicles" && slot}</>)}
      {k === "search.top" && (<>{slot}{cards(3)}{cards(3)}</>)}
      {k === "search.inline" && (<div className="grid grid-cols-3 gap-1.5"><div className="h-12 rounded bg-ink/10" />{slot}<div className="h-12 rounded bg-ink/10" /><div className="h-12 rounded bg-ink/10" /><div className="h-12 rounded bg-ink/10" /><div className="h-12 rounded bg-ink/10" /></div>)}
      {k.startsWith("listing") && (
        <div className="grid grid-cols-[2fr_1fr] gap-2">
          <div className="space-y-1.5"><div className="h-14 rounded bg-ink/10" />{line("80%")}{line("60%")}{k === "listing.below_details" && slot}</div>
          <div className="space-y-1.5"><div className="h-10 rounded bg-ink/10" />{k === "listing.sidebar" && slot}</div>
        </div>
      )}
    </div>
  );
}

function ChannelMark({ channel }: { channel: string }) {
  const style: Record<string, string> = { facebook: "bg-[#1877f2]", instagram: "bg-gradient-to-br from-[#f58529] via-[#dd2a7b] to-[#8134af]", tiktok: "bg-[#111]" };
  const letter: Record<string, string> = { facebook: "f", instagram: "IG", tiktok: "TT" };
  return <span className={`inline-flex h-8 min-w-8 items-center justify-center rounded-full px-2 text-xs font-bold text-white ${style[channel] ?? "bg-ink"}`} title={channel}>{letter[channel] ?? channel}</span>;
}

function BookingForm({ placement, designPrice, money, onCancel, onSubmit, busy }: {
  placement: Placement; designPrice: string; money(a: number, c: string): string; onCancel(): void;
  onSubmit(body: Record<string, unknown>): Promise<void>; busy: boolean;
}) {
  const t = useTranslations("marketing.form");
  const [plan, setPlan] = useState(placement.plans[0]!.key);
  const [start, setStart] = useState("");
  const [design, setDesign] = useState(false);
  const [desktop, setDesktop] = useState<{ id: string; url: string } | null>(null);
  const [mobile, setMobile] = useState<{ id: string; url: string } | null>(null);
  const [link, setLink] = useState("");
  const [headline, setHeadline] = useState("");
  const [brief, setBrief] = useState("");
  const chosen = placement.plans.find((p) => p.key === plan)!;
  const d = placement.sizes.desktop, m = placement.sizes.mobile;
  const ready = design ? brief.trim().length > 0 : Boolean(desktop && /^(https:\/\/|\/)/.test(link.trim()));

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/50 p-0 sm:items-center sm:p-4" role="dialog" aria-modal="true" onClick={onCancel}>
      <div className="max-h-[92dvh] w-full max-w-2xl overflow-y-auto rounded-t-[var(--radius-page)] bg-surface p-6 sm:rounded-[var(--radius-page)]" onClick={(e) => e.stopPropagation()}>
        <h2 className="text-xl font-bold">{t("title", { place: placement.name })}</h2>
        <div className="mt-5 space-y-5">
          <fieldset>
            <legend className="label">{t("duration")}</legend>
            <div className="grid grid-cols-3 gap-2">
              {placement.plans.map((p) => (
                <button key={p.key} type="button" aria-pressed={plan === p.key} onClick={() => setPlan(p.key)}
                        className={`rounded-[var(--radius-control)] border p-3 text-center ${plan === p.key ? "border-cobalt bg-cobalt-tint/50 ring-2 ring-cobalt/20" : "border-line-strong"}`}>
                  <span className="block text-sm">{p.days}d</span><span className="block font-bold tabular">{money(p.price, p.currency)}</span>
                </button>
              ))}
            </div>
          </fieldset>
          <div>
            <label className="label" htmlFor="mk-start">{t("start")}</label>
            <input id="mk-start" type="date" className="field" value={start} onChange={(e) => setStart(e.target.value)} min={new Date().toISOString().slice(0, 10)} />
            <p className="mt-1 text-xs text-ink-faint">{t("startHint")}</p>
          </div>
          <fieldset>
            <legend className="label">{t("artwork")}</legend>
            <div className="grid grid-cols-2 gap-2">
              <button type="button" aria-pressed={!design} onClick={() => setDesign(false)} className={`chip h-11 justify-center ${!design ? "chip-on" : ""}`}>{t("ownArt")}</button>
              <button type="button" aria-pressed={design} onClick={() => setDesign(true)} className={`chip h-11 justify-center ${design ? "chip-on" : ""}`}>{t("designForMe", { price: designPrice })}</button>
            </div>
          </fieldset>
          {!design ? (
            <div className="space-y-4">
              <ArtworkDrop label={t("uploadDesktop", { w: d.w, h: d.h })} ratio={`${d.w} / ${d.h}`} value={desktop} onChange={setDesktop} />
              <div className="max-w-xs"><ArtworkDrop label={t("uploadMobile", { w: m.w, h: m.h })} ratio={`${m.w} / ${m.h}`} value={mobile} onChange={setMobile} /></div>
              <div>
                <label className="label" htmlFor="mk-headline">{t("headline")}</label>
                <input id="mk-headline" className="field" value={headline} maxLength={120} onChange={(e) => setHeadline(e.target.value)} />
              </div>
            </div>
          ) : (
            <div>
              <label className="label" htmlFor="mk-brief">{t("brief")}</label>
              <textarea id="mk-brief" className="field min-h-28" value={brief} maxLength={4000} placeholder={t("briefPlaceholder")} onChange={(e) => setBrief(e.target.value)} />
            </div>
          )}
          <div>
            <label className="label" htmlFor="mk-link">{t("link")}</label>
            <input id="mk-link" className="field" dir="ltr" value={link} placeholder="https://" onChange={(e) => setLink(e.target.value)} />
            <p className="mt-1 text-xs text-ink-faint">{t("linkHint")}</p>
          </div>
        </div>
        <div className="mt-6 flex flex-wrap items-center gap-3 border-t border-line pt-4">
          <p className="me-auto text-sm text-ink-soft">{t("total")}: <b className="text-lg text-ink tabular">{money(chosen.price, chosen.currency)}{design ? ` + ${designPrice}` : ""}</b></p>
          <button type="button" className="btn-ghost" onClick={onCancel}>{t("cancel")}</button>
          <button type="button" className="btn-primary" disabled={!ready || busy}
                  onClick={() => void onSubmit({
                    kind: "banner", plan_key: plan, with_design: design,
                    starts_at: start ? new Date(`${start}T08:00:00`).toISOString() : null,
                    desktop_asset_id: design ? null : desktop?.id, mobile_asset_id: design ? null : mobile?.id ?? null,
                    link_url: link.trim() || null, headline: headline.trim() || null, brief: brief.trim() || null,
                  })}>{t("continue")}</button>
        </div>
      </div>
    </div>
  );
}
