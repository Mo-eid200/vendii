"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, BedDouble, CalendarRange, Check, Eye, Hotel, Link2, Loader2, Pencil, Plus, Trash2, X } from "lucide-react";
import { useParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { CalendarFeed } from "@/components/go/CalendarFeed";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { formatMoney, fromMinor, toMinor } from "@/lib/format";
import {
  addDays, AMENITIES, BED_TYPES, type BedType, type Calendar, type Cancellation, fmtDay, PROPERTY_TYPES, type PropertyType,
  ROOM_AMENITIES, ROOM_KINDS, type Room, type RoomKind, type Setup, STARRED, todayIn,
} from "@/lib/stays";

const ERRORS = new Set(["rooms_in_use", "not_for_stays", "bad_dates", "bad_media", "failed"]);
const LANGS = ["en", "sq", "it", "ar", "de", "fr", "es", "el", "tr", "ru", "sr", "mk"];
type Tab = "property" | "rooms" | "calendar";

function useErr() {
  const t = useTranslations("stays.setup");
  return (err: unknown) => {
    const c = err instanceof ApiError ? err.problem.code : null;
    return c && ERRORS.has(c) ? t(`errors.${c}`) : err instanceof ApiError ? err.problem.title : t("errors.failed");
  };
}

/**
 * Running a place on Stays: what kind of place it is and its house terms, its room types (each with its beds, guests,
 * prices and how many identical rooms), and a calendar to set seasonal prices, close dates and take rooms out of sale.
 */
export default function StaySetupPage() {
  const { id } = useParams<{ id: string }>();
  const t = useTranslations("stays.setup");
  const [tab, setTab] = useState<Tab>("property");
  const q = useQuery({ queryKey: ["stay-setup", id], queryFn: () => api<Setup>(`/v1/listings/${id}/stay`), retry: false });
  useEffect(() => { if (q.data && q.data.property.custom && q.data.rooms.length === 0) setTab("rooms"); }, [q.data]);
  if (q.isLoading) return <div className="space-y-3"><div className="skeleton h-16" /><div className="skeleton h-96" /></div>;
  if (!q.data) return <p className="panel p-6 text-ink-soft">{t("notFound")}</p>;
  const ready = q.data.rooms.some((r) => r.active);
  return (
    <div className="space-y-6">
      <Link href="/account/listings" className="inline-flex items-center gap-1.5 text-sm text-ink-soft hover:text-ink"><ArrowLeft size={15} className="rtl:rotate-180" /> {t("back")}</Link>
      <div className="flex flex-wrap items-start gap-3">
        <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-book text-on-book"><Hotel size={22} /></span>
        <div className="me-auto"><h1 className="text-[28px] font-bold leading-tight">{t("title")}</h1><p className="text-ink-soft">{t("subtitle")}</p></div>
        <span className={`inline-flex h-8 items-center gap-1.5 rounded-full px-3 text-sm font-semibold ${ready && q.data.property.enabled ? "bg-trust-tint text-trust" : "bg-signal-tint text-ink"}`}>
          {ready && q.data.property.enabled ? <><Check size={15} /> {t("live")}</> : t("notLive")}
        </span>
      </div>
      {!ready && <p className="rounded-2xl bg-book-tint p-4 text-sm"><b>{t("startTitle")}</b> {t("startHint")}</p>}
      <div className="flex flex-wrap gap-2" role="tablist">
        {(["property", "rooms", "calendar"] as const).map((k) => (
          <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => setTab(k)} className={`chip h-9 ${tab === k ? "chip-on" : ""}`}>
            {k === "property" ? <Hotel size={15} /> : k === "rooms" ? <BedDouble size={15} /> : <CalendarRange size={15} />} {t(`tabs.${k}`)}
            {k === "rooms" && <span className="tabular opacity-70">{q.data!.rooms.length}</span>}
          </button>
        ))}
      </div>
      {tab === "property" && <PropertyForm setup={q.data} />}
      {tab === "rooms" && <Rooms setup={q.data} />}
      {tab === "calendar" && (q.data.rooms.length ? <><CalendarView setup={q.data} /><Feeds setup={q.data} /></> : <p className="panel p-6 text-ink-soft">{t("calendarNeedsRooms")}</p>)}
    </div>
  );
}

/** A private calendar address per room type, for Booking.com, Airbnb or the host's own calendar. */
function Feeds({ setup }: { setup: Setup }) {
  const t = useTranslations("goCalendar");
  const qc = useQueryClient();
  async function rotate(roomId: string, off: boolean) {
    const out = await api<Setup>(`/v1/listings/${setup.listing_id}/stay/rooms/${roomId}/calendar`, { method: "POST", query: { off } });
    qc.setQueryData(["stay-setup", setup.listing_id], out);
  }
  return (
    <section className="panel space-y-4 p-5 sm:p-6">
      <h2 className="inline-flex items-center gap-1.5 text-lg font-semibold"><Link2 size={18} className="text-book" /> {t("title")}</h2>
      <p className="text-sm text-ink-soft">{t("hintStay")}</p>
      <ul className="divide-y divide-line">
        {setup.rooms.map((r) => (
          <li key={r.id} className="py-3 first:pt-0 last:pb-0">
            <CalendarFeed path="stays" token={r.ical_token} label={r.name} onRotate={(off) => rotate(r.id, off)} />
          </li>
        ))}
      </ul>
      <p className="text-xs text-ink-soft">{t("private")}</p>
    </section>
  );
}

