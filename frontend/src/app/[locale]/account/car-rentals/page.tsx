"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BarChart3, Camera, Car, Check, CreditCard, Fuel, Gauge, KeyRound, Loader2, MapPin, Star, UserRound, X } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { Suspense, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { QuoteTable } from "@/components/listing/CarRentalPanel";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { type CarRental, type FleetView, fuelLabel, statusTone } from "@/lib/carRental";
import { formatMoney, toMinor } from "@/lib/format";
import { uploadMedia } from "@/lib/media";

type Tab = "renter" | "host" | "fleet";
type Scope = "upcoming" | "past";

const ERRORS = new Set([
  "rental_closed", "time_passed", "not_available", "nothing_to_pay", "payment_expired", "payments_unavailable",
  "not_ready", "not_paid", "too_early", "not_active", "km_below_pickup", "bad_media", "bad_driver", "dispute_closed",
  "already_reviewed", "not_finished", "note_required", "nothing_recorded",
]);

export default function CarRentalsPage() {
  return <Suspense fallback={<div className="skeleton h-40" />}><CarRentals /></Suspense>;
}

/**
 * Car rentals in one place: the cars I rent, the bookings on my cars (with what each side can do now), and my
 * fleet over the next weeks with its revenue and how busy it is.
 */
function CarRentals() {
  const t = useTranslations("carRental");
  const params = useSearchParams();
  const focusId = params.get("id");
  const [tab, setTab] = useState<Tab>(params.get("tab") === "host" ? "host" : params.get("tab") === "fleet" ? "fleet" : "renter");
  const [scope, setScope] = useState<Scope>("upcoming");
  const focused = useQuery({
    queryKey: ["car-rental-item", focusId],
    queryFn: () => api<CarRental>(`/v1/car-rentals/${focusId}`),
    enabled: Boolean(focusId),
    retry: false,
  });
  useEffect(() => {
    if (focused.data) setTab(focused.data.role === "host" ? "host" : "renter");
  }, [focused.data]);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-[28px] font-bold leading-tight">{t("page.title")}</h1>
        <p className="text-ink-soft">{t("page.subtitle")}</p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {(["renter", "host", "fleet"] as const).map((k) => (
          <button key={k} type="button" onClick={() => setTab(k)} aria-pressed={tab === k} className={`chip h-9 ${tab === k ? "chip-on" : ""}`}>
            {k === "renter" ? <Car size={15} /> : k === "host" ? <KeyRound size={15} /> : <BarChart3 size={15} />} {t(`page.tabs.${k}`)}
          </button>
        ))}
        {tab !== "fleet" && (
          <div className="ms-auto flex gap-1.5">
            {(["upcoming", "past"] as const).map((k) => (
              <button key={k} type="button" onClick={() => setScope(k)} aria-pressed={scope === k} className={`chip h-8 ${scope === k ? "chip-on" : ""}`}>
                {t(`page.scope.${k}`)}
              </button>
            ))}
          </div>
        )}
      </div>
      {tab === "fleet" ? <Fleet /> : <List role={tab} scope={scope} focusId={focusId} />}
    </div>
  );
}

function List({ role, scope, focusId }: { role: "renter" | "host"; scope: Scope; focusId: string | null }) {
  const t = useTranslations("carRental");
  const q = useQuery({
    queryKey: ["car-rentals", role, scope],
    queryFn: () => api<{ items: CarRental[] }>("/v1/me/car-rentals", { query: { role, scope } }),
  });
  if (q.isLoading) return <div className="skeleton h-40" />;
  const items = q.data?.items ?? [];
  if (items.length === 0) {
    return (
      <div className="panel p-8 text-center text-ink-soft">
        <p>{role === "renter" ? t("page.noneRenter") : t("page.noneHost")}</p>
        {role === "renter" && <Link href="/rent" className="btn-primary mt-4 inline-flex">{t("page.findCar")}</Link>}
      </div>
    );
  }
  return <ul className="space-y-3">{items.map((r) => <Item key={r.id} r={r} focused={r.id === focusId} />)}</ul>;
}

