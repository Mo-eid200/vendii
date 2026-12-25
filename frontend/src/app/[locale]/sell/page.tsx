"use client";

import { useQuery } from "@tanstack/react-query";
import { useFormatter, useLocale, useTranslations } from "next-intl";
import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { AlertCircle, ArrowRight, BedDouble, BriefcaseBusiness, Car, Check, ChevronDown, Download, House, PencilLine, Rocket, Sparkles, Trash2 } from "lucide-react";
import { GoBadge } from "@/components/GoBadge";
import { Logo } from "@/components/Logo";
import { AssistantPanel } from "@/components/sell/AssistantPanel";
import { ContactChoice, useContactReady, type Contact } from "@/components/sell/ContactChoice";
import { ImportPanel, type ImportChoice } from "@/components/sell/ImportPanel";
import { LocationPicker, type PinValue } from "@/components/sell/LocationPicker";
import { OtpVerify } from "@/components/account/OtpVerify";
import { PriceRange } from "@/components/sell/PriceRange";
import { cleanScreening, ScreeningEditor, type ScreeningQuestion } from "@/components/sell/ScreeningEditor";
import { HireAbroad, WORK_AUTH_KEY } from "@/components/sell/HireAbroad";
import { EMPTY_CHOICE, resolveDeal, TypePicker, type Period, type TypeChoice } from "@/components/sell/TypePicker";
import { DynamicForm } from "@/components/DynamicForm";
import { PhotoUploader, uploadListingPhoto, usePhotoAllowance, type UploadedPhoto } from "@/components/PhotoUploader";
import { VideoUploader, type UploadedVideo } from "@/components/VideoUploader";
import { EMPTY_SELECTION, localQuote, PromoPicker, PromoSummary, selectionItems, type PromoOffer, type PromoSelection } from "@/components/promote/PromoPicker";
import { Link, useRouter } from "@/i18n/routing";
import { api, ApiError, newClientId } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useWorkspace } from "@/lib/workspace";
import { SUPERSEDED } from "@/lib/attributes";
import { formatMoney, fromMinor, pick, toMinor } from "@/lib/format";
import { useSiteConfig } from "@/lib/site";
import type { Category, CategorySchema, Listing, ListingCard, Location } from "@/lib/types";

const STEPS = 4;
const SALARY_PERIODS = ["hour", "month", "year"] as const;
type SalaryPeriod = (typeof SALARY_PERIODS)[number];

export default function SellPageWrapper() {
  return <Suspense fallback={<div className="container-page py-16"><div className="skeleton h-64" /></div>}><SellPage /></Suspense>;
}

/**
 * Posting, four steps, each answer opening the next:
 *  1. what (homes, vehicles, jobs) → type → deal (sale, installments, rent per day/week/month/year)
 *  2. the details that type needs (rooms, floor, elevator, parking, finishing… / make, model, fuel, year…)
 *  3. where: pin on the map or a Google Maps link, and the usual price range for that area
 *  4. photos (cover chosen by the seller), description, one-line summary for the card, how buyers reach you
 */
