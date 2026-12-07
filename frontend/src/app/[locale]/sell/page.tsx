"use client";

import { useQuery } from "@tanstack/react-query";
import { useLocale, useTranslations } from "next-intl";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useState } from "react";
import { Download, PencilLine } from "lucide-react";
import { AssistantPanel } from "@/components/sell/AssistantPanel";
import { ImportPanel, type ImportChoice } from "@/components/sell/ImportPanel";
import { DynamicForm } from "@/components/DynamicForm";
import { PhotoUploader, type UploadedPhoto } from "@/components/PhotoUploader";
import { Link, useRouter } from "@/i18n/routing";
import { api, ApiError, newClientId } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useWorkspace } from "@/lib/workspace";
import { LocationPicker, type PinValue } from "@/components/sell/LocationPicker";
import { toMinor } from "@/lib/format";
import { useSiteConfig } from "@/lib/site";
import type { Category, CategorySchema, Listing, Location } from "@/lib/types";

const STEPS = 4;

export default function SellPageWrapper() {
  return <Suspense fallback={<div className="container-page py-16"><div className="skeleton h-64" /></div>}><SellPage /></Suspense>;
}

const RENT_PERIODS = ["day", "week", "month", "year"] as const;
const SALARY_PERIODS = ["hour", "month", "year"] as const;
type RentPeriod = (typeof RENT_PERIODS)[number] | (typeof SALARY_PERIODS)[number];