function Item({ r, focused }: { r: CarRental; focused: boolean }) {
  const t = useTranslations("carRental");
  const locale = useLocale();
  const qc = useQueryClient();
  const ref = useRef<HTMLLIElement>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [panel, setPanel] = useState<"pickup" | "return" | "dispute" | "review" | "driver" | null>(null);
  useEffect(() => { if (focused) ref.current?.scrollIntoView({ block: "center" }); }, [focused]);
  const money = (v: number) => formatMoney({ amount: v, currency: r.currency }, locale) ?? "";
  const when = (iso: string) => new Intl.DateTimeFormat(locale, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(iso));

  async function act(path: string, body: unknown = {}) {
    setBusy(path);
    setError(null);
    try {
      await api(`/v1/car-rentals/${r.id}/${path}`, { method: "POST", body });
      setPanel(null);
      await qc.invalidateQueries({ queryKey: ["car-rentals"] });
      await qc.invalidateQueries({ queryKey: ["car-rental-item"] });
    } catch (err) {
      const c = err instanceof ApiError ? err.problem.code : null;
      setError(c && ERRORS.has(c) ? t(`errors.${c}`) : err instanceof ApiError ? err.problem.title : t("errors.failed"));
    } finally {
      setBusy(null);
    }
  }
  const has = (a: string) => r.actions.includes(a as CarRental["actions"][number]);
  const btn = (key: string, label: string, onClick: () => void, primary = false) => (
    <button key={key} type="button" className={primary ? "btn-primary h-9 px-3 text-sm" : "chip h-9"} disabled={busy !== null} onClick={onClick}>
      {busy === key && <Loader2 size={14} className="animate-spin" />} {label}
    </button>
  );

  return (
    <li ref={ref} className={`panel overflow-hidden ${focused ? "ring-2 ring-cobalt" : ""}`}>
      <div className="flex flex-wrap gap-4 p-4">
        {r.listing.cover && (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={r.listing.cover} alt="" className="h-20 w-28 shrink-0 rounded-[var(--radius-control)] object-cover" />
        )}
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className={`badge h-6 px-2 text-xs ${statusTone(r.status)}`}>{t(`status.${r.status}`)}</span>
            <span className="text-xs text-ink-faint tabular">{r.code}{r.unit ? ` · ${t("car", { n: r.unit })}` : ""}</span>
          </div>
          <Link href={`/l/${r.listing.code}`} className="block truncate font-semibold hover:text-cobalt">{r.listing.title}</Link>
          <p className="text-sm tabular">{when(r.start)} → {when(r.end)} <span className="text-ink-soft">· {t("days", { n: r.days })}</span></p>
          <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-ink-soft">
            <span className="inline-flex items-center gap-1"><MapPin size={14} /> {r.pickup.delivery ? t("delivery") : r.pickup.name ?? t("atListing")}{r.pickup.address ? ` · ${r.pickup.address}` : ""}</span>
            {(r.dropoff.point_id && r.dropoff.point_id !== r.pickup.point_id) || r.dropoff.collection
              ? <span>→ {r.dropoff.collection ? t("collection") : r.dropoff.name}{r.dropoff.address ? ` · ${r.dropoff.address}` : ""}</span> : null}
            {r.with_driver && <span className="inline-flex items-center gap-1"><UserRound size={14} /> {r.driver?.name ?? t("driverTbc")}</span>}
          </p>
          <p className="text-sm text-ink-soft">
            {r.role === "host" ? t("renterName", { name: r.renter.name }) : t("hostName", { name: r.host.name })}
            {r.role === "host" && r.renter.driver_age != null && ` · ${t("driverFacts", { age: r.renter.driver_age, years: r.renter.license_years ?? 0 })}`}
          </p>
          {r.note && <p className="text-sm" dir="auto">“{r.note}”</p>}
        </div>
        <div className="text-end">
          <p className="display text-2xl font-bold tabular">{money(r.total)}</p>
          <p className="text-xs text-ink-soft">{t(`pay.${r.payment.method}`)} · {t(`paymentStatus.${r.payment.status}`)}{r.payment.test ? ` (${t("test")})` : ""}</p>
          {r.deposit > 0 && <p className="text-xs text-ink-soft">{t("q.deposit", { amount: money(r.deposit) })}</p>}
          {r.payout && r.payout.status !== "none" && (
            <p className="text-xs text-ink-soft">
              {t("payout", { amount: money(r.payout.amount), fee: money(r.payout.fee) })} · {t(`payoutStatus.${r.payout.status}`)}
              {" · "}<Link href="/account/payments" className="font-semibold text-book-strong hover:underline">{t("payoutDetails")}</Link>
            </p>
          )}
          {(r.fees.late > 0 || r.fees.extra_km > 0 || r.fees.damage) && (
            <p className="text-xs font-semibold text-danger">
              {[r.fees.late > 0 && t("lateFee", { amount: money(r.fees.late) }), r.fees.extra_km > 0 && t("extraKm", { amount: money(r.fees.extra_km) }),
                r.fees.damage && t("damage", { amount: money(r.fees.damage) })].filter(Boolean).join(" · ")}
            </p>
          )}
        </div>
      </div>

      {(r.pickup_check || r.return_check) && (
        <div className="grid gap-2 border-t border-line px-4 py-3 text-sm sm:grid-cols-2">
          {r.pickup_check && <CheckLine label={t("pickupCheck")} c={r.pickup_check} />}
          {r.return_check && <CheckLine label={t("returnCheck")} c={r.return_check} />}
        </div>
      )}
      {r.status === "requested" && r.respond_by && (
        <p className="border-t border-line px-4 py-2 text-xs text-ink-soft">{t("respondBy", { when: when(r.respond_by) })}</p>
      )}
      {r.status === "awaiting_payment" && r.payment.pay_by && (
        <p className="border-t border-line px-4 py-2 text-xs text-ink-soft">{t("payBy", { when: when(r.payment.pay_by) })}</p>
      )}
      {r.dispute_note && <p className="border-t border-line px-4 py-2 text-sm" dir="auto">{t("problem")}: {r.dispute_note}</p>}

      {r.actions.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 border-t border-line bg-canvas px-4 py-3">
          {has("accept") && btn("accept", t("act.accept"), () => void act("accept"), true)}
          {has("decline") && btn("decline", t("act.decline"), () => void act("decline", { reason: null }))}
          {has("pay") && btn("pay-test", t("act.payTest"), () => void act("pay-test"), true)}
          {has("pickup") && btn("pickup", t("act.pickup"), () => setPanel("pickup"), true)}
          {has("return") && btn("return", t("act.return"), () => setPanel("return"), true)}
          {has("assign_driver") && btn("driver", t("act.driver"), () => setPanel("driver"))}
          {has("confirm_pickup") && btn("confirm", t("act.confirmPickup"), () => void act("confirm", { which: "pickup" }))}
          {has("confirm_return") && btn("confirm", t("act.confirmReturn"), () => void act("confirm", { which: "return" }))}
          {has("dispute") && btn("dispute", t("act.dispute"), () => setPanel("dispute"))}
          {has("review") && btn("review", t("act.review"), () => setPanel("review"))}
          {has("cancel") && btn("cancel", t("act.cancel"), () => {
            const refund = r.refund_if_cancelled;
            const msg = refund != null ? t("cancelConfirmRefund", { amount: money(refund) }) : t("cancelConfirm");
            if (window.confirm(msg)) void act("cancel", { reason: null });
          })}
        </div>
      )}
      {error && <p className="px-4 pb-3 text-sm text-danger" role="alert">{error}</p>}
      {(panel === "pickup" || panel === "return") && (
        <CheckForm which={panel} busy={busy !== null} onCancel={() => setPanel(null)}
                   onSave={(body) => void act(panel === "pickup" ? "pickup" : "return", body)} />
      )}
      {panel === "dispute" && <DisputeForm host={r.role === "host"} currency={r.currency} busy={busy !== null} onCancel={() => setPanel(null)} onSave={(b) => void act("dispute", b)} />}
      {panel === "review" && <ReviewForm busy={busy !== null} onCancel={() => setPanel(null)} onSave={(b) => void act("review", b)} />}
      {panel === "driver" && <DriverForm busy={busy !== null} onCancel={() => setPanel(null)} onSave={(id) => void act("driver", { user_id: id })} />}
      {focused && r.quote && <div className="border-t border-line p-4"><QuoteTable quote={r.quote} money={money} /></div>}
    </li>
  );
}

