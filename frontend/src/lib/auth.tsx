"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, bindTokenSource, setActingAccount } from "./api";
import type { Session } from "./types";

/**
 * Access token lives in memory only (never localStorage → not stealable by injected scripts).
 * The refresh token is an httpOnly cookie set by the API; on load we exchange it for a new
 * access token. Concurrent 401s share one refresh call.
 */
interface AuthState {
  session: Session | null;
  ready: boolean;
  signIn(s: Session): void;
  signOut(): Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [ready, setReady] = useState(false);
  const tokenRef = useRef<string | null>(null);
  const inflight = useRef<Promise<string | null> | null>(null);

  const refresh = useCallback(async (): Promise<string | null> => {
    inflight.current ??= api<Session>("/v1/auth/refresh", { method: "POST", body: {} })
      .then((s) => {
        tokenRef.current = s.access_token;
        setSession(s);
        return s.access_token;
      })
      .catch(() => {
        tokenRef.current = null;
        setSession(null);
        return null;
      })
      .finally(() => {
        inflight.current = null;
      });
    return inflight.current;
  }, []);

  useEffect(() => {
    bindTokenSource({ get: () => tokenRef.current, refresh });
    void refresh().finally(() => setReady(true));
  }, [refresh]);

  // Refresh a minute before expiry so long sessions (chat open all day) never hit a 401.
  useEffect(() => {
    if (!session) return;
    const t = setTimeout(() => void refresh(), Math.max(session.expires_in - 60, 30) * 1000);
    return () => clearTimeout(t);
  }, [session, refresh]);

  const value = useMemo<AuthState>(
    () => ({
      session,
      ready,
      signIn(s) {
        tokenRef.current = s.access_token;
        setSession(s);
      },
      async signOut() {
        await api("/v1/auth/logout", { method: "POST", body: {} }).catch(() => undefined);
        tokenRef.current = null;
        setActingAccount(null);
        setSession(null);
      },
    }),
    [session, ready],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth outside AuthProvider");
  return ctx;
}
