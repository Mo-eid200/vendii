"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link2 } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useState } from "react";
import { api, ApiError } from "@/lib/api";

type P = "google" | "apple" | "microsoft";

/** Connect or disconnect Google / Apple / Microsoft for this account. */
export function SignInMethods() {
  const t = useTranslations("security");
  const ta = useTranslations("auth");
  const locale = useLocale();
  const qc = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const q = useQuery({
    queryKey: ["sign-in-methods"],
    queryFn: () => api<{ available: P[]; connected: { provider: P; email: string | null }[] }>("/v1/me/sign-in-methods"),
  });
  if (!q.data?.available.length) return null;
  const connected = new Map(q.data.connected.map((c) => [c.provider, c]));
  async function connect(p: P) {
    setError(null);
    try {
      const r = await api<{ url: string }>(`/v1/me/sign-in-methods/${p}/connect`, { method: "POST", query: { locale } });
      window.location.assign(r.url);
    } catch (e) {
      setError(e instanceof ApiError ? e.problem.title : null);
    }
  }
  async function unlink(p: P) {
    setError(null);
    try {
      await api(`/v1/me/sign-in-methods/${p}`, { method: "DELETE" });
      await qc.invalidateQueries({ queryKey: ["sign-in-methods"] });
    } catch (e) {
      setError(e instanceof ApiError ? e.problem.title : null);
    }
  }
  return (
    <section className="panel space-y-3 p-5 sm:p-6">
      <h2 className="flex items-center gap-2 text-lg font-bold"><Link2 size={18} /> {t("methodsTitle")}</h2>
      <p className="text-sm text-ink-soft">{t("methodsHint")}</p>
      <ul className="divide-y divide-line">
        {q.data.available.map((p) => {
          const c = connected.get(p);
          return (
            <li key={p} className="flex items-center gap-3 py-3">
              <span className="min-w-0 flex-1">
                <span className="block font-semibold">{ta(`provider.${p}`)}</span>
                <span className="block truncate text-sm text-ink-soft">{c ? (c.email ?? t("connected")) : t("notConnected")}</span>
              </span>
              {c
                ? <button type="button" className="chip" onClick={() => void unlink(p)}>{t("disconnect")}</button>
                : <button type="button" className="chip border-transparent bg-cobalt text-on-cobalt" onClick={() => void connect(p)}>{t("connect")}</button>}
            </li>
          );
        })}
      </ul>
      {error && <p className="text-sm text-danger" role="alert">{error}</p>}
    </section>
  );
}