// --- the place -----------------------------------------------------------------------------------------------------

function PropertyForm({ setup }: { setup: Setup }) {
  const t = useTranslations("stays.setup");
  const ts = useTranslations("stays");
  const locale = useLocale();
  const qc = useQueryClient();
  const err = useErr();
  const cur = setup.currency;
  const p = setup.property;
  const m = (v: number | null) => (v == null ? "" : fromMinor(v, cur));
  const [f, setF] = useState(() => ({
    enabled: p.enabled, property_type: p.property_type, stars: p.stars ? String(p.stars) : "", check_in_from: p.check_in_from ?? "14:00",
    check_in_until: p.check_in_until ?? "", check_out_until: p.check_out_until ?? "11:00", instant_book: p.instant_book,
    respond_hours: String(p.respond_hours), payment_methods: p.payment_methods, cancellation: p.cancellation,
    notice_days: String(p.notice_days), horizon_days: String(p.horizon_days), weekly_discount_pct: String(p.weekly_discount_pct),
    monthly_discount_pct: String(p.monthly_discount_pct), cleaning_fee: m(p.cleaning_fee), city_tax: m(p.city_tax),
    city_tax_basis: p.city_tax_basis, deposit_amount: m(p.deposit_amount), children_allowed: p.children_allowed,
    min_checkin_age: String(p.min_checkin_age), pets: p.pets, pet_fee: m(p.pet_fee), smoking: p.smoking, parties: p.parties,
    quiet_from: p.quiet_from ?? "", quiet_until: p.quiet_until ?? "", amenities: p.amenities, languages: p.languages, rules: p.rules ?? "",
  }));
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => setSaved(false), [f]);
  const set = <K extends keyof typeof f>(k: K, v: (typeof f)[K]) => setF((x) => ({ ...x, [k]: v }));
  const money = (s: string) => (s.trim() === "" ? null : toMinor(s, cur));
  const int = (s: string, d: number) => (s.trim() === "" || Number.isNaN(Number(s)) ? d : Math.round(Number(s)));
  const toggle = (k: "amenities" | "languages" | "payment_methods", v: string) =>
    setF((x) => ({ ...x, [k]: (x[k] as string[]).includes(v) ? (x[k] as string[]).filter((y) => y !== v) : [...(x[k] as string[]), v] }));
  const langName = (l: string) => { try { return new Intl.DisplayNames([locale], { type: "language" }).of(l) ?? l; } catch { return l; } };

  async function save() {
    setBusy(true);
    setError(null);
    try {
      await api(`/v1/listings/${setup.listing_id}/stay`, {
        method: "PUT",
        body: {
          enabled: f.enabled, property_type: f.property_type, stars: STARRED.includes(f.property_type) && f.stars ? Number(f.stars) : null,
          check_in_from: f.check_in_from, check_in_until: f.check_in_until || null, check_out_until: f.check_out_until,
          instant_book: f.instant_book, respond_hours: int(f.respond_hours, 24), payment_methods: f.payment_methods,
          cancellation: f.cancellation, notice_days: int(f.notice_days, 0), horizon_days: int(f.horizon_days, 365),
          weekly_discount_pct: int(f.weekly_discount_pct, 0), monthly_discount_pct: int(f.monthly_discount_pct, 0),
          cleaning_fee: money(f.cleaning_fee), city_tax: money(f.city_tax), city_tax_basis: f.city_tax_basis,
          deposit_amount: money(f.deposit_amount), children_allowed: f.children_allowed, min_checkin_age: int(f.min_checkin_age, 18),
          pets: f.pets, pet_fee: f.pets === "yes" ? money(f.pet_fee) : null, smoking: f.smoking, parties: f.parties,
          quiet_from: f.quiet_from || null, quiet_until: f.quiet_until || null, amenities: f.amenities, languages: f.languages,
          rules: f.rules.trim() || null,
        },
      });
      await qc.invalidateQueries({ queryKey: ["stay-setup", setup.listing_id] });
      setSaved(true);
    } catch (e) {
      setError(err(e));
    } finally {
      setBusy(false);
    }
  }

  const num = (k: keyof typeof f, label: string, hint?: string, unit?: string) => (
    <label className="block">
      <span className="label">{label}{unit ? ` (${unit})` : ""}</span>
      <input className="field tabular" inputMode="decimal" value={f[k] as string} onChange={(e) => set(k, e.target.value as never)} />
      {hint && <span className="mt-1 block text-xs text-ink-soft">{hint}</span>}
    </label>
  );
  const time = (k: keyof typeof f, label: string, optional = false) => (
    <label className="block">
      <span className="label">{label}</span>
      <input type="time" step={1800} className="field tabular" required={!optional} value={f[k] as string} onChange={(e) => set(k, e.target.value as never)} />
    </label>
  );
  const check = (k: keyof typeof f, label: string, hint?: string) => (
    <label className="flex cursor-pointer items-start gap-3">
      <input type="checkbox" className="mt-1 size-4 accent-book" checked={f[k] as boolean} onChange={(e) => set(k, e.target.checked as never)} />
      <span><span className="font-medium">{label}</span>{hint && <span className="block text-xs text-ink-soft">{hint}</span>}</span>
    </label>
  );
  const head = "text-base font-bold";

  return (
    <section className="panel space-y-7 p-5 sm:p-6">
      {check("enabled", t("enabled"), t("enabledHint"))}

      <div className="space-y-4">
        <h2 className={head}>{t("place")}</h2>
        <div className="grid gap-4 sm:grid-cols-3">
          <label className="block"><span className="label">{t("type")}</span>
            <select className="field" value={f.property_type} onChange={(e) => set("property_type", e.target.value as PropertyType)}>
              {PROPERTY_TYPES.map((k) => <option key={k} value={k}>{ts(`type.${k}`)}</option>)}
            </select></label>
          {STARRED.includes(f.property_type) && (
            <label className="block"><span className="label">{t("stars")}</span>
              <select className="field" value={f.stars} onChange={(e) => set("stars", e.target.value)}>
                <option value="">{t("noStars")}</option>
                {[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{ts("starsN", { n })}</option>)}
              </select></label>
          )}
        </div>
        <div className="grid gap-4 sm:grid-cols-3">
          {time("check_in_from", t("checkInFrom"))}
          {time("check_in_until", t("checkInUntil"), true)}
          {time("check_out_until", t("checkOutUntil"))}
        </div>
      </div>

      <div className="space-y-4 border-t border-line pt-6">
        <h2 className={head}>{t("booking")}</h2>
        <div className="grid gap-4 sm:grid-cols-3">
          <label className="block"><span className="label">{t("howBooked")}</span>
            <select className="field" value={f.instant_book ? "instant" : "request"} onChange={(e) => set("instant_book", e.target.value === "instant")}>
              <option value="instant">{ts("instantConfirm")}</option><option value="request">{t("onRequest")}</option>
            </select></label>
          {!f.instant_book && num("respond_hours", t("respond"), t("respondHint"))}
          <fieldset><legend className="label">{t("payment")}</legend>
            <div className="flex flex-wrap gap-2">
              {(["card", "cash"] as const).map((pm) => (
                <label key={pm} className="chip h-10 cursor-pointer">
                  <input type="checkbox" className="size-4 accent-book" checked={f.payment_methods.includes(pm)} onChange={() => toggle("payment_methods", pm)} />
                  {t(`pay.${pm}`)}
                </label>
              ))}
            </div>
            <span className="mt-1 block text-xs text-ink-soft">{t("payHint")}</span>
          </fieldset>
          <label className="block"><span className="label">{t("cancellation")}</span>
            <select className="field" value={f.cancellation} onChange={(e) => set("cancellation", e.target.value as Cancellation)}>
              {(["flexible", "moderate", "strict"] as const).map((c) => <option key={c} value={c}>{t(`cancelOpt.${c}`)}</option>)}
            </select>
            <span className="mt-1 block text-xs text-ink-soft">{ts(`cancellationLong.${f.cancellation}`)}</span></label>
          {num("notice_days", t("notice"), t("noticeHint"))}
          {num("horizon_days", t("horizon"), t("horizonHint"))}
        </div>
      </div>

      <div className="space-y-4 border-t border-line pt-6">
        <h2 className={head}>{t("prices")}</h2>
        <div className="grid gap-4 sm:grid-cols-3">
          {num("weekly_discount_pct", t("weekly"), undefined, "%")}
          {num("monthly_discount_pct", t("monthly"), undefined, "%")}
          {num("cleaning_fee", t("cleaning"), t("cleaningHint"), cur)}
          {num("city_tax", t("cityTax"), t("cityTaxHint"), cur)}
          <label className="block"><span className="label">{t("cityTaxBasis")}</span>
            <select className="field" value={f.city_tax_basis} onChange={(e) => set("city_tax_basis", e.target.value as typeof f.city_tax_basis)}>
              {(["person_night", "room_night", "stay"] as const).map((b) => <option key={b} value={b}>{t(`basis.${b}`)}</option>)}
            </select></label>
          {num("deposit_amount", t("deposit"), t("depositHint"), cur)}
        </div>
      </div>

      <div className="space-y-4 border-t border-line pt-6">
        <h2 className={head}>{t("rules")}</h2>
        <div className="grid gap-4 sm:grid-cols-3">
          {num("min_checkin_age", t("minAge"))}
          <label className="block"><span className="label">{t("pets")}</span>
            <select className="field" value={f.pets} onChange={(e) => set("pets", e.target.value as typeof f.pets)}>
              {(["no", "yes", "on_request"] as const).map((x) => <option key={x} value={x}>{t(`petsOpt.${x}`)}</option>)}
            </select></label>
          {f.pets === "yes" && num("pet_fee", t("petFee"), undefined, cur)}
          {time("quiet_from", t("quietFrom"), true)}
          {time("quiet_until", t("quietUntil"), true)}
        </div>
        <div className="grid gap-3 sm:grid-cols-3">
          {check("children_allowed", t("children"))}
          {check("smoking", t("smoking"))}
          {check("parties", t("parties"))}
        </div>
        <label className="block"><span className="label">{t("houseRules")}</span>
          <textarea className="field" rows={3} maxLength={2000} value={f.rules} onChange={(e) => set("rules", e.target.value)} dir="auto" placeholder={t("houseRulesPlaceholder")} /></label>
      </div>

      <div className="space-y-3 border-t border-line pt-6">
        <h2 className={head}>{t("facilities")} <span className="font-normal text-ink-soft tabular">({f.amenities.length})</span></h2>
        <div className="flex flex-wrap gap-2">
          {AMENITIES.map((a) => (
            <button key={a} type="button" aria-pressed={f.amenities.includes(a)} onClick={() => toggle("amenities", a)} className={`chip h-9 ${f.amenities.includes(a) ? "chip-on" : ""}`}>
              {f.amenities.includes(a) && <Check size={13} />} {ts(`amenity.${a}`)}
            </button>
          ))}
        </div>
      </div>

      <div className="space-y-3 border-t border-line pt-6">
        <h2 className={head}>{t("languages")}</h2>
        <div className="flex flex-wrap gap-2">
          {LANGS.map((l) => (
            <button key={l} type="button" aria-pressed={f.languages.includes(l)} onClick={() => toggle("languages", l)} className={`chip h-9 ${f.languages.includes(l) ? "chip-on" : ""}`}>{langName(l)}</button>
          ))}
        </div>
      </div>

      {error && <p className="text-sm text-danger" role="alert">{error}</p>}
      <div className="flex items-center gap-3 border-t border-line pt-6">
        <button type="button" className="btn-book h-11 px-5" disabled={busy || f.payment_methods.length === 0} onClick={() => void save()}>
          {busy && <Loader2 size={16} className="animate-spin" />} {t("save")}
        </button>
        {saved && <span className="text-sm text-trust" role="status">{t("saved")}</span>}
      </div>
    </section>
  );
}

