"use client";

import { X } from "lucide-react";
import { useTranslations } from "next-intl";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { AuthForm, type AccountType, type AuthTab } from "@/components/auth/AuthForm";
import { Logo } from "@/components/Logo";
import { useRouter } from "@/i18n/routing";
import { useAuth } from "./auth";
import { actAsBusiness } from "./workspace";
import { usePresence } from "./motion";
import type { Session } from "./types";

interface OpenOptions { tab?: AuthTab; next?: string | null }
interface AuthPanelState { open(opts?: OpenOptions): void; close(): void }

const Ctx = createContext<AuthPanelState | null>(null);

/** Only same-site relative paths: never send someone to an address another site chose. */
export function safeNext(next: string | null | undefined): string | null {
  return next && next.startsWith("/") && !next.startsWith("//") ? next : null;
}

/**
 * Where a person lands once signed in. A new company acts as the company straight away and opens on its company page,
 * where it adds its logo and details; anyone else goes back to where they were headed.
 */
export function useFinishAuth() {
  const { signIn } = useAuth();
  const router = useRouter();
  return useCallback((session: Session, type: AccountType | null, next: string | null, fallback: string | null) => {
    if (type === "business") {
      // An API from before company sign-up made no company: open one the old way.
      if (!session.business_account_id) {
        signIn(session);
        return router.push("/account/business/new");
      }
      signIn(session);
      actAsBusiness(session.business_account_id);
      return router.push({ pathname: "/account/business", query: { welcome: "1" } });
    }
    signIn(session);
    const to = safeNext(next) ?? fallback;
    if (to) router.replace(to);
  }, [signIn, router]);
}

/**
 * Sign in and sign up as a panel that slides in from the left over half the page (the whole width on a phone), so a
 * person signs in without leaving what they were looking at.
 */
export function AuthPanelProvider({ children }: { children: ReactNode }) {
  // The options stay after closing, so the panel keeps its content while it slides out.
  const [panel, setPanel] = useState<{ open: boolean; opts: OpenOptions }>({ open: false, opts: {} });
  const open = useCallback((o: OpenOptions = {}) => setPanel({ open: true, opts: o }), []);
  const close = useCallback(() => setPanel((p) => ({ ...p, open: false })), []);
  const value = useMemo(() => ({ open, close }), [open, close]);
  return (
    <Ctx.Provider value={value}>
      {children}
      <AuthPanel open={panel.open} opts={panel.opts} onClose={close} />
    </Ctx.Provider>
  );
}

export function useAuthPanel(): AuthPanelState {
  const v = useContext(Ctx);
  if (!v) throw new Error("useAuthPanel outside AuthPanelProvider");
  return v;
}

function AuthPanel({ open, opts, onClose }: { open: boolean; opts: OpenOptions; onClose(): void }) {
  const t = useTranslations("auth");
  const finish = useFinishAuth();
  const { mounted, state } = usePresence(open, 240);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const back = document.activeElement as HTMLElement | null;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    box.current?.querySelector<HTMLElement>("input, button")?.focus();
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = overflow;
      back?.focus?.();
    };
  }, [open, onClose]);

  if (!mounted) return null;
  const { tab, next } = opts;
  return (
    <div className="fixed inset-0 z-50" data-state={state}>
      <button type="button" aria-label={t("panel.close")} onClick={onClose} tabIndex={-1}
              className="auth-scrim absolute inset-0 bg-black/45 backdrop-blur-[2px]" data-state={state} />
      <div ref={box} role="dialog" aria-modal="true" aria-label={tab === "register" ? t("panel.registerTitle") : t("panel.signinTitle")}
           className="auth-panel absolute inset-y-0 left-0 flex w-full flex-col overflow-y-auto bg-surface shadow-[0_0_60px_-10px_rgb(0_0_0/0.5)] sm:w-[min(100%,560px)] lg:w-1/2"
           data-state={state}>
        <div className="flex items-center justify-between px-6 pt-5 sm:px-10">
          <Logo />
          <button type="button" onClick={onClose} aria-label={t("panel.close")} className="btn-ghost h-10 w-10 p-0">
            <X size={20} />
          </button>
        </div>
        <div className="mx-auto flex w-full max-w-md flex-1 flex-col justify-center px-6 py-8 sm:px-0">
          <AuthForm key={`${tab ?? "signin"}`} initialTab={tab} next={next}
                    onReset={onClose}
                    onDone={(s, type) => { onClose(); finish(s, type, next ?? null, null); }} />
        </div>
      </div>
    </div>
  );
}
