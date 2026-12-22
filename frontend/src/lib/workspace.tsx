"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, getActingAccount, onActingAccount, setActingAccount } from "./api";
import { useAuth } from "./auth";

export interface BusinessSummary {
  account_id: string;
  display_name: string;
  handle: string | null;
  kind: string;
  role: "owner" | "admin" | "manager" | "agent" | "member";
  verified: boolean;
  domain_verified: boolean;
  logo: string | null;
}

interface MeLite {
  user_id: string;
  staff_roles: string[];
  accounts: { id: string; kind: string; display_name: string; handle: string | null; role: string | null }[];
}

export type Mode = "personal" | "business";

interface WorkspaceState {
  ready: boolean;
  mode: Mode;
  /** The business being acted for, when mode = business. */
  business: BusinessSummary | null;
  businesses: BusinessSummary[];
  personalName: string | null;
  isStaff: boolean;
  staffRoles: string[];
  canManageBusiness: boolean;
  switchToPersonal(): void;
  switchToBusiness(accountId: string): void;
  refresh(): Promise<void>;
}

const Ctx = createContext<WorkspaceState | null>(null);

/** Set when someone in a company chose to act as themselves, so the dashboard stops opening on the company. */
const PERSONAL_KEY = "vendii_personal";
function choosePersonal(on: boolean) {
  try {
    if (on) window.localStorage.setItem(PERSONAL_KEY, "1");
    else window.localStorage.removeItem(PERSONAL_KEY);
  } catch { /* private mode */ }
}
function chosePersonal(): boolean {
  try { return window.localStorage.getItem(PERSONAL_KEY) === "1"; } catch { return false; }
}

/** Act as this business from now on in this browser: used when a company signs up, before its first screen opens. */
export function actAsBusiness(accountId: string): void {
  choosePersonal(false);
  setActingAccount(accountId);
}

/**
 * One person, one sign-in, two ways to act: as themselves (personal) or as a business they belong to.
 * The choice lives in the API client (X-Acting-Account on every request) and survives reloads. Switching
 * clears cached data, because listings, messages, deals and plans all belong to the acting account.
 * Someone who belongs to a company opens on the company (its own menu), unless they chose to act as themselves.
 */
export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const { session, ready: authReady } = useAuth();
  const qc = useQueryClient();
  const [acting, setActing] = useState<string | null>(null);

  useEffect(() => {
    setActing(getActingAccount());
    return onActingAccount(setActing);
  }, []);

  const me = useQuery({
    queryKey: ["me-lite", session?.account_id],
    queryFn: () => api<MeLite>("/v1/me", { actingAccount: undefined }),
    enabled: Boolean(session),
    staleTime: 5 * 60_000,
  });
  const list = useQuery({
    queryKey: ["my-businesses", session?.account_id],
    queryFn: () => api<{ items: BusinessSummary[] }>("/v1/me/businesses"),
    enabled: Boolean(session),
    staleTime: 60_000,
  });
  const businesses = useMemo(() => list.data?.items ?? [], [list.data]);

  // Signed out, or no longer in the business this tab acted for: back to personal. Only once the sign-in check has
  // finished: on a reload the session is briefly unknown, and clearing then would forget which account (a second
  // business, or acting as yourself) the person had chosen.
  useEffect(() => {
    if (authReady && !session && acting) setActingAccount(null);
  }, [authReady, session, acting]);
  useEffect(() => {
    if (authReady && !session) choosePersonal(false);
  }, [authReady, session]);
  useEffect(() => {
    if (list.isSuccess && acting && !businesses.some((b) => b.account_id === acting)) setActingAccount(null);
  }, [list.isSuccess, acting, businesses]);

  const switchTo = useCallback((id: string | null, chosen = true) => {
    if (chosen) choosePersonal(id === null);
    if (id === getActingAccount()) return;
    setActingAccount(id);
    // Everything cached belongs to the previous account.
    qc.removeQueries({ predicate: (q) => !["me-lite", "my-businesses", "oauth-providers", "site-config"].includes(String(q.queryKey[0])) });
  }, [qc]);

  // A company member signs in to the company's space; acting as themselves stays a choice they make.
  useEffect(() => {
    if (session && list.isSuccess && !acting && businesses.length && !chosePersonal()) switchTo(businesses[0]!.account_id, false);
  }, [session, list.isSuccess, acting, businesses, switchTo]);

  const value = useMemo<WorkspaceState>(() => {
    const business = acting ? businesses.find((b) => b.account_id === acting) ?? null : null;
    const staffRoles = me.data?.staff_roles ?? [];
    return {
      // Not ready while a company member is about to be moved into the company's space, so the menu doesn't flash.
      ready: !session || (me.isFetched && list.isFetched
        && !(list.isSuccess && !acting && businesses.length > 0 && !chosePersonal())),
      mode: business ? "business" : "personal",
      business,
      businesses,
      personalName: me.data?.accounts.find((a) => a.kind === "individual")?.display_name ?? null,
      isStaff: staffRoles.length > 0,
      staffRoles,
      canManageBusiness: Boolean(business && (business.role === "owner" || business.role === "admin")),
      switchToPersonal: () => switchTo(null),
      switchToBusiness: (id: string) => switchTo(id),
      refresh: async () => {
        await Promise.all([list.refetch(), me.refetch()]);
      },
    };
  }, [acting, businesses, me, list, session, switchTo]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useWorkspace(): WorkspaceState {
  const v = useContext(Ctx);
  if (!v) throw new Error("useWorkspace outside WorkspaceProvider");
  return v;
}