// --- room types ------------------------------------------------------------------------------------------------------

type RoomDraft = {
  name: string; kind: RoomKind; inventory: string; max_adults: string; max_children: string; included_guests: string;
  beds: { type: BedType; count: string }[]; size_m2: string; base_price: string; weekend_price: string; extra_guest_fee: string;
  child_fee: string; min_nights: string; max_nights: string; nonref_discount_pct: string; breakfast: Room["breakfast"];
  breakfast_price: string; amenities: string[]; description: string; active: boolean;
};

function draftOf(r: Room | null, cur: string): RoomDraft {
  const m = (v: number | null | undefined) => (v == null ? "" : fromMinor(v, cur));
  return {
    name: r?.name ?? "", kind: r?.kind ?? "room", inventory: String(r?.inventory ?? 1), max_adults: String(r?.max_adults ?? 2),
    max_children: String(r?.max_children ?? 0), included_guests: r?.included_guests ? String(r.included_guests) : "",
    beds: (r?.beds ?? [{ type: "double", count: 1 }]).map((b) => ({ type: b.type, count: String(b.count) })), size_m2: r?.size_m2 ? String(r.size_m2) : "",
    base_price: m(r?.base_price), weekend_price: m(r?.weekend_price), extra_guest_fee: m(r?.extra_guest_fee), child_fee: m(r?.child_fee),
    min_nights: String(r?.min_nights ?? 1), max_nights: r?.max_nights ? String(r.max_nights) : "",
    nonref_discount_pct: r?.nonref_discount_pct ? String(r.nonref_discount_pct) : "", breakfast: r?.breakfast ?? "none",
    breakfast_price: m(r?.breakfast_price), amenities: r?.amenities ?? ["private_bathroom", "wifi"], description: r?.description ?? "", active: r?.active ?? true,
  };
}