function CheckLine({ label, c }: { label: string; c: NonNullable<CarRental["pickup_check"]> }) {
  const t = useTranslations("carRental");
  return (
    <p className="flex flex-wrap items-center gap-x-3 gap-y-1">
      <span className="font-semibold">{label}</span>
      <span className="inline-flex items-center gap-1 tabular"><Gauge size={14} /> {c.km.toLocaleString()} km</span>
      <span className="inline-flex items-center gap-1"><Fuel size={14} /> {fuelLabel(c.fuel)}</span>
      {(c.photos?.length ?? 0) > 0 && <span className="inline-flex items-center gap-1"><Camera size={14} /> {c.photos!.length}</span>}
      <span className={c.renter_ok ? "text-trust" : "text-ink-soft"}>{c.renter_ok ? t("renterAgreed") : t("renterToConfirm")}</span>
      {c.note && <span className="w-full text-ink-soft" dir="auto">{c.note}</span>}
    </p>
  );
}

function Shell({ children, onCancel }: { children: ReactNode; onCancel(): void }) {
  const t = useTranslations("carRental");
  return (
    <div className="space-y-3 border-t border-line p-4">
      {children}
      <button type="button" className="btn-ghost h-9" onClick={onCancel}><X size={15} /> {t("act.close")}</button>
    </div>
  );
}