function SellPage() {
  const t = useTranslations("sell");
  const ttx = useTranslations("tx");
  const te = useTranslations("errors");
  const locale = useLocale();
  const router = useRouter();
  const { session, ready } = useAuth();
  const { flag } = useSiteConfig();

  const [step, setStep] = useState(1);
  const [categoryId, setCategoryId] = useState<string | null>(null);
  const [tx, setTx] = useState<string | null>(null);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [price, setPrice] = useState("");
  const [currency, setCurrency] = useState("EUR");
  const [rentPeriod, setRentPeriod] = useState<RentPeriod | null>(null);
  const [attrs, setAttrs] = useState<Record<string, unknown>>({});
  const [locQuery, setLocQuery] = useState("");
  const [location, setLocation] = useState<Location | null>(null);
  const [photos, setPhotos] = useState<UploadedPhoto[]>([]);
  const [cover, setCover] = useState<string | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [draftKey] = useState(newClientId); // one idempotency key per draft → double-click never creates two
  const [listingId, setListingId] = useState<string | null>(null); // after the first save we PATCH, not re-create
  const sp = useSearchParams();
  const [start, setStart] = useState<"choose" | "import" | "form">(sp.get("import") ? "import" : "choose");
  const [source, setSource] = useState<string | null>(null);
  const [pin, setPin] = useState<PinValue>({ point: null, precision: "approximate", street: "", building: "" });
  const ti = useTranslations("import");

  async function applyImport(c: ImportChoice) {
    const p = c.preview;
    if (p.category) { setCategoryId(p.category.id); setTx(p.transaction_type); }
    setTitle(((c.useSuggestedTitle ? p.suggested_title : p.title) ?? p.title ?? "").slice(0, 120));
    setDescription(p.description ?? p.suggested_description ?? "");
    if (p.price) { setCurrency(p.price.currency); setPrice(String(p.price.amount_minor / 100)); }
    setAttrs(p.attributes);
    if (p.location) setLocation({ id: p.location.id, path: p.location.path, name: p.location.name } as Location);
    if (p.point) setPin((v) => ({ ...v, point: p.point ?? null }));
    setSource(p.source.url ?? null);
    setStart("form");
    setStep(p.category ? 2 : 1);
    if (c.images.length) {
      const queued = await api<{ items: { asset_id: string; source: string }[] }>("/v1/media/import", { method: "POST", body: { urls: c.images } })
        .catch(() => ({ items: [] }));
      const items: UploadedPhoto[] = queued.items.map((i) => ({ assetId: i.asset_id, previewUrl: i.source, status: "uploading" as const }));
      setPhotos(items);
      // the worker copies them in the background; flip each to done once it is processed
      for (let round = 0; round < 30 && items.some((i) => i.status === "uploading"); round++) {
        await new Promise((r) => setTimeout(r, 1500));
        await Promise.all(items.filter((i) => i.status === "uploading").map(async (i) => {
          const a = await api<{ status: string }>(`/v1/media/${i.assetId}`).catch(() => null);
          if (a?.status === "ready" || a?.status === "processing") i.status = a.status === "ready" ? "done" : "uploading";
          if (a?.status === "rejected") i.status = "failed";
        }));
        setPhotos([...items]);
      }
    }
  }

  useEffect(() => {
    if (ready && !session) router.replace({ pathname: "/login", query: { next: "/sell" } });
  }, [ready, session, router]);

  const categories = useQuery({ queryKey: ["categories", locale], queryFn: () => api<Category[]>("/v1/catalog/categories", { locale }) });
  const category = categories.data?.find((c) => c.id === categoryId);
  const schema = useQuery({
    queryKey: ["schema", categoryId],
    queryFn: () => api<CategorySchema>(`/v1/catalog/categories/${categoryId}/schema`, { locale }),
    enabled: Boolean(categoryId),
  });
  const ui = tx ? schema.data?.ui_schema.by_transaction_type[tx] : undefined;
  const places = useQuery({
    queryKey: ["loc", locQuery],
    queryFn: () => api<Location[]>("/v1/geo/locations", { query: { q: locQuery, limit: 8 }, locale }),
    enabled: locQuery.length >= 2 && !location,
  });
  const leaves = useMemo(() => (categories.data ?? []).filter((c) => c.is_leaf), [categories.data]);
  const isRent = tx === "rent_long" || tx === "rent_short";
  const isJob = tx === "job";
  const periods: readonly RentPeriod[] = isJob ? SALARY_PERIODS : RENT_PERIODS;
  const period = isRent || isJob ? rentPeriod ?? (tx === "rent_short" ? "day" : "month") : "once";

  async function save(publish: boolean) {
    setBusy(true);
    setErrors({});
    setMessage(null);
    try {
      const body = {
        category_id: categoryId, transaction_type: tx, title, description, original_locale: locale,
        price: { amount: price ? toMinor(price, currency) : null, currency, period },
        location: location ? {
          location_id: location.id,
          precision: pin.point ? pin.precision : "area",
          ...(pin.point ?? {}),
          address: Object.fromEntries(Object.entries({ street: pin.street.trim(), building: pin.building.trim() }).filter(([, v]) => v)),
        } : null,
        attributes: attrs,
        ...(source && !listingId ? { source_url: source, import_attested: true } : {}),
      };
      let id = listingId;
      if (id) {
        const { category_id: _c, transaction_type: _t, original_locale: _l, ...patch } = body;
        await api<Listing>(`/v1/listings/${id}`, { method: "PATCH", body: { ...patch, location: patch.location ?? undefined } });
      } else {
        id = (await api<Listing>("/v1/listings", { method: "POST", body, idempotencyKey: draftKey })).id;
        setListingId(id);
      }
      const listing = { id };
      const ready = photos.filter((p) => p.status === "done").map((p) => p.assetId);
      if (ready.length) {
        await api(`/v1/listings/${listing.id}/media`, { method: "PUT", body: { asset_ids: ready, cover_asset_id: cover ?? ready[0] } });
      }
      if (!publish) return router.push("/account/listings");
      const live = await api<Listing>(`/v1/listings/${listing.id}/publish`, { method: "POST" });
      setMessage(live.status === "active" ? t("published") : t("inReview"));
      if (live.status === "active") router.push(`/l/${live.public_code}`);
    } catch (e) {
      if (e instanceof ApiError) {
        setErrors(e.fieldErrors());
        setMessage(e.problem.code === "contact_unverified" ? t("verifyFirst")
          : e.problem.code === "photo_limit" ? t("photoLimitSave") : e.problem.title);
      } else setMessage(te("generic"));
    } finally {
      setBusy(false);
    }
  }

  return (
    start !== "form" ? (
      <div className="container-page max-w-3xl py-8 sm:py-12">
        <h1 className="text-[32px] font-bold sm:text-[40px]">{t("title")}</h1>
        <PublishingAs />
        {start === "choose" ? (
          <div className="mt-6 grid gap-4 sm:grid-cols-2">
            <button type="button" onClick={() => setStart("import")} className="card flex flex-col items-start gap-3 p-6 text-start transition-shadow hover:shadow-[var(--shadow-float)]">
              <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-cobalt text-on-cobalt"><Download size={22} /></span>
              <span className="text-lg font-bold">{ti("startImport")}</span>
              <span className="text-ink-soft">{ti("startImportBody")}</span>
            </button>
            <button type="button" onClick={() => setStart("form")} className="card flex flex-col items-start gap-3 p-6 text-start transition-shadow hover:shadow-[var(--shadow-float)]">
              <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-ink text-on-ink"><PencilLine size={22} /></span>
              <span className="text-lg font-bold">{ti("startScratch")}</span>
              <span className="text-ink-soft">{ti("startScratchBody")}</span>
            </button>
          </div>
        ) : (
          <div className="card mt-6 p-6 sm:p-8"><ImportPanel onUse={(c) => void applyImport(c)} onCancel={() => setStart("form")} /></div>
        )}
      </div>
    ) : (
    <div className={`container-page py-8 ${step >= 2 && categoryId ? "max-w-6xl" : "max-w-3xl"}`}>
      <p className="text-sm font-medium text-ink-soft">{t("step", { n: step, total: STEPS })}</p>
      <h1 className="mt-1 text-[32px] font-bold">{t("title")}</h1>
      <PublishingAs />
      <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-line">
        <div className="h-full rounded-full bg-cobalt transition-all" style={{ width: `${(step / STEPS) * 100}%` }} />
      </div>
      <div className={step >= 2 && categoryId ? "mt-6 grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_340px]" : ""}>
      <div className="card mt-6 p-6 sm:p-8 lg:mt-0">
        {step === 1 && (
          <div className="space-y-6">
            <h2 className="text-xl font-bold">{t("category")}</h2>
            <div className="grid gap-2 sm:grid-cols-2">
              {leaves.map((c) => (
                <button key={c.id} type="button" onClick={() => { setCategoryId(c.id); setTx(c.transaction_types[0] ?? null); setAttrs({}); }}
                        className={`chip h-12 justify-start px-4 ${categoryId === c.id ? "chip-on" : ""}`}>{c.name}</button>
              ))}
            </div>
            {category && (
              <>
                <h2 className="text-xl font-bold">{t("transaction")}</h2>
                <div className="flex flex-wrap gap-2">
                  {category.transaction_types.filter((k) => k !== "rent_short" || category.sector_key !== "real_estate" || flag("short_term_booking")).map((k) => (
                    <button key={k} type="button" onClick={() => { setTx(k); setRentPeriod(null); }} className={`chip h-11 px-5 ${tx === k ? "chip-on" : ""}`}>{ttx(k)}</button>
                  ))}
                </div>
              </>
            )}
          </div>
        )}

        {step === 2 && ui && (
          <div className="space-y-6">
            <div>
              <label className="label" htmlFor="title">{t("listingTitle")}</label>
              <input id="title" className="field" value={title} maxLength={120} onChange={(e) => setTitle(e.target.value)}
                     placeholder={isJob ? t("jobTitlePlaceholder") : undefined} />
            </div>
            <div className="grid grid-cols-[1fr_120px] gap-2">
              <div>
                <label className="label" htmlFor="price">{isJob ? t("salary") : t("price")}</label>
                <input id="price" className="field" inputMode="decimal" value={price} onChange={(e) => setPrice(e.target.value)} />
              </div>
              <div>
                <label className="label" htmlFor="cur">{t("currency")}</label>
                <select id="cur" className="field" value={currency} onChange={(e) => setCurrency(e.target.value)}>
                  <option>EUR</option><option>ALL</option><option>USD</option>
                </select>
              </div>
            </div>
            {(isRent || isJob) && (
              <div>
                <p className="label">{isJob ? t("salaryPeriod") : t("rentPeriod")}</p>
                <div className="flex flex-wrap gap-2" role="radiogroup" aria-label={isJob ? t("salaryPeriod") : t("rentPeriod")}>
                  {periods.map((p) => (
                    <button key={p} type="button" role="radio" aria-checked={period === p} onClick={() => setRentPeriod(p)}
                            className={`chip h-11 px-5 ${period === p ? "chip-on" : ""}`}>{t(`rentPeriods.${p}`)}</button>
                  ))}
                </div>
                <p className="mt-1.5 text-sm text-ink-faint">{isJob ? t("salaryHint") : t("rentPeriodHint")}</p>
              </div>
            )}
            <DynamicForm ui={ui} values={attrs} onChange={setAttrs} errors={errors} locale={locale} />
            <div>
              <label className="label" htmlFor="desc">{t("description")}</label>
              <textarea id="desc" className="field h-36 py-3" value={description} maxLength={8000} onChange={(e) => setDescription(e.target.value)} />
            </div>
          </div>
        )}

        {step === 3 && (
          <div className="space-y-3">
            <h2 className="text-xl font-bold">{t("where")}</h2>
            {location ? (
              <>
                <button type="button" className="chip chip-on h-11 px-4" onClick={() => { setLocation(null); setLocQuery(""); }}>{location.name} ×</button>
                <p className="text-sm text-ink-soft">{t("loc.intro")}</p>
                <LocationPicker value={pin} onChange={setPin}
                                center={location.lat != null && location.lng != null ? { lat: location.lat, lng: location.lng } : null} />
              </>
            ) : (
              <>
                <input className="field" value={locQuery} onChange={(e) => setLocQuery(e.target.value)} placeholder="Tiranë, Blloku, Durrës…" autoFocus />
                <ul className="divide-y divide-line">
                  {(places.data ?? []).map((p) => (
                    <li key={p.id}>
                      <button type="button" className="w-full py-2.5 text-start hover:text-brand" onClick={() => setLocation(p)}>
                        {p.name} <span className="text-sm text-ink-faint">{p.path.split(".").slice(1, -1).join(" · ")}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </div>
        )}

        {step === 4 && (
          <div className="space-y-3">
            <h2 className="text-xl font-bold">{t("photos")}</h2>
            <PhotoUploader photos={photos} onChange={setPhotos} cover={cover} onCover={setCover} />
          </div>
        )}

        {message && <p className="mt-6 rounded-xl bg-brand-tint p-3 text-sm" role="status">{message}</p>}

        <div className="mt-8 flex flex-wrap items-center gap-2">
          {step > 1 && <button type="button" className="btn-ghost" onClick={() => setStep(step - 1)}>{t("back")}</button>}
          <span className="me-auto" />
          {step < STEPS ? (
            <button type="button" className="btn-primary" disabled={(step === 1 && !(categoryId && tx)) || (step === 2 && title.length < 5)}
                    onClick={() => setStep(step + 1)}>{t("next")}</button>
          ) : (
            <>
              <button type="button" className="btn-outline" disabled={busy} onClick={() => void save(false)}>{t("saveDraft")}</button>
              <button type="button" className="btn-primary" disabled={busy || !location} onClick={() => void save(true)}>{t("publish")}</button>
            </>
          )}
        </div>
      </div>
      {step >= 2 && categoryId && (
        <div className="lg:sticky lg:top-24">
          <AssistantPanel
            draft={{ category_id: categoryId, transaction_type: tx, title, description, attributes: attrs,
                     price_amount: price ? toMinor(price, currency) : null, price_currency: currency,
                     location_id: location?.id ?? null, photos: photos.filter((ph) => ph.status === "done").length }}
            onTitle={setTitle} onDescription={setDescription} />
        </div>
      )}
      </div>
      <p className="mt-4 text-center text-sm text-ink-faint"><Link href="/" className="underline">VENDII</Link></p>
    </div>
    )
  );
}

/** Who the listing will be published as: the person, or the business chosen in the dashboard. */
function PublishingAs() {
  const t = useTranslations("sell");
  const ws = useWorkspace();
  if (!ws.businesses.length) return null;
  return (
    <div className="mt-3 flex flex-wrap items-center gap-2 text-sm text-ink-soft">
      <span>{t("publishingAs")}</span>
      <span className="chip chip-on h-8 cursor-default">{ws.business?.display_name ?? ws.personalName}</span>
      <button type="button" className="font-semibold text-cobalt hover:underline"
              onClick={() => (ws.business ? ws.switchToPersonal() : ws.businesses[0] && ws.switchToBusiness(ws.businesses[0].account_id))}>
        {ws.business ? t("publishPersonally") : t("publishAsBusiness", { name: ws.businesses[0]?.display_name ?? "" })}
      </button>
    </div>
  );
}