function SellPage() {
  const t = useTranslations("sell");
  const ttx = useTranslations("tx");
  const te = useTranslations("errors");
  const locale = useLocale();
  const router = useRouter();
  const { session, ready } = useAuth();
  const { flag } = useSiteConfig();
  const ws = useWorkspace();

  const [step, setStep] = useState(1);
  const [choice, setChoice] = useState<TypeChoice>(EMPTY_CHOICE);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [summary, setSummary] = useState("");
  const [price, setPrice] = useState("");
  const [currency, setCurrency] = useState("EUR");
  const [salaryPeriod, setSalaryPeriod] = useState<SalaryPeriod>("month");
  const [attrs, setAttrs] = useState<Record<string, unknown>>({});
  const [locQuery, setLocQuery] = useState("");
  const [location, setLocation] = useState<Location | null>(null);
  const [photos, setPhotos] = useState<UploadedPhoto[]>([]);
  const [video, setVideo] = useState<UploadedVideo | null>(null);
  const allowance = usePhotoAllowance();
  const [cover, setCover] = useState<string | null>(null);
  const [contact, setContact] = useState<Contact>({ chat: true, phone: false, whatsapp: true });
  const [screening, setScreening] = useState<ScreeningQuestion[]>([]);
  // A person says whether they own it or broker it; a company listing carries the company's kind by itself.
  const [sellerKind, setSellerKind] = useState<SellerKind | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [showProblems, setShowProblems] = useState(false);
  const [serverProblems, setServerProblems] = useState<{ id: string; text: string }[]>([]);
  const [needVerify, setNeedVerify] = useState(false);
  const [draftKey, setDraftKey] = useState(newClientId); // one idempotency key per draft → double-click never creates two
  const [listingId, setListingId] = useState<string | null>(null); // after the first save we PATCH, not re-create
  const sp = useSearchParams();
  const [start, setStart] = useState<"choose" | "import" | "form">(sp.get("import") ? "import" : "choose");
  const [source, setSource] = useState<string | null>(null);
  const [importSheet, setImportSheet] = useState(false);   // "Import from a link" opened inside the form
  useEffect(() => {
    if (!importSheet) return;
    const close = (e: KeyboardEvent) => { if (e.key === "Escape") setImportSheet(false); };
    document.addEventListener("keydown", close);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.removeEventListener("keydown", close); document.body.style.overflow = prev; };
  }, [importSheet]);
  const [pin, setPin] = useState<PinValue>({ point: null, precision: "approximate", street: "", building: "" });
  const ti = useTranslations("import");
  // Optional: put the listing up front (level, ribbons, flash deal, social media), bought right after it goes live.
  const [promoOpen, setPromoOpen] = useState(false);
  const [needPlan, setNeedPlan] = useState(false);
  const [promo, setPromo] = useState<PromoSelection>(EMPTY_SELECTION);

  // --- the draft survives a refresh, a closed tab or a lost connection ---------------------------------
  const fmt = useFormatter();
  const storeKey = session ? `vendii.sell.drafts.${session.account_id}` : null;
  const [restored, setRestored] = useState(false);
  // Unfinished listings are offered on the first screen (continue one, delete one, or start another);
  // starting a new listing keeps the others.
  const [saved, setSaved] = useState<{ at: number; draft: SellDraft }[]>([]);
  useEffect(() => {
    if (!storeKey || restored) return;
    setRestored(true);
    if (sp.get("import") || sp.get("edit")) return;
    setSaved(readDrafts(storeKey));
  }, [storeKey, restored, sp]);

  // --- editing a listing that already exists (from "My listings": edit, or fix and resubmit) -----------
  const editId = sp.get("edit");
  const [editState, setEditState] = useState<"idle" | "loading" | "failed">(editId ? "loading" : "idle");
  useEffect(() => {
    if (!editId || !session) return;
    let gone = false;
    api<Listing>(`/v1/listings/${editId}`).then((l) => {
      if (gone) return;
      if (!(l.can_edit ?? l.is_owner)) { setEditState("failed"); return; }
      const tx = l.transaction_type as string;
      const installments = Array.isArray(l.attributes.payment_options) && (l.attributes.payment_options as unknown[]).includes("installments");
      setChoice({
        ...EMPTY_CHOICE, sector: l.sector_key, categoryId: l.category_id,
        deal: tx === "sale" ? (installments ? "installments" : "sale") : tx === "rent_long" || tx === "rent_short" ? "rent" : null,
        period: tx === "rent_long" || tx === "rent_short" ? ((l.price.period ?? (tx === "rent_short" ? "day" : "month")) as Period) : null,
      });
      setTitle(l.title); setDescription(l.description); setSummary(l.summary ?? "");
      if (l.price.currency) setCurrency(l.price.currency);
      setPrice(l.price.amount != null && l.price.currency ? fromMinor(l.price.amount, l.price.currency) : "");
      if (tx === "job" && l.price.period && (SALARY_PERIODS as readonly string[]).includes(l.price.period)) setSalaryPeriod(l.price.period as SalaryPeriod);
      setAttrs(l.attributes);
      if (l.location) {
        setLocation({ id: l.location.location_id, path: l.location.path, name: l.location.name } as Location);
        const lat = l.location.exact_lat ?? l.location.lat, lng = l.location.exact_lng ?? l.location.lng;
        setPin({
          point: lat != null && lng != null && l.location.precision !== "area" ? { lat, lng } : null,
          precision: l.location.precision === "exact" ? "exact" : "approximate",
          street: l.location.address?.street ?? "", building: l.location.address?.building ?? "",
        });
      }
      setContact(l.contact_options);
      setSellerKind(l.seller_role === "broker" ? "individual_broker" : l.seller_role === "owner" ? "owner" : null);
      if (l.screening) setScreening(l.screening.map((q) => ({ ...q, preferred: q.preferred ?? null, must: q.must ?? false })));
      const ready = l.media.filter((m) => m.status === "ready" && m.kind !== "video");
      const clip = l.media.find((m) => m.status === "ready" && m.kind === "video");
      setVideo(clip ? { assetId: clip.asset_id, previewUrl: clip.urls.poster ?? "", seconds: clip.duration_ms ? clip.duration_ms / 1000 : null, status: "done" } : null);
      setPhotos(ready.map((m) => ({ assetId: m.asset_id, previewUrl: m.urls.card_640 ?? m.urls.thumb_320 ?? Object.values(m.urls)[0] ?? "", status: "done" as const })));
      setCover(ready.find((m) => m.is_cover)?.asset_id ?? ready[0]?.asset_id ?? null);
      setListingId(l.id);
      setStart("form"); setStep(2);
      setEditState("idle");
    }).catch(() => { if (!gone) setEditState("failed"); });
    return () => { gone = true; };
  }, [editId, session]);
  function dropDraft(key: string) {
    if (storeKey) removeDraft(storeKey, key);
    setSaved((list) => list.filter((d) => d.draft.draftKey !== key));
  }
  function resumeDraft(d: SellDraft) {
    setSaved([]);
    setStart(d.start === "choose" ? "form" : d.start); setStep(d.step); setChoice(d.choice); setTitle(d.title); setDescription(d.description);
    setSummary(d.summary); setPrice(d.price); setCurrency(d.currency); setSalaryPeriod(d.salaryPeriod);
    setAttrs(d.attrs); setLocation(d.location); setCover(d.cover); setContact(d.contact); setScreening(d.screening);
    setSellerKind(d.sellerKind ?? null);
    setPin(d.pin); setSource(d.source); setDraftKey(d.draftKey); setListingId(d.listingId);
    setVideo(null);
    if (d.video) {
      const id = d.video;
      void api<{ status: string; urls: Record<string, string>; duration_ms?: number | null }>(`/v1/media/${id}`).then((a) => {
        if (a.status === "ready") setVideo({ assetId: id, previewUrl: a.urls.poster ?? "", seconds: a.duration_ms ? a.duration_ms / 1000 : null, status: "done" });
      }).catch(() => undefined);
    }
    if (d.photos.length) {
      setPhotos(d.photos.map((id) => ({ assetId: id, previewUrl: "", status: "done" as const })));
      void Promise.all(d.photos.map((id) => api<{ urls: Record<string, string> }>(`/v1/media/${id}`).then(
        (a): UploadedPhoto | null => ({ assetId: id, previewUrl: a.urls.card_640 ?? a.urls.thumb_320 ?? Object.values(a.urls)[0] ?? "", status: "done" }),
      ).catch((): UploadedPhoto | null => null))).then((list) => setPhotos(list.filter((x): x is UploadedPhoto => x !== null)));
    }
  }
  /** A new listing gets its own draft; the unfinished ones stay where they are. */
  function startFresh(mode: "form" | "import", go: boolean | null = null) {
    setSaved([]);
    setDraftKey(newClientId());
    if (go != null) setChoice({ ...EMPTY_CHOICE, go });
    setStart(mode);
  }
  // "List on VENDII Go" links open the daily-rental flow straight away.
  useEffect(() => {
    if (sp.get("go") === "1" && !editId && start === "choose") startFresh("form", true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => {
    if (!storeKey || !restored || start === "choose") return;
    const id = setTimeout(() => writeDraft(storeKey, {
      v: 1, start, step, choice, title, description, summary, price, currency, salaryPeriod, attrs, location, cover, contact,
      screening, pin, source, draftKey, listingId, photos: photos.filter((p) => p.status === "done").map((p) => p.assetId), sellerKind,
      video: video?.status === "done" ? video.assetId : null,
    }), 400);
    return () => clearTimeout(id);
  }, [storeKey, restored, start, step, choice, title, description, summary, price, currency, salaryPeriod, attrs, location,
      cover, contact, screening, pin, source, draftKey, listingId, photos, sellerKind, video]);
  const clearDraft = () => { if (storeKey) removeDraft(storeKey, draftKey); };

  const categories = useQuery({ queryKey: ["categories", locale], queryFn: () => api<Category[]>("/v1/catalog/categories", { locale }) });
  const categoryId = choice.categoryId;
  const category = categories.data?.find((c) => c.id === categoryId);
  const deal = resolveDeal(choice, category, flag("short_term_booking"));
  const tx = deal?.tx ?? null;
  const isJob = tx === "job";
  const asPerson = !(ws.mode === "business" && ws.business);
  const period = isJob ? salaryPeriod : deal?.period ?? "once";
  const schema = useQuery({
    queryKey: ["schema", categoryId],
    queryFn: () => api<CategorySchema>(`/v1/catalog/categories/${categoryId}/schema`, { locale }),
    enabled: Boolean(categoryId),
  });
  const ui = tx ? schema.data?.ui_schema.by_transaction_type[tx] : undefined;
  // On a job, "who can apply" gets its own card ("do you hire from abroad?") instead of a plain dropdown.
  const authField = isJob ? ui?.groups.flatMap((g) => g.fields).find((f) => f.key === WORK_AUTH_KEY) : undefined;
  const formUi = ui && authField
    ? { ...ui, groups: ui.groups.map((g) => ({ ...g, fields: g.fields.filter((f) => f.key !== WORK_AUTH_KEY) })).filter((g) => g.fields.length) }
    : ui;
  const places = useQuery({
    queryKey: ["loc", locQuery],
    queryFn: () => api<Location[]>("/v1/geo/locations", { query: { q: locQuery, limit: 8 }, locale }),
    enabled: locQuery.length >= 2 && !location,
  });
  const contactReady = useContactReady(contact);
  const priceMinor = price ? toMinor(price, currency) : null;
  const readyPhotos = photos.filter((p) => p.status === "done");
  /** Photos in the seller's order with their cover, then the video (if any): the listing's whole media set. */
  async function attachMedia(id: string) {
    const ids = readyPhotos.map((p) => p.assetId);
    const all = video?.status === "done" ? [...ids, video.assetId] : ids;
    await api(`/v1/listings/${id}/media`, { method: "PUT", body: { asset_ids: all, cover_asset_id: cover && ids.includes(cover) ? cover : ids[0] } });
  }
  const sector = category?.sector_key ?? choice.sector ?? null;
  const offer = useQuery({
    queryKey: ["promo-offer", sector, locale],
    queryFn: () => api<PromoOffer>("/v1/promotions/offer", { query: { sector: sector! }, locale }),
    enabled: Boolean(session && sector && step === 4),
    staleTime: 5 * 60_000,
  });
  const listingPriceObj = useMemo(() => ({ amount: priceMinor, currency }), [priceMinor, currency]);
  const payOpen = offer.data?.payments_open !== false;
  // While no payment can go through (no card gateway yet), nothing is picked and nothing is charged.
  const promoItems = useMemo(() => (payOpen ? selectionItems(promo, offer.data, listingPriceObj) : []),
                             [payOpen, promo, offer.data, listingPriceObj]);
  // Priced right here with every pick (same rules as the server, which checks again at payment).
  const promoQuote = useMemo(() => (offer.data && promoItems.length ? localQuote(promo, offer.data, listingPriceObj) : null),
                             [offer.data, promo, promoItems.length, listingPriceObj]);
  /** The seller's card as it will look in search and on the home page. */
  const previewCard: ListingCard | null = tx ? {
    id: draftKey, code: "", title: title.trim() || t("draftUntitled"), status: "active", category_path: category?.path ?? "",
    category_name: {}, transaction_type: tx as ListingCard["transaction_type"], price: { amount: priceMinor, currency, period },
    location: location ? { path: location.path, name: { [locale]: location.name }, precision: "area" } : null,
    cover: null,
    images: [...readyPhotos].sort((a, b) => Number(b.assetId === cover) - Number(a.assetId === cover))
      .filter((p) => p.previewUrl).slice(0, 6).map((p) => ({ key: p.previewUrl, w: null, h: null })),
    attributes: attrs, seller: null, promotion_level: 0, published_at: null, summary: summary || null,
  } : null;

  // The type's ready-made answers (land kind, installments) go into the details.
  const presetSig = JSON.stringify([choice.categoryId, choice.presetKey, choice.deal]);
  useEffect(() => {
    setAttrs((cur) => {
      const next: Record<string, unknown> = { ...cur, ...choice.preset };
      // A list answer the seller already has (e.g. payment options on a listing being edited) is added to, not replaced.
      for (const [k, v] of Object.entries(deal?.extra ?? {})) {
        next[k] = Array.isArray(v) && Array.isArray(cur[k]) ? [...new Set([...(cur[k] as unknown[]), ...v])] : v;
      }
      return next;
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [presetSig]);

  /**
   * Fill the form from an imported ad. From the first screen everything is taken; from inside the form
   * (`merge`) only empty fields are filled, so nothing the seller already typed is overwritten, and the
   * photos are added after the ones already there.
   */
  async function applyImport(c: ImportChoice, merge = false) {
    const p = c.preview;
    const empty = (v: unknown) => v == null || v === "" || (Array.isArray(v) && v.length === 0);
    if (p.category && (!merge || !categoryId)) {
      const cat = categories.data?.find((x) => x.id === p.category!.id);
      const t2 = p.transaction_type;
      const period: Period | null = t2 === "rent_long" || t2 === "rent_short"
        ? ((p.period && ["day", "week", "month", "year"].includes(p.period) ? p.period : t2 === "rent_short" ? "day" : "month") as Period)
        : null;
      setChoice({
        ...EMPTY_CHOICE, sector: cat?.sector_key ?? null, categoryId: p.category.id,
        deal: t2 === "sale" ? "sale" : t2 === "rent_long" || t2 === "rent_short" ? "rent" : null, period,
      });
    }
    const newTitle = ((c.useSuggestedTitle ? p.suggested_title : p.title) ?? p.title ?? "").slice(0, 120);
    if (!merge || !title.trim()) setTitle(newTitle);
    if (!merge || !description.trim()) setDescription(p.description ?? p.suggested_description ?? "");
    if (p.price && (!merge || !price)) { setCurrency(p.price.currency); setPrice(fromMinor(p.price.amount_minor, p.price.currency)); }
    setAttrs((a) => merge ? { ...p.attributes, ...Object.fromEntries(Object.entries(a).filter(([, v]) => !empty(v))) } : p.attributes);
    if (p.location && (!merge || !location)) setLocation({ id: p.location.id, path: p.location.path, name: p.location.name } as Location);
    if (p.point && (!merge || !pin.point)) setPin((v) => ({ ...v, point: p.point ?? null }));
    if (p.source.url && !listingId) setSource(p.source.url);
    setImportSheet(false);
    setStart("form");
    if (!merge) setStep(p.category ? 2 : 1);
    if (c.images.length) {
      const before = merge ? photos : [];
      // photos the seller's browser already fetched (a site that refuses our server) upload like any photo;
      // the rest are copied by our worker
      const blobs = c.blobs ?? {};
      const inHand = c.images.filter((u) => blobs[u]);
      const viaServer = c.images.filter((u) => !blobs[u]);
      const uploaded = await Promise.all(inHand.map((u, k) => {
        const b = blobs[u] as Blob;
        return uploadListingPhoto(new File([b], `imported-${k + 1}.${(b.type.split("/")[1] || "jpg").replace("jpeg", "jpg")}`, { type: b.type }));
      }));
      const queued = viaServer.length
        ? await api<{ items: { asset_id: string; source: string }[] }>("/v1/media/import", { method: "POST", body: { urls: viaServer } })
          .catch(() => ({ items: [] }))
        : { items: [] };
      const items: UploadedPhoto[] = queued.items.map((i) => ({ assetId: i.asset_id, previewUrl: i.source, status: "uploading" as const }));
      const byUrl = new Map<string, UploadedPhoto>();
      inHand.forEach((u, k) => { const p = uploaded[k]; if (p) byUrl.set(u, p); });
      viaServer.forEach((u, k) => { const p = items[k]; if (p) byUrl.set(u, p); });
      const ordered = c.images.map((u) => byUrl.get(u)).filter((p): p is UploadedPhoto => Boolean(p));
      setPhotos([...before, ...ordered]);
      if (!merge || !cover) setCover(ordered.find((p) => p.status !== "failed")?.assetId ?? null);
      // the worker copies them in the background; flip each to done once it is processed
      for (let round = 0; round < 30 && items.some((i) => i.status === "uploading"); round++) {
        await new Promise((r) => setTimeout(r, 1500));
        await Promise.all(items.filter((i) => i.status === "uploading").map(async (i) => {
          const a = await api<{ status: string }>(`/v1/media/${i.assetId}`).catch(() => null);
          if (a?.status === "ready" || a?.status === "processing") i.status = a.status === "ready" ? "done" : "uploading";
          if (a?.status === "rejected") i.status = "failed";
        }));
        setPhotos([...before, ...ordered]);
      }
    }
  }

  useEffect(() => {
    // the VENDII button's page waits through the sign-in: the ad's tab hands it over afterwards
    if (ready && !session) router.replace({ pathname: "/login", query: { next: editId ? `/sell?edit=${editId}` : sp.get("import") === "capture" ? "/sell?import=capture" : "/sell" } });
  }, [ready, session, router, editId, sp]);

  async function save(publish: boolean) {
    setBusy(true);
    setErrors({});
    setMessage(null);
    try {
      const body = {
        category_id: categoryId, transaction_type: tx, title, description, summary, original_locale: locale,
        price: { amount: priceMinor, currency, period },
        location: location ? {
          location_id: location.id,
          precision: pin.point ? pin.precision : "area",
          ...(pin.point ?? {}),
          address: Object.fromEntries(Object.entries({ street: pin.street.trim(), building: pin.building.trim() }).filter(([, v]) => v)),
        } : null,
        // Only what this type's form has: answers left from another type (e.g. land zoning) are dropped.
        attributes: ui ? Object.fromEntries(Object.entries(attrs).filter(([k]) => ui.groups.some((g) => g.fields.some((f) => f.key === k)))) : attrs,
        contact_options: contact,
        ...(asPerson && !isJob && sellerKind ? { seller_type: sellerKind } : {}),
        ...(isJob ? { screening: cleanScreening(screening) } : {}),
        ...(source && !listingId ? { source_url: source, import_attested: true } : {}),
      };
      let id = listingId;
      if (id) {
        // Already live or waiting for review: no second publish, straight to where it stands.
        const current = await api<Listing>(`/v1/listings/${id}`).catch(() => null);
        // A rejected listing goes back to draft first; the publish below then sends it for review again.
        if (current && current.status === "rejected") {
          await api(`/v1/listings/${id}/status`, { method: "POST", body: { status: "draft" } });
          current.status = "draft";
        }
        if (current && current.status === "pending_review") {
          clearDraft();
          return router.push({ pathname: "/sell/done", query: { id, status: current.status, code: current.public_code } });
        }
        const { category_id: _c, transaction_type: _t, original_locale: _l, ...patch } = body;
        await api<Listing>(`/v1/listings/${id}`, { method: "PATCH", body: { ...patch, location: patch.location ?? undefined } });
        if (current && current.status !== "draft" && current.status !== "expired" && current.status !== "paused") {
          if (readyPhotos.length) {
            await attachMedia(id);
          }
          clearDraft();
          return router.push({ pathname: "/sell/done", query: { id, status: current.status, code: current.public_code } });
        }
      } else {
        try {
          id = (await api<Listing>("/v1/listings", { method: "POST", body, idempotencyKey: draftKey })).id;
        } catch (e) {
          // A key left over from an earlier attempt with different details: start a fresh one and send again.
          if (!(e instanceof ApiError) || e.problem.code !== "idempotency_key_reused") throw e;
          const fresh = newClientId();
          if (storeKey) removeDraft(storeKey, draftKey);  // the draft moves to its new key
          setDraftKey(fresh);
          id = (await api<Listing>("/v1/listings", { method: "POST", body, idempotencyKey: fresh })).id;
        }
        setListingId(id);
      }
      if (readyPhotos.length) {
        await attachMedia(id!);
      }
      if (!publish) { clearDraft(); return router.push("/account/listings"); }
      const live = await api<Listing>(`/v1/listings/${id}/publish`, { method: "POST" });
      clearDraft();
      const query: Record<string, string> = { id: id!, status: live.status, code: live.public_code };
      // Up front: the picks are bought as soon as the listing is live (card payments open the payment page).
      if (promoItems.length) {
        if (live.status === "active") {
          try {
            const r = await api<{ order_id: string; code: string; status: string; provider?: string; redirect_url: string | null }>(
              `/v1/listings/${id}/promote/checkout`, { method: "POST", body: { items: promoItems } });
            if (r.redirect_url) { window.location.href = r.redirect_url; return; }
            query.order = r.code;
            let paid = r.status === "paid";
            // Before the card gateway is live: a test payment (no money moves) switches the promotion on.
            if (!paid && r.provider === "test") {
              const tp = await api<{ status: string }>(`/v1/promotions/orders/${r.order_id}/pay-test`, { method: "POST" }).catch(() => null);
              paid = tp?.status === "paid";
              if (paid) query.test = "1";
            }
            query.paid = paid ? "1" : "0";
          } catch {
            query.paid = "0";
          }
        } else {
          query.promo = "later";
          // Kept on the listing too, so the pick is offered again after approval on any device.
          await api(`/v1/listings/${id}/promote/pick`, { method: "PUT", body: { pick: promo } }).catch(() => null);
        }
        try { sessionStorage.setItem(`vendii.promo.pick.${id}`, JSON.stringify(promo)); } catch { /* private mode */ }
      }
      return router.push({ pathname: "/sell/done", query });
    } catch (e) {
      if (e instanceof ApiError) {
        const fe = e.fieldErrors();
        setErrors(fe);
        // Each field the server names goes back to the step that holds it, listed by its own name.
        const keys = Object.keys(fe);
        const stepOf = (k: string) => (k === "location" ? 3 : ["media", "logo", "description", "summary", "contact"].includes(k) ? 4 : 2);
        if (keys.length) setStep(Math.min(...keys.map(stepOf)));
        setNeedVerify(e.problem.code === "contact_unverified");
        setNeedPlan(e.problem.code === "duplicate_needs_plan");
        setServerProblems(keys.map((k) => problemFor(k, fe[k])));
        setShowProblems(keys.length > 0);
        setMessage(e.problem.code === "contact_unverified" ? t("verifyFirst")
          : e.problem.code === "duplicate_needs_plan" ? t("needsPlan")
          : e.problem.code === "photo_limit" ? t("photoLimitSave")
          : e.problem.code === "video_limit" ? t("videoLimitSave")
          : keys.length ? null : e.problem.title);
        if (keys[0]) setTimeout(() => goTo(problemFor(keys[0]!).id), 200);
      } else setMessage(te("generic"));
    } finally {
      setBusy(false);
    }
  }

  // The fields the form shows on step 2 (the same filter as DynamicForm), so nothing hidden can block the step.
  const shownFields = useMemo(() => {
    if (!ui) return [];
    const all = ui.groups.filter((g) => g.key !== "legacy").flatMap((g) => g.fields);
    const keys = new Set(all.map((f) => f.key));
    return all.filter((f) => !(SUPERSEDED[f.key] && keys.has(SUPERSEDED[f.key]!)));
  }, [ui]);
  const fieldLabel = useCallback((k: string) => {
    const f = ui?.groups.flatMap((g) => g.fields).find((x) => x.key === k);
    return f ? pick(f.label, locale) : k;
  }, [ui, locale]);

  /** One thing to fix: the words the seller reads, and the element to bring into view. */
  type Problem = { id: string; text: string };
  const problemFor = useCallback((k: string, code?: string): Problem => {
    if (k === "title") return { id: "title", text: t("need.title") };
    if (k === "description") return { id: "desc", text: t("need.description") };
    if (k === "location" || k.startsWith("location.")) return { id: "where", text: t("need.location") };
    if (k.startsWith("price")) return { id: "price", text: t("need.invalid", { field: t("price") }) };
    if (k === "media") return { id: "photos", text: t("need.photo") };
    if (k === "logo") return { id: "contact", text: t("need.logo") };
    const label = fieldLabel(k);
    return { id: `f-${k}`, text: code && code !== "required" ? t("need.invalid", { field: label }) : t("need.field", { field: label }) };
  }, [t, fieldLabel]);

  const problemsByStep = useMemo((): Record<number, Problem[]> => {
    const one: Problem[] = [];
    if (!categoryId) one.push({ id: "type-picker", text: t("need.category") });
    else if (!tx) one.push({ id: "type-picker", text: t("need.deal") });
    const two: Problem[] = [];
    if (title.trim().length < 5) two.push(problemFor("title"));
    for (const f of shownFields) {
      const v = attrs[f.key];
      const empty = v === undefined || v === null || v === "" || (Array.isArray(v) && !v.length);
      if (f.required && empty) { two.push(problemFor(f.key)); continue; }
      if (empty) continue;
      if (typeof v === "number" && ((f.min !== undefined && v < f.min) || (f.max !== undefined && v > f.max))) {
        two.push({ id: `f-${f.key}`, text: t("need.range", { field: pick(f.label, locale), min: f.min ?? 0, max: f.max ?? "∞" }) });
      }
    }
    if (authField?.required && (attrs[WORK_AUTH_KEY] === undefined || attrs[WORK_AUTH_KEY] === "")) {
      two.push({ id: "hire-abroad", text: t("need.field", { field: pick(authField.label, locale) }) });
    }
    const three: Problem[] = location ? [] : [problemFor("location")];
    const four: Problem[] = [];
    if (!readyPhotos.length) four.push(problemFor("media"));
    if (!contactReady.ready && !contactReady.loading) four.push({ id: "contact", text: t("need.phone") });
    if (video?.status === "uploading" || video?.status === "processing") four.push({ id: "video", text: t("need.video") });
    return { 1: one, 2: two, 3: three, 4: four };
  }, [categoryId, tx, title, shownFields, attrs, authField, location, readyPhotos.length, contactReady.ready, contactReady.loading, video?.status, problemFor, t, locale]);

  // A video still uploading would be left out of the listing: wait for it (or remove it).
  const videoBusy = video?.status === "uploading" || video?.status === "processing";
  const stepProblems = problemsByStep[step] ?? [];
  // Publishing needs every step in order: the first step with something missing is where the seller goes.
  const publishProblems = [1, 2, 3, 4].flatMap((n) => problemsByStep[n] ?? []);

  /** Brings a field into view and makes it glow for a moment, so the seller sees exactly what to fix. */
  function goTo(id: string) {
    const el = document.getElementById(id);
    if (!el) return;
    el.scrollIntoView({ behavior: "smooth", block: "center" });
    el.classList.remove("attn");
    void el.offsetWidth;
    el.classList.add("attn");
    if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement || el instanceof HTMLSelectElement) el.focus({ preventScroll: true });
    window.setTimeout(() => el.classList.remove("attn"), 2400);
  }
  function next() {
    if (stepProblems.length) {
      setServerProblems([]);
      setShowProblems(true);
      goTo(stepProblems[0]!.id);
      return;
    }
    setShowProblems(false);
    setServerProblems([]);
    setStep(step + 1);
  }
  function publish() {
    if (publishProblems.length) {
      const first = [1, 2, 3, 4].find((n) => (problemsByStep[n] ?? []).length)!;
      setServerProblems([]);
      setShowProblems(true);
      if (first !== step) setStep(first);
      setTimeout(() => goTo((problemsByStep[first] ?? [])[0]!.id), first !== step ? 200 : 0);
      return;
    }
    void save(true);
  }
  // What the list under the buttons shows: the server's reasons after a failed save, else this step's gaps.
  const shownProblems = serverProblems.length ? serverProblems : step === STEPS ? publishProblems : stepProblems;

  if (editId && editState !== "idle") {
    return (
      <div className="container-page max-w-3xl py-8 sm:py-12">
        <h1 className="text-[32px] font-bold sm:text-[40px]">{t("editTitle")}</h1>
        {editState === "loading"
          ? <div className="skeleton mt-6 h-64" />
          : (
            <div className="panel mt-6 p-6">
              <p className="text-danger" role="alert">{t("editFailed")}</p>
              <Link href="/account/listings" className="btn-outline mt-4">{t("editBack")}</Link>
            </div>
          )}
      </div>
    );
  }

  if (start !== "form") {
    return (
      <div className="container-page max-w-3xl py-8 sm:py-12">
        <h1 className="text-[32px] font-bold sm:text-[40px]">{t("title")}</h1>
        <PublishingAs />
        {start === "choose" ? (
          <div className="mt-6 grid gap-4 sm:grid-cols-2">
            {saved.length > 0 && (
              <section className="space-y-2 sm:col-span-2" aria-label={t("draftSaved")}>
                <p className="text-sm font-semibold text-trust">{t(saved.length > 1 ? "draftsSaved" : "draftSaved", { n: saved.length })}</p>
                {saved.map(({ at, draft: d }) => (
                  <div key={d.draftKey} className="card flex items-center gap-3 border-2 border-trust/60 p-4 sm:p-5">
                    <button type="button" onClick={() => resumeDraft(d)} className="min-w-0 flex-1 text-start">
                      <span className="block truncate text-lg font-bold" dir="auto">{d.title.trim() || t("draftUntitled")}</span>
                      <span className="block text-sm text-ink-soft">
                        {t("draftContinue", { step: d.step })} · {fmt.relativeTime(new Date(at))}
                      </span>
                    </button>
                    <button type="button" onClick={() => resumeDraft(d)} className="btn-primary h-10 shrink-0">{t("draftResume")}</button>
                    <button type="button" aria-label={t("draftDelete")} title={t("draftDelete")}
                            onClick={() => { if (window.confirm(t("draftDeleteConfirm"))) dropDraft(d.draftKey); }}
                            className="btn-icon shrink-0 text-ink-faint hover:bg-danger-tint hover:text-danger"><Trash2 size={18} /></button>
                  </div>
                ))}
              </section>
            )}
            {/* Two places to post, each to its own flow: VENDII (sell, buy, rent by the month or year) and VENDII Go
                (rent out a car or a place by the day, booked and paid on VENDII). */}
            <section className="card flex flex-col gap-4 p-6">
              <Logo className="h-8 self-start" />
              <div>
                <p className="text-lg font-bold">{t("pick.brand.vendii")}</p>
                <p className="mt-1 text-sm text-ink-soft">{t("pick.brand.vendiiSub")}</p>
              </div>
              <div className="mt-auto grid gap-2">
                <button type="button" onClick={() => startFresh("form", false)} className="flex items-center gap-3 rounded-2xl p-3 text-start ring-1 ring-line transition hover:bg-ink/5 hover:ring-cobalt/50">
                  <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-cobalt text-on-cobalt"><PencilLine size={19} /></span>
                  <span className="min-w-0"><span className="block font-semibold">{ti("startScratch")}</span><span className="block text-xs text-ink-soft">{ti("startScratchBody")}</span></span>
                </button>
                <button type="button" onClick={() => startFresh("import")} className="flex items-center gap-3 rounded-2xl p-3 text-start ring-1 ring-line transition hover:bg-ink/5 hover:ring-cobalt/50">
                  <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-ink text-on-ink"><Download size={19} /></span>
                  <span className="min-w-0"><span className="block font-semibold">{ti("startImport")}</span><span className="block text-xs text-ink-soft">{ti("startImportBody")}</span></span>
                </button>
              </div>
            </section>
            <button type="button" onClick={() => startFresh("form", true)}
                    className="group relative flex flex-col gap-4 overflow-hidden rounded-[var(--radius-card)] bg-[linear-gradient(160deg,var(--color-book-tint),color-mix(in_oklab,var(--color-book-tint)_50%,var(--color-surface)))] p-6 text-start ring-1 ring-book/30 transition hover:-translate-y-0.5 hover:shadow-[var(--shadow-float)]">
              <span aria-hidden className="pointer-events-none absolute -end-12 -top-12 h-40 w-40 rounded-full bg-book/20 blur-2xl" />
              <span className="flex items-center gap-2"><Logo className="h-8" /><GoBadge size="lg" /></span>
              <span>
                <span className="block text-lg font-bold">{t("pick.brand.go")}</span>
                <span className="mt-1 block text-sm text-ink-soft">{t("pick.brand.goSub")}</span>
              </span>
              <span className="mt-auto grid grid-cols-2 gap-2 text-sm font-semibold">
                <span className="flex items-center gap-2 rounded-2xl bg-surface/80 p-3 ring-1 ring-car/30"><Car size={18} className="text-car" /> {t("pick.goSectors.vehicles")}</span>
                <span className="flex items-center gap-2 rounded-2xl bg-surface/80 p-3 ring-1 ring-stay/30"><BedDouble size={18} className="text-stay" /> {t("pick.goSectors.real_estate")}</span>
              </span>
              <span className="btn-book h-11 justify-center">{t("pick.brand.goStart")} <ArrowRight size={17} className="rtl:rotate-180" /></span>
            </button>
          </div>
        ) : (
          <div className="card mt-6 p-6 sm:p-8"><ImportPanel capture={sp.get("import") === "capture"} onUse={(c) => applyImport(c)} onCancel={() => setStart("form")} /></div>
        )}
      </div>
    );
  }

  const stepNames = [t("steps.what"), t("steps.details"), t("steps.where"), t("steps.publish")];

  return (
    <div className={`container-page py-8 ${step >= 2 && categoryId ? "max-w-6xl" : "max-w-4xl"}`}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-[32px] font-bold">{editId ? t("editTitle") : t("title")}</h1>
        {!editId && (
          <button type="button" onClick={() => setImportSheet(true)}
                  className="group inline-flex h-11 items-center gap-2 rounded-full border border-line-strong bg-surface ps-1.5 pe-4 text-sm font-semibold transition hover:border-ink-faint hover:shadow-[var(--shadow-float)]">
            <span className="tone-halo flex h-8 w-8 items-center justify-center rounded-full text-white transition group-hover:scale-105"><Sparkles size={16} /></span>
            {ti("openInForm")}
          </button>
        )}
      </div>
      <PublishingAs />
      {importSheet && (
        <div className="fixed inset-0 z-50 flex items-end justify-center sm:items-center sm:p-6" role="dialog" aria-modal="true" aria-label={ti("title")}>
          <button type="button" aria-label={ti("close")} className="absolute inset-0 bg-night/55 backdrop-blur-sm [animation:fade-in_var(--d-base)_ease_both]" onClick={() => setImportSheet(false)} />
          <div className="relative max-h-[92vh] w-full max-w-3xl overflow-y-auto rounded-t-[var(--radius-card)] bg-surface p-6 shadow-[var(--shadow-float)] sm:rounded-[var(--radius-card)] sm:p-8 [animation:rise-in_var(--d-slow)_var(--ease-out)_both]">
            <ImportPanel variant="sheet" onUse={(c) => applyImport(c, true)} onCancel={() => setImportSheet(false)} />
          </div>
        </div>
      )}
      <ol className="mt-5 grid grid-cols-4 gap-2" aria-label={t("step", { n: step, total: STEPS })}>
        {stepNames.map((name, i) => {
          const n = i + 1;
          const done = n < step;
          return (
            <li key={name}>
              <button type="button" disabled={n > step || (Boolean(editId) && n === 1)} onClick={() => setStep(n)} className="w-full text-start disabled:cursor-default">
                <span className={`block h-1.5 rounded-full transition-colors ${n <= step ? "bg-cobalt" : "bg-line"}`} />
                <span className={`mt-2 flex items-center gap-1.5 text-[13px] font-semibold ${n === step ? "text-ink" : "text-ink-faint"}`}>
                  {done ? <Check size={14} className="text-cobalt" /> : <span className="tabular-nums">{n}.</span>} <span className="truncate">{name}</span>
                </span>
              </button>
            </li>
          );
        })}
      </ol>

      <div className={step >= 2 && categoryId ? "mt-6 grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_340px]" : ""}>
        <div className="card mt-6 p-6 sm:p-8 lg:mt-0">
          {step === 1 && (
            categories.data
              ? <div id="type-picker" className="rounded-[var(--radius-card)]"><TypePicker categories={categories.data} value={choice} onChange={setChoice} shortStaysOn={flag("short_term_booking")} /></div>
              : <div className="skeleton h-72" />
          )}

          {step === 2 && (
            ui ? (
              <div className="space-y-6">
                <div className="flex flex-wrap items-center gap-2 text-sm">
                  {category && <span className="chip chip-on h-8 cursor-default">{category.name}</span>}
                  {tx && <span className="chip h-8 cursor-default">{choice.deal === "installments" ? t("pick.deals.installments") : ttx(tx)}{choice.deal === "rent" && choice.period ? ` · ${t(`rentPeriods.${choice.period}`)}` : ""}</span>}
                  <button type="button" className="font-semibold text-cobalt hover:underline" onClick={() => setStep(1)}>{t("change")}</button>
                </div>
                <div>
                  <label className="label" htmlFor="title">{t("listingTitle")}</label>
                  <input id="title" className={`field ${errors.title ? "border-danger" : ""}`} value={title} maxLength={120}
                         onChange={(e) => setTitle(e.target.value)} placeholder={isJob ? t("jobTitlePlaceholder") : t("titlePlaceholder")} />
                </div>
                <div className="grid grid-cols-[1fr_120px] gap-2">
                  <div>
                    <label className="label" htmlFor="price">{isJob ? t("salary") : choice.deal === "rent" ? t("rentPrice", { period: t(`rentPeriods.${choice.period ?? "month"}`).toLocaleLowerCase(locale) }) : t("price")}</label>
                    <input id="price" className="field" inputMode="decimal" value={price} onChange={(e) => setPrice(e.target.value.replace(/[^\d.,]/g, ""))} />
                  </div>
                  <div>
                    <label className="label" htmlFor="cur">{t("currency")}</label>
                    <select id="cur" className="field" value={currency} onChange={(e) => setCurrency(e.target.value)}>
                      <option>EUR</option><option>ALL</option><option>USD</option>
                    </select>
                  </div>
                </div>
                {isJob && (
                  <div>
                    <p className="label">{t("salaryPeriod")}</p>
                    <div className="flex flex-wrap gap-2" role="radiogroup" aria-label={t("salaryPeriod")}>
                      {SALARY_PERIODS.map((p) => (
                        <button key={p} type="button" role="radio" aria-checked={salaryPeriod === p} onClick={() => setSalaryPeriod(p)}
                                className={`chip h-11 px-5 ${salaryPeriod === p ? "chip-on" : ""}`}>{t(`rentPeriods.${p}`)}</button>
                      ))}
                    </div>
                  </div>
                )}
                <DynamicForm ui={formUi ?? ui} values={attrs} onChange={setAttrs} errors={errors} locale={locale} />
                {authField && (
                  <div id="hire-abroad" className="rounded-[var(--radius-card)]"><HireAbroad field={authField} value={attrs[WORK_AUTH_KEY]} locale={locale}
                              onChange={(v) => setAttrs((cur) => {
                                const next = { ...cur };
                                if (v === undefined) delete next[WORK_AUTH_KEY]; else next[WORK_AUTH_KEY] = v;
                                return next;
                              })} /></div>
                )}
                {isJob && <ScreeningEditor value={screening} onChange={setScreening} />}
              </div>
            ) : <div className="skeleton h-72" />
          )}

          {step === 3 && (
            <div className="space-y-4">
              <h2 className="text-xl font-bold">{t("where")}</h2>
              {location ? (
                <>
                  <button type="button" className="chip chip-on h-11 px-4" onClick={() => { setLocation(null); setLocQuery(""); }}>{location.name} ×</button>
                  <p className="text-sm text-ink-soft">{t("loc.intro")}</p>
                  <LocationPicker value={pin} onChange={setPin}
                                  center={location.lat != null && location.lng != null ? { lat: location.lat, lng: location.lng } : null} />
                  {categoryId && tx && !isJob && (
                    <PriceRange categoryId={categoryId} tx={tx} locationId={location.id} attributes={attrs} priceMinor={priceMinor} currency={currency} />
                  )}
                </>
              ) : (
                <>
                  <input id="where" className="field" value={locQuery} onChange={(e) => setLocQuery(e.target.value)} placeholder={t("whereSearch")} autoFocus />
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
            <div className="space-y-8">
              <section id="photos" className="space-y-3 rounded-[var(--radius-card)]">
                <h2 className="text-xl font-bold">{t("photos")}</h2>
                <PhotoUploader photos={photos} onChange={setPhotos} cover={cover} onCover={setCover} />
              </section>
              {(allowance.data?.videos ?? 1) > 0 && (
                <section id="video" className="space-y-3 rounded-[var(--radius-card)]">
                  <h2 className="text-xl font-bold">{t("video")}</h2>
                  <VideoUploader video={video} onChange={setVideo} maxSeconds={allowance.data?.video_seconds}
                                 maxBytes={allowance.data?.video_max_bytes} />
                </section>
              )}
              <section className="space-y-4">
                <div>
                  <label className="label" htmlFor="desc">{t("description")}</label>
                  <textarea id="desc" className={`field h-40 py-3 ${errors.description ? "border-danger" : ""}`} value={description} maxLength={8000}
                            placeholder={t("descriptionPlaceholder")} onChange={(e) => setDescription(e.target.value)} />
                  <p className="mt-1 text-sm text-ink-faint">{t("descriptionHint")}</p>
                </div>
                <div>
                  <label className="label" htmlFor="summary">{t("summary")}</label>
                  <input id="summary" className="field" value={summary} maxLength={160} placeholder={t("summaryPlaceholder")}
                         onChange={(e) => setSummary(e.target.value)} />
                  <p className="mt-1 flex justify-between text-sm text-ink-faint"><span>{t("summaryHint")}</span><span className="tabular-nums">{summary.length}/160</span></p>
                </div>
              </section>
              {asPerson && !isJob && (
                <section className="space-y-3">
                  <h2 className="text-xl font-bold">{t("sellerKind.title")}</h2>
                  <SellerKindChoice value={sellerKind} onChange={setSellerKind} />
                </section>
              )}
              <section id="contact" className="space-y-3 rounded-[var(--radius-card)]">
                <h2 className="text-xl font-bold">{t("contact.title")}</h2>
                <ContactChoice value={contact} onChange={setContact} />
              </section>
              {!listingId && sector && offer.data && !payOpen && (
                <section aria-labelledby="upfront-soon" className="flex items-center gap-4 rounded-[var(--radius-card)] border-2 border-dashed border-line p-5">
                  <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-ink/10 text-ink-soft"><Rocket size={22} /></span>
                  <span className="min-w-0">
                    <span id="upfront-soon" className="block font-bold">{t("upfront.title")}</span>
                    <span className="block text-sm text-ink-soft">{t("upfront.soon")}</span>
                  </span>
                </section>
              )}
              {!listingId && sector && payOpen && (
                <section aria-labelledby="upfront" className={`overflow-hidden rounded-[var(--radius-card)] border-2 transition ${promoOpen ? "border-cobalt" : "border-line"}`}>
                  <button type="button" aria-expanded={promoOpen} aria-controls="upfront-body" onClick={() => setPromoOpen((v) => !v)}
                          className="flex w-full items-center gap-4 bg-gradient-to-r from-cobalt/10 via-signal/10 to-transparent p-5 text-start">
                    <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-cobalt text-on-cobalt"><Rocket size={22} /></span>
                    <span className="min-w-0 flex-1">
                      <span id="upfront" className="block text-lg font-bold">{t("upfront.title")}</span>
                      <span className="block text-sm text-ink-soft">
                        {promoItems.length && promoQuote
                          ? t("upfront.picked", { n: promoItems.length, total: formatMoney({ amount: promoQuote.total, currency: promoQuote.currency }, locale) ?? "" })
                          : t("upfront.body")}
                      </span>
                    </span>
                    {(offer.data?.launch?.pct ?? 0) > 0 && (
                      <span className="hidden shrink-0 rounded-full bg-signal px-3 py-1 text-xs font-bold text-[#182033] sm:inline">−{offer.data!.launch!.pct}%</span>
                    )}
                    <ChevronDown size={20} className={`shrink-0 transition-transform ${promoOpen ? "rotate-180" : ""}`} />
                  </button>
                  {promoOpen && (
                    <div id="upfront-body" className="space-y-6 border-t border-line p-5">
                      <p className="text-sm text-ink-soft">{t("upfront.optional")}</p>
                      {offer.data ? (
                        <>
                          <PromoPicker compact offer={offer.data} value={promo} onChange={setPromo} card={previewCard}
                                       listingPrice={{ amount: priceMinor, currency }} />
                          <div className="rounded-[var(--radius-card)] bg-canvas p-5">
                            <p className="mb-3 font-bold">{t("upfront.calc")}</p>
                            <PromoSummary offer={offer.data} selection={promo} listingPrice={listingPriceObj}
                                          empty={<p className="text-sm text-ink-soft">{t("upfront.nothing")}</p>} />
                            {promoItems.length > 0 && <p className="mt-3 text-xs text-ink-soft">{t("upfront.when")}</p>}
                            {promoItems.length > 0 && (
                              <button type="button" className="btn-ghost mt-2 h-9 px-3 text-sm" onClick={() => setPromo(EMPTY_SELECTION)}>{t("upfront.clear")}</button>
                            )}
                          </div>
                        </>
                      ) : offer.isError ? <p className="text-sm text-ink-soft">{te("generic")}</p> : <div className="skeleton h-64" />}
                    </div>
                  )}
                </section>
              )}
            </div>
          )}

          {needVerify ? (
            <VerifyInline onVerified={() => { setNeedVerify(false); setMessage(null); void save(true); }} />
          ) : message && (
            <div className="mt-6 rounded-xl bg-brand-tint p-3 text-sm" role="status">
              <p>{message}</p>
              {needPlan && (
                <Link href={{ pathname: "/pricing", query: { for: "business" } }} className="btn-primary mt-3 h-10">{t("seePlans")}</Link>
              )}
            </div>
          )}

          <div className="mt-8 flex flex-wrap items-center gap-2">
            {step > (editId ? 2 : 1) && <button type="button" className="btn-ghost" onClick={() => setStep(step - 1)}>{t("back")}</button>}
            <span className="me-auto" />
            {step < STEPS ? (
              <button type="button" className="btn-primary" onClick={next}>{t("next")}</button>
            ) : (
              <>
                <button type="button" className="btn-outline" disabled={busy || videoBusy || !categoryId || !tx} onClick={() => void save(false)}>{t("saveDraft")}</button>
                <button type="button" className="btn-primary" disabled={busy} onClick={publish}>
                  {listingId ? t("publishChanges") : promoItems.length && promoQuote
                    ? t("publishAndPay", { total: formatMoney({ amount: promoQuote.total, currency: promoQuote.currency }, locale) ?? "" })
                    : t("publish")}
                </button>
              </>
            )}
          </div>
          {showProblems && shownProblems.length > 0 && (
            <div className="mt-4 rounded-[var(--radius-card)] border border-danger/40 bg-danger-tint p-4" role="alert" aria-live="assertive">
              <p className="flex items-center gap-2 font-semibold text-danger">
                <AlertCircle size={18} aria-hidden /> {step === STEPS && !serverProblems.length ? t("problemsPublish") : t("problemsTitle")}
              </p>
              <ul className="mt-2 space-y-1">
                {shownProblems.map((p, i) => (
                  <li key={`${p.id}-${i}`}>
                    <button type="button" onClick={() => goTo(p.id)}
                            className="text-start text-sm font-medium underline decoration-danger/50 underline-offset-4 hover:decoration-danger">
                      {p.text}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
        {step >= 2 && categoryId && (
          <div className="lg:sticky lg:top-24">
            <AssistantPanel
              draft={{ category_id: categoryId, transaction_type: tx, title, description, attributes: attrs,
                       price_amount: priceMinor, price_currency: currency,
                       location_id: location?.id ?? null, photos: readyPhotos.length }}
              onTitle={setTitle} onDescription={setDescription} />
          </div>
        )}
      </div>
      <p className="mt-4 text-center text-sm text-ink-faint"><Link href="/" className="underline">VENDII</Link></p>
    </div>
  );
}

type SellerKind = "owner" | "individual_broker";

/** Owner or broker: buyers can filter on it, so a person says which one they are for this listing. */
function SellerKindChoice({ value, onChange }: { value: SellerKind | null; onChange(v: SellerKind): void }) {
  const t = useTranslations("sell.sellerKind");
  const opts: { key: SellerKind; icon: React.ReactNode }[] = [
    { key: "owner", icon: <House size={17} /> },
    { key: "individual_broker", icon: <BriefcaseBusiness size={17} /> },
  ];
  return (
    <div className="space-y-2">
      <div role="radiogroup" aria-label={t("title")} className="grid gap-2 sm:grid-cols-2">
        {opts.map(({ key, icon }) => {
          const on = value === key;
          return (
            <button key={key} type="button" role="radio" aria-checked={on} onClick={() => onChange(key)}
                    className={`flex items-center gap-3 rounded-[var(--radius-control)] border p-3.5 text-start transition ${on ? "border-cobalt bg-cobalt-tint/50" : "border-line-strong hover:border-cobalt/50"}`}>
              <span className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full ${on ? "bg-cobalt text-on-cobalt" : "bg-canvas text-ink-soft"}`}>{icon}</span>
              <span className="min-w-0 flex-1">
                <span className="block text-sm font-semibold">{t(`${key}.title`)}</span>
                <span className="block text-[13px] text-ink-soft">{t(`${key}.body`)}</span>
              </span>
            </button>
          );
        })}
      </div>
      {!value && <p className="text-[13px] text-ink-faint">{t("hint")}</p>}
    </div>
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

/** What is kept of an unfinished listing between visits (photos by id: the files are already uploaded). */
interface SellDraft {
  v: 1; start: "choose" | "import" | "form"; step: number; choice: TypeChoice; title: string; description: string; summary: string;
  price: string; currency: string; salaryPeriod: SalaryPeriod; attrs: Record<string, unknown>; location: Location | null;
  cover: string | null; contact: Contact; screening: ScreeningQuestion[]; pin: PinValue; source: string | null;
  draftKey: string; listingId: string | null; photos: string[]; sellerKind?: SellerKind | null; video?: string | null;
}

const DRAFT_TTL_MS = 14 * 24 * 3600 * 1000;

type StoredDrafts = Record<string, { at: number; draft: SellDraft }>;
const MAX_DRAFTS = 10;

function loadAll(key: string): StoredDrafts {
  try {
    const all = JSON.parse(localStorage.getItem(key) ?? "{}") as StoredDrafts;
    // The single draft kept before several were possible comes along once.
    const legacyKey = key.replace("vendii.sell.drafts.", "vendii.sell.draft.");
    const legacy = localStorage.getItem(legacyKey);
    if (legacy) {
      const one = JSON.parse(legacy) as { at: number; draft: SellDraft };
      if (one?.draft?.draftKey) all[one.draft.draftKey] = one;
      localStorage.removeItem(legacyKey);
    }
    return all;
  } catch {
    return {};
  }
}

/** Unfinished listings, newest first (older than 14 days are forgotten). */
function readDrafts(key: string): { at: number; draft: SellDraft }[] {
  const all = loadAll(key);
  const fresh = Object.values(all).filter((d) => d?.draft?.v === 1 && Date.now() - d.at <= DRAFT_TTL_MS);
  return fresh.sort((x, y) => y.at - x.at);
}

function writeDraft(key: string, draft: SellDraft): void {
  try {
    const all = loadAll(key);
    all[draft.draftKey] = { at: Date.now(), draft };
    const keep = Object.entries(all).sort(([, x], [, y]) => y.at - x.at).slice(0, MAX_DRAFTS);
    localStorage.setItem(key, JSON.stringify(Object.fromEntries(keep)));
  } catch { /* storage full or off */ }
}

function removeDraft(key: string, draftKey: string): void {
  try {
    const all = loadAll(key);
    delete all[draftKey];
    localStorage.setItem(key, JSON.stringify(all));
  } catch { /* storage off */ }
}

/** Verify an email or phone right here, then publishing continues by itself. */
function VerifyInline({ onVerified }: { onVerified(): void }) {
  const t = useTranslations("sell");
  const q = useQuery({
    queryKey: ["dashboard"],
    queryFn: () => api<{ verification: { email: string | null; email_verified: boolean; phone: string | null; phone_verified: boolean } }>("/v1/me/dashboard"),
  });
  const v = q.data?.verification;
  const [kind, setKind] = useState<"email" | "phone">("email");
  return (
    <section className="mt-6 rounded-[var(--radius-card)] border-2 border-cobalt/40 bg-cobalt-tint/30 p-4 sm:p-5" aria-live="polite">
      <h3 className="font-bold">{t("verifyTitle")}</h3>
      <p className="mt-1 text-sm text-ink-soft">{t("verifyBody")}</p>
      <div className="mt-3 flex gap-2" role="tablist">
        {(["email", "phone"] as const).map((k) => (
          <button key={k} type="button" role="tab" aria-selected={kind === k} onClick={() => setKind(k)}
                  className={`chip h-10 px-4 ${kind === k ? "chip-on" : ""}`}>{t(k === "email" ? "verifyByEmail" : "verifyByPhone")}</button>
        ))}
      </div>
      <div className="mt-4">
        {v ? <OtpVerify key={kind} kind={kind} current={kind === "email" ? v.email : v.phone}
                        verified={kind === "email" ? v.email_verified : v.phone_verified} onDone={onVerified} />
           : <div className="skeleton h-24" />}
      </div>
    </section>
  );
}