function CheckForm({ which, busy, onSave, onCancel }: { which: "pickup" | "return"; busy: boolean; onSave(b: unknown): void; onCancel(): void }) {
  const t = useTranslations("carRental");
  const [km, setKm] = useState("");
  const [fuel, setFuel] = useState(8);
  const [note, setNote] = useState("");
  const [photos, setPhotos] = useState<string[]>([]);
  const [uploading, setUploading] = useState(0);
  const [error, setError] = useState<string | null>(null);
  async function add(files: FileList | null) {
    for (const f of Array.from(files ?? []).slice(0, 16 - photos.length)) {
      setUploading((n) => n + 1);
      try {
        const up = await uploadMedia(f, "image", f.type, api, "listing");
        setPhotos((cur) => [...cur, up.asset_id]);
      } catch {
        setError(t("errors.upload"));
      } finally {
        setUploading((n) => n - 1);
      }
    }
  }
  return (
    <Shell onCancel={onCancel}>
      <h3 className="font-semibold">{which === "pickup" ? t("pickupCheck") : t("returnCheck")}</h3>
      <div className="grid gap-3 sm:grid-cols-3">
        <label className="block"><span className="label">{t("km")}</span>
          <input className="field" type="number" inputMode="numeric" min={0} value={km} onChange={(e) => setKm(e.target.value)} required /></label>
        <label className="block"><span className="label">{t("fuel")} ({fuelLabel(fuel)})</span>
          <input className="mt-3 w-full accent-[var(--color-cobalt)]" type="range" min={0} max={8} value={fuel} onChange={(e) => setFuel(Number(e.target.value))} /></label>
        <label className="block"><span className="label">{t("photos", { n: photos.length })}</span>
          <input className="field py-2" type="file" accept="image/jpeg,image/png,image/webp,image/heic" multiple onChange={(e) => void add(e.target.files)} /></label>
      </div>
      <textarea className="field" rows={2} maxLength={1000} placeholder={t("checkNote")} value={note} onChange={(e) => setNote(e.target.value)} dir="auto" />
      {error && <p className="text-sm text-danger">{error}</p>}
      <button type="button" className="btn-primary" disabled={busy || uploading > 0 || km === ""}
              onClick={() => onSave({ km: Number(km), fuel, photo_ids: photos, note: note || null })}>
        {(busy || uploading > 0) && <Loader2 size={15} className="animate-spin" />} <Check size={15} /> {t("act.save")}
      </button>
    </Shell>
  );
}