function Rooms({ setup }: { setup: Setup }) {
  const t = useTranslations("stays.setup");
  const ts = useTranslations("stays");
  const locale = useLocale();
  const qc = useQueryClient();
  const err = useErr();
  const [editing, setEditing] = useState<string | "new" | null>(setup.rooms.length ? null : "new");
  const [error, setError] = useState<string | null>(null);
  const money = (v: number) => formatMoney({ amount: v, currency: setup.currency }, locale);
  async function remove(id: string) {
    setError(null);
    try {
      await api(`/v1/listings/${setup.listing_id}/stay/rooms/${id}`, { method: "DELETE" });
      await qc.invalidateQueries({ queryKey: ["stay-setup", setup.listing_id] });
    } catch (e) { setError(err(e)); }
  }
  return (
    <section className="space-y-3">
      <ul className="space-y-3">
        {setup.rooms.map((r) => editing === r.id ? (
          <li key={r.id}><RoomForm setup={setup} room={r} onDone={() => setEditing(null)} /></li>
        ) : (
          <li key={r.id} className="panel flex flex-wrap items-center gap-4 p-4">
            <span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-book-tint text-book"><BedDouble size={20} /></span>
            <div className="min-w-0 flex-1">
              <p className="font-semibold" dir="auto">{r.name} {!r.active && <span className="ms-1 rounded-full bg-ink/5 px-2 py-0.5 text-xs text-ink-soft">{t("paused")}</span>}</p>
              <p className="text-sm text-ink-soft">{ts(`kind.${r.kind}`)} · {t("inventoryN", { n: r.inventory })} · {ts("sleeps", { n: r.max_adults + r.max_children })}</p>
            </div>
            <p className="text-end"><span className="font-bold tabular">{money(r.base_price)}</span> <span className="text-sm text-ink-soft">{ts("perNight")}</span></p>
            <div className="flex gap-1">
              <button type="button" className="btn-icon h-9 w-9" aria-label={t("edit")} onClick={() => setEditing(r.id)}><Pencil size={16} /></button>
              <button type="button" className="btn-icon h-9 w-9 text-danger" aria-label={t("remove")} onClick={() => void remove(r.id)}><Trash2 size={16} /></button>
            </div>
          </li>
        ))}
      </ul>
      {error && <p className="text-sm text-danger" role="alert">{error}</p>}
      {editing === "new" ? <RoomForm setup={setup} room={null} onDone={() => setEditing(null)} /> : (
        <button type="button" className="btn-book h-11 px-4" onClick={() => setEditing("new")}><Plus size={17} /> {t("addRoom")}</button>
      )}
      {setup.rooms.length > 0 && <p className="flex items-center gap-2 text-sm text-ink-soft"><Eye size={15} /> {t("previewHint")}</p>}
    </section>
  );
}

