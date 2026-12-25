import type { Problem } from "./types";

/**
 * Where the API lives.
 * - Server components call it directly (in-cluster URL when set: faster, no extra hop).
 * - The browser calls it on the web app's OWN origin (`/v1/*`, proxied by next.config rewrites). The session
 *   cookie is then first-party, so it survives reloads even when the API runs on another domain
 *   (Cloud Run) and the browser blocks third-party cookies. Set NEXT_PUBLIC_API_SAME_ORIGIN=false to call
 *   the API host directly instead.
 * - The realtime socket always connects to the API host directly (it authenticates with a token, not a cookie).
 */
export const DIRECT_API_URL = process.env.NEXT_PUBLIC_API_URL ?? "";
const SAME_ORIGIN = process.env.NEXT_PUBLIC_API_SAME_ORIGIN !== "false";

export const API_URL =
  typeof window === "undefined"
    ? process.env.API_INTERNAL_URL ?? DIRECT_API_URL
    : SAME_ORIGIN || !DIRECT_API_URL
      ? window.location.origin
      : DIRECT_API_URL;

export class ApiError extends Error {
  constructor(public readonly problem: Problem) {
    super(problem.title);
  }
  get status(): number {
    return this.problem.status;
  }
  fieldErrors(): Record<string, string> {
    const out: Record<string, string> = {};
    for (const f of this.problem.details?.fields ?? []) out[f.field] ??= f.code;
    return out;
  }
}

type TokenSource = { get(): string | null; refresh(): Promise<string | null> };
let tokens: TokenSource | null = null;
export function bindTokenSource(source: TokenSource): void {
  tokens = source;
}

/**
 * Which account the signed-in person is acting as in this tab: their personal account (null) or one of their
 * business accounts. Every browser request carries it as X-Acting-Account unless the call names its own,
 * so listings, messages, deals and plans follow the mode chosen in the dashboard sidebar.
 */
const ACTING_KEY = "vendii_acting";
let acting: string | null = null;
const actingListeners = new Set<(id: string | null) => void>();

export function getActingAccount(): string | null {
  if (acting === null && typeof window !== "undefined") {
    try {
      acting = window.localStorage.getItem(ACTING_KEY);
    } catch {
      acting = null;
    }
  }
  return acting;
}

export function setActingAccount(id: string | null): void {
  acting = id;
  try {
    if (id) window.localStorage.setItem(ACTING_KEY, id);
    else window.localStorage.removeItem(ACTING_KEY);
  } catch {
    /* private mode: keep it in memory */
  }
  actingListeners.forEach((fn) => fn(id));
}

export function onActingAccount(fn: (id: string | null) => void): () => void {
  actingListeners.add(fn);
  return () => actingListeners.delete(fn);
}

/** Current access token (for the realtime socket, which authenticates with its first frame). */
export function currentAccessToken(): string | null {
  return tokens?.get() ?? null;
}

export interface RequestOptions extends Omit<RequestInit, "body"> {
  body?: unknown;
  /** Multipart upload (voice search); sent as-is so the browser sets the boundary. */
  form?: FormData;
  locale?: string;
  /** Marketplace country (ISO-2). Defaults to the visitor's vendii_country cookie (browser and server components). */
  country?: string;
  /** Not about one visitor (a sitemap, a feed): skip the visitor's country so the page can stay static. */
  noVisitor?: boolean;
  /** Act as an organisation account the user belongs to (business profile, team listings). */
  actingAccount?: string;
  idempotencyKey?: string;
  /** Lists become repeated parameters (?ids=a&ids=b), which is what the API expects. */
  query?: Record<string, string | number | boolean | undefined | null | readonly (string | number)[]>;
  /** Next.js fetch cache hints for server components. */
  revalidate?: number | false;
  /** Return the body as text instead of parsing JSON (a calendar file, a CSV). Errors are still parsed. */
  raw?: boolean;
}

export async function api<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const url = new URL(path, API_URL);
  for (const [k, v] of Object.entries(opts.query ?? {})) {
    if (Array.isArray(v)) v.forEach((x) => url.searchParams.append(k, String(x)));
    else if (v !== undefined && v !== null && v !== "") url.searchParams.set(k, String(v));
  }
  // On the server, the country the visitor picked (its cookie) decides what the API returns, like in the browser.
  const pickedCountry = opts.country ?? browserCountry() ?? (opts.noVisitor ? undefined : await serverCountry());
  const send = async (token: string | null): Promise<Response> => {
    const headers = new Headers(opts.headers);
    headers.set("Accept", "application/json");
    if (opts.locale) headers.set("Accept-Language", opts.locale);
    if (token) headers.set("Authorization", `Bearer ${token}`);
    if (opts.idempotencyKey) headers.set("Idempotency-Key", opts.idempotencyKey);
    if (pickedCountry) headers.set("X-Country", pickedCountry);
    const actingAs = opts.actingAccount ?? (typeof window !== "undefined" && token ? getActingAccount() : null);
    if (actingAs) headers.set("X-Acting-Account", actingAs);
    let body: BodyInit | undefined;
    if (opts.form) {
      body = opts.form;
    } else if (opts.body !== undefined) {
      headers.set("Content-Type", "application/json");
      body = JSON.stringify(opts.body);
    }
    const init: RequestInit & { next?: { revalidate?: number | false } } = {
      ...opts,
      headers,
      body,
      credentials: "include",
    };
    if (opts.revalidate !== undefined) init.next = { revalidate: opts.revalidate };
    return fetch(url, init);
  };

  let res: Response;
  try {
    res = await send(tokens?.get() ?? null);
    if (res.status === 401 && tokens && path !== "/v1/auth/refresh") {
      const fresh = await tokens.refresh();
      if (fresh) res = await send(fresh);
    }
  } catch {
    throw new ApiError({ type: "network", title: "network error", status: 0, code: "network" });
  }
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  if (opts.raw && res.ok) return text as T;
  const data: unknown = text ? JSON.parse(text) : null;
  // Removed from a business (or it was closed) while this tab still acted for it: fall back to the personal
  // account and repeat the request once.
  if (res.status === 403 && !opts.actingAccount && getActingAccount()
      && (data as Partial<Problem> | null)?.code === "acting_forbidden") {
    setActingAccount(null);
    return api<T>(path, opts);
  }
  if (!res.ok) {
    const p = (data ?? {}) as Partial<Problem>;
    throw new ApiError({
      type: p.type ?? "about:blank",
      title: p.title ?? res.statusText,
      status: res.status,
      code: p.code ?? "http_error",
      details: p.details,
    });
  }
  return data as T;
}

export const COUNTRY_COOKIE = "vendii_country";

export function browserCountry(): string | undefined {
  if (typeof document === "undefined") return undefined;
  const m = document.cookie.match(new RegExp(`(?:^|; )${COUNTRY_COOKIE}=([A-Z]{2})`));
  return m?.[1];
}

/** The visitor's country cookie while a server component renders, or nothing outside a request (build, workers). */
export async function serverCountry(): Promise<string | undefined> {
  if (typeof window !== "undefined") return undefined;
  try {
    const { cookies } = await import("next/headers");
    const v = (await cookies()).get(COUNTRY_COOKIE)?.value;
    return v && /^[A-Z]{2}$/.test(v) ? v : undefined;
  } catch {
    return undefined;
  }
}

export function setBrowserCountry(code: string): void {
  document.cookie = `${COUNTRY_COOKIE}=${code}; path=/; max-age=31536000; samesite=lax`;
}

export function newClientId(): string {
  return crypto.randomUUID();
}