function DisputeForm({ host, currency, busy, onSave, onCancel }: { host: boolean; currency: string; busy: boolean; onSave(b: unknown): void; onCancel(): void }) {
  const t = useTranslations("carRental");
  const [note, setNote] = useState("");
  const [amount, setAmount] = useState("");
  return (
    <Shell onCancel={onCancel}>
      <textarea className="field" rows={3} minLength={10} maxLength={2000} placeholder={t("disputePlaceholder")} value={note} onChange={(e) => setNote(e.target.value)} dir="auto" />
      {host && <input className="field" type="number" inputMode="decimal" min={0} placeholder={t("damageAmount")} value={amount} onChange={(e) => setAmount(e.target.value)} />}
      <button type="button" className="btn-primary" disabled={busy || note.trim().length < 10}
              onClick={() => onSave({ note, damage_amount: host && amount ? toMinor(amount, currency) : null })}>{t("act.report")}</button>
    </Shell>
  );
}

function ReviewForm({ busy, onSave, onCancel }: { busy: boolean; onSave(b: unknown): void; onCancel(): void }) {
  const t = useTranslations("carRental");
  const [stars, setStars] = useState(5);
  const [text, setText] = useState("");
  return (
    <Shell onCancel={onCancel}>
      <div className="flex gap-1" role="radiogroup" aria-label={t("act.review")}>
        {[1, 2, 3, 4, 5].map((n) => (
          <button key={n} type="button" role="radio" aria-checked={stars === n} onClick={() => setStars(n)} aria-label={String(n)}>
            <Star size={24} className={n <= stars ? "fill-signal text-signal" : "text-line-strong"} />
          </button>
        ))}
      </div>
      <textarea className="field" rows={3} maxLength={2000} placeholder={t("reviewPlaceholder")} value={text} onChange={(e) => setText(e.target.value)} dir="auto" />
      <button type="button" className="btn-primary" disabled={busy} onClick={() => onSave({ overall: stars, body: text || null })}>{t("act.send")}</button>
    </Shell>
  );
}

function DriverForm({ busy, onSave, onCancel }: { busy: boolean; onSave(id: string | null): void; onCancel(): void }) {
  const t = useTranslations("carRental");
  const team = useQuery({
    queryKey: ["business-members"],
    queryFn: () => api<{ items: { user_id: string; display_name: string | null; email: string | null }[] }>("/v1/business/members"),
    retry: false,
  });
  const [pick, setPick] = useState("");
  return (
    <Shell onCancel={onCancel}>
      <select className="field" value={pick} onChange={(e) => setPick(e.target.value)}>
        <option value="">{t("noDriver")}</option>
        {(team.data?.items ?? []).map((m) => <option key={m.user_id} value={m.user_id}>{m.display_name ?? m.email}</option>)}
      </select>
      <button type="button" className="btn-primary" disabled={busy} onClick={() => onSave(pick || null)}>{t("act.save")}</button>
    </Shell>
  );
}