function RoomForm({ setup, room, onDone }: { setup: Setup; room: Room | null; onDone: () => void }) {
  const t = useTranslations("stays.setup");
  const ts = useTranslations("stays");
  const qc = useQueryClient();
  const err = useErr();
  const cur = setup.currency;
  const [f, setF] = useState<RoomDraft>(() => draftOf(room, cur));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = <K extends keyof RoomDraft>(k: K, v: RoomDraft[K]) => setF((x) => ({ ...x, [k]: v }));
  const money = (s: string) => (s.trim() === "" ? null : toMinor(s, cur));
  const int = (s: string) => (s.trim() === "" || Number.isNaN(Number(s)) ? null : Math.round(Number(s)));

  async function save() {
    const base = money(f.base_price);
    if (!f.name.trim() || base == null) { setError(t("errors.roomRequired")); return; }
    setBusy(true);
    setError(null);
    const body = {
      name: f.name.trim(), kind: f.kind, inventory: int(f.inventory) ?? 1, max_adults: int(f.max_adults) ?? 2, max_children: int(f.max_children) ?? 0,
      included_guests: int(f.included_guests), beds: f.beds.filter((b) => int(b.count)).map((b) => ({ type: b.type, count: int(b.count) ?? 1 })),
      size_m2: int(f.size_m2), base_price: base, weekend_price: money(f.weekend_price), extra_guest_fee: money(f.extra_guest_fee),
      child_fee: money(f.child_fee), min_nights: int(f.min_nights) ?? 1, max_nights: int(f.max_nights), nonref_discount_pct: int(f.nonref_discount_pct),
      breakfast: f.breakfast, breakfast_price: f.breakfast === "optional" ? money(f.breakfast_price) : null, amenities: f.amenities,
      photo_ids: room ? [] : [], description: f.description.trim() || null, active: f.active, sort_order: room?.sort_order ?? setup.rooms.length,
    };
    try {
      await api(room ? `/v1/listings/${setup.listing_id}/stay/rooms/${room.id}` : `/v1/listings/${setup.listing_id}/stay/rooms`, { method: room ? "PUT" : "POST", body });
      await qc.invalidateQueries({ queryKey: ["stay-setup", setup.listing_id] });
      onDone();
    } catch (e) {
      setError(err(e));
      setBusy(false);
    }
  }
  const num = (k: keyof RoomDraft, label: string, hint?: string, unit?: string) => (
    <label className="block">
      <span className="label">{label}{unit ? ` (${unit})` : ""}</span>
      <input className="field tabular" inputMode="decimal" value={f[k] as string} onChange={(e) => set(k, e.target.value as never)} />
      {hint && <span className="mt-1 block text-xs text-ink-soft">{hint}</span>}
    </label>
  );
  return (
    <div className="panel space-y-5 p-5 ring-2 ring-book/40 sm:p-6">
      <div className="flex items-center gap-2">
        <h2 className="me-auto text-lg font-bold">{room ? t("editRoom") : t("newRoom")}</h2>
        <button type="button" className="btn-icon h-9 w-9" aria-label={t("close")} onClick={onDone}><X size={18} /></button>
      </div>
      <div className="grid gap-4 sm:grid-cols-3">
        <label className="block sm:col-span-2"><span className="label">{t("roomName")}</span>
          <input className="field" maxLength={120} value={f.name} onChange={(e) => set("name", e.target.value)} dir="auto" placeholder={t("roomNamePlaceholder")} /></label>
        <label className="block"><span className="label">{t("roomKind")}</span>
          <select className="field" value={f.kind} onChange={(e) => set("kind", e.target.value as RoomKind)}>
            {ROOM_KINDS.map((k) => <option key={k} value={k}>{ts(`kind.${k}`)}</option>)}
          </select></label>
        {num("inventory", t("inventory"), t("inventoryHint"))}
        {f.kind !== "dorm_bed" && num("max_adults", t("maxAdults"))}
        {f.kind !== "dorm_bed" && num("max_children", t("maxChildren"))}
        {num("size_m2", t("size"), undefined, "m²")}
      </div>

      <div>
        <div className="mb-2 flex items-center gap-2">
          <p className="label mb-0">{t("beds")}</p>
          <button type="button" className="chip ms-auto h-8" disabled={f.beds.length >= 10} onClick={() => set("beds", [...f.beds, { type: "single", count: "1" }])}><Plus size={14} /> {t("addBed")}</button>
        </div>
        <ul className="space-y-2">
          {f.beds.map((b, i) => (
            <li key={i} className="grid grid-cols-[1fr_90px_auto] gap-2">
              <select className="field h-10" value={b.type} aria-label={t("bedType")} onChange={(e) => set("beds", f.beds.map((x, j) => j === i ? { ...x, type: e.target.value as BedType } : x))}>
                {BED_TYPES.map((k) => <option key={k} value={k}>{ts(`bed.${k}`)}</option>)}
              </select>
              <input className="field h-10 tabular" inputMode="numeric" aria-label={t("bedCount")} value={b.count} onChange={(e) => set("beds", f.beds.map((x, j) => j === i ? { ...x, count: e.target.value } : x))} />
              <button type="button" className="btn-icon h-10 w-10 text-danger" aria-label={t("remove")} onClick={() => set("beds", f.beds.filter((_, j) => j !== i))}><Trash2 size={16} /></button>
            </li>
          ))}
        </ul>
      </div>

      <div className="grid gap-4 border-t border-line pt-5 sm:grid-cols-3">
        {num("base_price", t("basePrice"), t("basePriceHint"), cur)}
        {num("weekend_price", t("weekendPrice"), t("weekendHint"), cur)}
        {f.kind !== "dorm_bed" && num("included_guests", t("included"), t("includedHint"))}
        {f.kind !== "dorm_bed" && num("extra_guest_fee", t("extraGuest"), t("extraGuestHint"), cur)}
        {f.kind !== "dorm_bed" && num("child_fee", t("childFee"), t("childFeeHint"), cur)}
        {num("nonref_discount_pct", t("nonref"), t("nonrefHint"), "%")}
        {num("min_nights", t("minNights"))}
        {num("max_nights", t("maxNights"), t("maxNightsHint"))}
        <label className="block"><span className="label">{t("breakfast")}</span>
          <select className="field" value={f.breakfast} onChange={(e) => set("breakfast", e.target.value as Room["breakfast"])}>
            {(["none", "included", "optional"] as const).map((b) => <option key={b} value={b}>{t(`breakfastOpt.${b}`)}</option>)}
          </select></label>
        {f.breakfast === "optional" && num("breakfast_price", t("breakfastPrice"), t("breakfastPriceHint"), cur)}
      </div>

      <div className="space-y-2 border-t border-line pt-5">
        <p className="label">{t("roomFacilities")}</p>
        <div className="flex flex-wrap gap-2">
          {ROOM_AMENITIES.map((a) => (
            <button key={a} type="button" aria-pressed={f.amenities.includes(a)} className={`chip h-8 text-sm ${f.amenities.includes(a) ? "chip-on" : ""}`}
                    onClick={() => set("amenities", f.amenities.includes(a) ? f.amenities.filter((x) => x !== a) : [...f.amenities, a])}>{ts(`roomAmenity.${a}`)}</button>
          ))}
        </div>
      </div>
      <label className="block"><span className="label">{t("roomDescription")}</span>
        <textarea className="field" rows={3} maxLength={2000} value={f.description} onChange={(e) => set("description", e.target.value)} dir="auto" /></label>
      <label className="flex cursor-pointer items-center gap-3">
        <input type="checkbox" className="size-4 accent-book" checked={f.active} onChange={(e) => set("active", e.target.checked)} />
        <span className="font-medium">{t("forSale")}</span>
      </label>
      {error && <p className="text-sm text-danger" role="alert">{error}</p>}
      <div className="flex gap-2">
        <button type="button" className="btn-book h-11 px-5" disabled={busy} onClick={() => void save()}>{busy && <Loader2 size={16} className="animate-spin" />} {t("saveRoom")}</button>
        <button type="button" className="btn-ghost h-11 px-4" onClick={onDone}>{t("cancel")}</button>
      </div>
    </div>
  );
}

