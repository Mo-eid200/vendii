"use client";

import { useQuery } from "@tanstack/react-query";
import { useLocale, useTranslations } from "next-intl";
import type { ReactNode } from "react";
import { api, API_URL } from "@/lib/api";

type Provider = "google" | "apple" | "microsoft";

/** "Continue with Google / Apple / Microsoft". Only providers whose keys are configured on the API appear. */
export function SocialSignIn({ next }: { next?: string | null }) {
  const t = useTranslations("auth");
  const locale = useLocale();
  const { data } = useQuery({
    queryKey: ["oauth-providers"],
    queryFn: () => api<{ providers: Provider[]; otp_channels?: string[] }>("/v1/auth/oauth/providers"),
    staleTime: 10 * 60_000,
  });
  const providers = data?.providers ?? [];
  if (!providers.length) return null;
  const href = (p: Provider) => {
    const u = new URL(`/v1/auth/oauth/${p}/start`, API_URL);
    u.searchParams.set("locale", locale);
    if (next && next.startsWith("/") && !next.startsWith("//")) u.searchParams.set("next", next);
    return u.toString();
  };
  return (
    <div className="space-y-2.5">
      {providers.map((p) => (
        <a key={p} href={href(p)}
           className={`flex h-12 w-full items-center justify-center gap-3 rounded-[var(--radius-control)] text-[15px] font-semibold transition ${
             p === "apple" ? "bg-[#000] text-white hover:bg-[#1c1c1e] ring-1 ring-white/10" : "bg-white text-[#1f1f1f] ring-1 ring-[#dadce0] hover:bg-[#f7f8fa]"}`}>
          {ICON[p]} {t(`continueWith.${p}`)}
        </a>
      ))}
      <div className="flex items-center gap-3 py-1 text-xs text-ink-faint">
        <span className="h-px flex-1 bg-line" /> {t("or")} <span className="h-px flex-1 bg-line" />
      </div>
    </div>
  );
}

const ICON: Record<Provider, ReactNode> = {
  google: (
    <svg width="18" height="18" viewBox="0 0 48 48" aria-hidden>
      <path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3 0 5.8 1.1 7.9 3l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z" />
      <path fill="#FF3D00" d="m6.3 14.7 6.6 4.8C14.7 15.1 19 12 24 12c3 0 5.8 1.1 7.9 3l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z" />
      <path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-8l-6.5 5C9.5 39.6 16.2 44 24 44z" />
      <path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z" />
    </svg>
  ),
  apple: (
    <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden fill="currentColor">
      <path d="M16.4 12.6c0-2.6 2.1-3.8 2.2-3.9-1.2-1.8-3.1-2-3.7-2-1.6-.2-3.1.9-3.9.9-.8 0-2-.9-3.4-.9-1.7 0-3.3 1-4.2 2.6-1.8 3.1-.5 7.8 1.3 10.3.9 1.2 1.9 2.6 3.2 2.6 1.3-.1 1.8-.8 3.4-.8 1.6 0 2 .8 3.4.8 1.4 0 2.3-1.3 3.1-2.5 1-1.4 1.4-2.8 1.4-2.9 0 0-2.7-1-2.8-4.2zM13.9 5c.7-.9 1.2-2 1-3.2-1 0-2.3.7-3 1.6-.7.8-1.2 2-1.1 3.1 1.2.1 2.3-.6 3.1-1.5z" />
    </svg>
  ),
  microsoft: (
    <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden>
      <path fill="#F25022" d="M2 2h9.5v9.5H2z" /><path fill="#7FBA00" d="M12.5 2H22v9.5h-9.5z" />
      <path fill="#00A4EF" d="M2 12.5h9.5V22H2z" /><path fill="#FFB900" d="M12.5 12.5H22V22h-9.5z" />
    </svg>
  ),
};