/** The fleet over the next two weeks: one row per car, bookings as bars, with revenue and occupancy. */
function Fleet() {
  const t = useTranslations("carRental");
  const locale = useLocale();
  const [from] = useState(() => { const d = new Date(); d.setHours(0, 0, 0, 0); return d; });
  const days = 14;
  const to = useMemo(() => new Date(from.getTime() + days * 86_400_000), [from]);
  const q = useQuery({
    queryKey: ["car-fleet", from.toISOString()],
    queryFn: () => api<FleetView>("/v1/me/car-rentals/fleet", { query: { start: from.toISOString(), end: to.toISOString() } }),
  });
  if (q.isLoading) return <div className="skeleton h-64" />;
  const v = q.data;
  if (!v || v.cars.length === 0) return <div className="panel p-8 text-center text-ink-soft">{t("fleetEmpty")}</div>;
  const span = to.getTime() - from.getTime();
  const pos = (iso: string) => Math.min(100, Math.max(0, ((new Date(iso).getTime() - from.getTime()) / span) * 100));
  const revenue = Object.entries(v.stats.revenue).map(([c, a]) => formatMoney({ amount: a, currency: c }, locale)).join(" · ") || "—";
  const dayLabels = Array.from({ length: days }, (_, i) => new Date(from.getTime() + i * 86_400_000));

  return (
    <div className="space-y-5">
      <dl className="grid gap-3 sm:grid-cols-4">
        {[[t("stats.revenue"), revenue], [t("stats.occupancy"), `${v.stats.occupancy_pct}%`],
          [t("stats.outNow"), String(v.stats.out_now)], [t("stats.requests"), String(v.stats.requests)]].map(([k, val]) => (
          <div key={k} className="panel p-4"><dt className="text-sm text-ink-soft">{k}</dt><dd className="mt-1 text-2xl font-bold tabular">{val}</dd></div>
        ))}
      </dl>
      <div className="panel overflow-x-auto p-4">
        <div className="min-w-[720px]">
          <div className="ms-[12.5rem] grid text-center text-[11px] text-ink-faint" style={{ gridTemplateColumns: `repeat(${days}, 1fr)` }}>
            {dayLabels.map((d) => <span key={d.toISOString()}>{new Intl.DateTimeFormat(locale, { weekday: "short", day: "numeric" }).format(d)}</span>)}
          </div>
          {v.cars.flatMap((c) => Array.from({ length: c.fleet }, (_, i) => i + 1).map((unit) => (
            <div key={`${c.listing.id}-${unit}`} className="mt-2 flex items-center gap-2">
              <Link href={`/account/listings/${c.listing.id}/car-rental`} className="w-48 shrink-0 truncate text-sm font-medium hover:text-cobalt">
                {c.listing.title}{c.fleet > 1 ? ` · #${unit}` : ""}
              </Link>
              <div className="relative h-8 flex-1 rounded bg-canvas">
                {c.blocks.filter((b) => b.unit == null || b.unit === unit).map((b) => (
                  <span key={b.id} title={b.reason ?? t("blocked")} className="absolute inset-y-1 rounded bg-ink/15"
                        style={{ insetInlineStart: `${pos(b.start)}%`, width: `${pos(b.end) - pos(b.start)}%` }} />
                ))}
                {c.rentals.filter((r) => r.unit === unit).map((r) => (
                  <Link key={r.id} href={`/account/car-rentals?id=${r.id}`} title={`${r.code} · ${r.renter}`}
                        className={`absolute inset-y-1 truncate rounded px-1.5 text-[11px] leading-6 ${r.status === "active" ? "bg-cobalt text-on-cobalt" : "bg-trust text-white"}`}
                        style={{ insetInlineStart: `${pos(r.start)}%`, width: `${Math.max(2, pos(r.end) - pos(r.start))}%` }}>
                    {r.renter}
                  </Link>
                ))}
              </div>
            </div>
          )))}
        </div>
      </div>
      <p className="inline-flex items-center gap-2 text-xs text-ink-soft"><CreditCard size={14} /> {t("fleetHint")}</p>
    </div>
  );
}