// --- the calendar --------------------------------------------------------------------------------------------------

function CalendarView({ setup }: { setup: Setup }) {
  const t = useTranslations("stays.setup");
  const locale = useLocale();
  const qc = useQueryClient();
  const err = useErr();
  const today = todayIn(setup.timezone);
  const [offset, setOffset] = useState(0);
  const start = addDays(today, offset);
  const end = addDays(start, 42);
  const [roomId, setRoomId] = useState(setup.rooms[0]!.id);
  const [from, setFrom] = useState<string | null>(null);
  const [to, setTo] = useState<string | null>(null);
  const [price, setPrice] = useState("");
  const [minN, setMinN] = useState("");
  const [closed, setClosed] = useState(false);
  const [blockRooms, setBlockRooms] = useState("1");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const q = useQuery({
    queryKey: ["stay-calendar", setup.listing_id, start, end],
    queryFn: () => api<Calendar>(`/v1/listings/${setup.listing_id}/stay/calendar`, { query: { start, end } }),
  });
  const row = q.data?.rooms.find((r) => r.room.id === roomId);
  const money = (v: number) => formatMoney({ amount: v, currency: setup.currency }, locale);
  const lead = useMemo(() => (new Date(`${start}T00:00:00Z`).getUTCDay() + 6) % 7, [start]);   // weeks start on Monday
  const weekdays = useMemo(() => Array.from({ length: 7 }, (_, i) => fmtDay(addDays("2024-01-01", i), locale, { weekday: "narrow" })), [locale]);
  const lo = from && to ? (from < to ? from : to) : from;
  const hi = from && to ? (from < to ? to : from) : from;

  function pick(day: string) {
    setMsg(null);
    if (!from || (from && to)) { setFrom(day); setTo(null); } else setTo(day);
  }
  async function call(key: string, path: string, method: string, body?: unknown) {
    setBusy(key);
    setMsg(null);
    try {
      await api(path, { method, body });
      await Promise.all([qc.invalidateQueries({ queryKey: ["stay-calendar", setup.listing_id] }), qc.invalidateQueries({ queryKey: ["stay-setup", setup.listing_id] })]);
      setMsg({ ok: true, text: t("calendarSaved") });
    } catch (e) {
      setMsg({ ok: false, text: err(e) });
    } finally {
      setBusy(null);
    }
  }
  const range = lo && hi ? { start: lo, end: addDays(hi, 1) } : null;

  return (
    <section className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_340px]">
      <div className="panel space-y-4 p-4 sm:p-5">
        <div className="flex flex-wrap items-center gap-2">
          <select className="field h-10 w-auto" value={roomId} onChange={(e) => setRoomId(e.target.value)} aria-label={t("whichRoom")}>
            {setup.rooms.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
          </select>
          <div className="ms-auto flex gap-1">
            <button type="button" className="chip h-9" disabled={offset === 0} onClick={() => setOffset((o) => Math.max(0, o - 42))}>{t("earlier")}</button>
            <button type="button" className="chip h-9" disabled={offset >= 336} onClick={() => setOffset((o) => o + 42)}>{t("later")}</button>
          </div>
        </div>
        <p className="text-sm text-ink-soft">{t("calendarHint")}</p>
        {q.isLoading || !row ? <div className="skeleton h-80" /> : (
          <div>
            <div className="grid grid-cols-7 gap-1 pb-1 text-center text-xs font-semibold text-ink-soft">{weekdays.map((w, i) => <span key={i}>{w}</span>)}</div>
            <div className="grid grid-cols-7 gap-1">
              {Array.from({ length: lead }, (_, i) => <span key={`x${i}`} />)}
              {row.days.map((d) => {
                const sel = lo && hi && d.date >= lo && d.date <= hi;
                const full = d.free === 0;
                return (
                  <button key={d.date} type="button" onClick={() => pick(d.date)} aria-pressed={Boolean(sel)}
                          className={`relative flex min-h-16 flex-col items-start rounded-lg p-1.5 text-start text-xs ring-1 transition ${sel ? "bg-book text-on-book ring-book" : d.closed ? "bg-ink/5 text-ink-faint ring-line [background-image:repeating-linear-gradient(135deg,transparent_0_6px,rgb(0_0_0/0.05)_6px_8px)]" : full ? "bg-danger/10 ring-danger/30" : "ring-line hover:ring-book"}`}>
                    <span className="font-bold tabular">{fmtDay(d.date, locale, { day: "numeric" })}{d.date.endsWith("-01") ? ` ${fmtDay(d.date, locale, { month: "short" })}` : ""}</span>
                    <span className={`mt-auto font-semibold tabular ${d.seasonal && !sel ? "text-book" : ""}`}>{money(d.price)}</span>
                    <span className={`tabular ${sel ? "" : "text-ink-soft"}`}>{d.closed ? t("closed") : t("freeN", { n: d.free })}</span>
                  </button>
                );
              })}
            </div>
            <div className="mt-3 flex flex-wrap gap-4 text-xs text-ink-soft">
              <span className="inline-flex items-center gap-1.5"><span className="h-3 w-3 rounded bg-danger/30" /> {t("legendFull")}</span>
              <span className="inline-flex items-center gap-1.5"><span className="h-3 w-3 rounded bg-ink/20" /> {t("legendClosed")}</span>
              <span className="inline-flex items-center gap-1.5"><span className="h-3 w-3 rounded bg-book" /> {t("legendSeasonal")}</span>
            </div>
          </div>
        )}
      </div>

      <div className="space-y-4">
        <div className="panel space-y-3 p-4 sm:p-5">
          <h2 className="font-bold">{t("setDates")}</h2>
          <p className="text-sm tabular">{lo ? `${fmtDay(lo, locale)}${hi && hi !== lo ? ` – ${fmtDay(hi, locale)}` : ""}` : <span className="text-ink-soft">{t("pickDays")}</span>}</p>
          <label className="block"><span className="label">{t("nightPrice")} ({setup.currency})</span>
            <input className="field tabular" inputMode="decimal" value={price} onChange={(e) => setPrice(e.target.value)} placeholder={t("keepPrice")} /></label>
          <label className="block"><span className="label">{t("minNights")}</span>
            <input className="field tabular" inputMode="numeric" value={minN} onChange={(e) => setMinN(e.target.value)} placeholder={t("keepMin")} /></label>
          <label className="flex cursor-pointer items-center gap-3 text-sm"><input type="checkbox" className="size-4 accent-book" checked={closed} onChange={(e) => setClosed(e.target.checked)} /> {t("closeDates")}</label>
          <button type="button" className="btn-book h-10 w-full" disabled={!range || busy !== null}
                  onClick={() => range && void call("rates", `/v1/listings/${setup.listing_id}/stay/rates`, "PUT", {
                    room_type_id: roomId, ...range, price: price.trim() ? toMinor(price, setup.currency) : null,
                    min_nights: minN.trim() ? Number(minN) : null, closed })}>
            {busy === "rates" && <Loader2 size={15} className="animate-spin" />} {t("applyDates")}
          </button>
        </div>
        <div className="panel space-y-3 p-4 sm:p-5">
          <h2 className="font-bold">{t("block")}</h2>
          <p className="text-sm text-ink-soft">{t("blockHint")}</p>
          <div className="grid grid-cols-[90px_1fr] gap-2">
            <input className="field tabular" inputMode="numeric" value={blockRooms} onChange={(e) => setBlockRooms(e.target.value)} aria-label={t("blockRooms")} />
            <input className="field" maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} placeholder={t("reason")} dir="auto" />
          </div>
          <button type="button" className="btn-ghost h-10 w-full ring-1 ring-line" disabled={!range || busy !== null}
                  onClick={() => range && void call("block", `/v1/listings/${setup.listing_id}/stay/blocks`, "POST", { room_type_id: roomId, ...range, rooms: Number(blockRooms) || 1, reason: reason.trim() || null })}>
            {busy === "block" && <Loader2 size={15} className="animate-spin" />} {t("addBlock")}
          </button>
          {(q.data?.blocks ?? []).filter((b) => b.room_type_id === roomId).length > 0 && (
            <ul className="space-y-1.5 border-t border-line pt-3 text-sm">
              {q.data!.blocks.filter((b) => b.room_type_id === roomId).map((b) => (
                <li key={b.id} className="flex items-center gap-2">
                  <span className="tabular">{fmtDay(b.start, locale, { day: "numeric", month: "short" })} – {fmtDay(addDays(b.end, -1), locale, { day: "numeric", month: "short" })}</span>
                  <span className="truncate text-ink-soft">× {b.rooms}{b.reason ? ` · ${b.reason}` : ""}</span>
                  <button type="button" className="btn-icon ms-auto h-8 w-8 text-danger" aria-label={t("remove")}
                          onClick={() => void call(`unblock-${b.id}`, `/v1/listings/${setup.listing_id}/stay/blocks/${b.id}`, "DELETE")}><Trash2 size={15} /></button>
                </li>
              ))}
            </ul>
          )}
        </div>
        {msg && <p className={`text-sm ${msg.ok ? "text-trust" : "text-danger"}`} role={msg.ok ? "status" : "alert"}>{msg.text}</p>}
      </div>
    </section>
  );
}
