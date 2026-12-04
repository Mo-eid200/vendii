"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, CircleAlert, CircleDashed, Rocket } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useState } from "react";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { pick } from "@/lib/format";
import type { I18nLabel } from "@/lib/types";

interface Row { code: string; name_i18n: I18nLabel; launch_status: string; is_active: boolean; default_currency: string; domain: string | null }
interface Readiness {
  code: string; launch_status: string; ready: boolean; blockers: string[];
  items: { key: string; ok: boolean; severity: "blocker" | "warning"; fix: string | null; params: Record<string, unknown> }[];
}

/**
 * Add a country in three steps: create it (Countries table), copy everything from a live country
 * (categories, homepage, packages, commission rules, prices converted at today's rate), then go live
 * once every blocker on the checklist is green.
 */
export default function CountriesLaunch() {
  const t = useTranslations("admin");
  const locale = useLocale();
  const qc = useQueryClient();
  const list = useQuery({ queryKey: ["admin-countries"], queryFn: () => api<{ items: Row[] }>("/v1/admin/r/countries", { query: { limit: 100 } }) });
  const [sel, setSel] = useState<string | null>(null);
  const [copyFrom, setCopyFrom] = useState("AL");
  const [msg, setMsg] = useState<string | null>(null);
  const ready = useQuery({
    queryKey: ["readiness", sel], enabled: Boolean(sel),
    queryFn: () => api<Readiness>(`/v1/admin/countries/${sel}/readiness`),
  });
  const live = (list.data?.items ?? []).filter((c) => c.launch_status === "live");

  async function launch(goLive: boolean) {
    setMsg(null);
    try {
      await api(`/v1/admin/countries/${sel}/launch`, { method: "POST", body: { copy_from: goLive ? null : copyFrom, go_live: goLive } });
      await qc.invalidateQueries({ queryKey: ["readiness", sel] });
      await qc.invalidateQueries({ queryKey: ["admin-countries"] });
      setMsg(goLive ? t("countryLive") : t("countryCopied"));
    } catch (e) {
      setMsg(e instanceof ApiError ? e.problem.title : "error");
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <div className="me-auto">
          <h1 className="text-2xl font-bold">{t("countriesLaunch")}</h1>
          <p className="text-ink-soft">{t("countriesIntro")}</p>
        </div>
        <Link href="/admin/r/countries" className="btn-outline">{t("addCountry")}</Link>
      </div>
      <div className="grid gap-6 lg:grid-cols-[320px_minmax(0,1fr)]">
        <ul className="space-y-2">
          {(list.data?.items ?? []).map((c) => (
            <li key={c.code}>
              <button onClick={() => setSel(c.code)} aria-pressed={sel === c.code}
                      className={`panel flex w-full items-center gap-3 p-3 text-start ${sel === c.code ? "border-cobalt ring-2 ring-cobalt/20" : ""}`}>
                <span className="font-mono text-sm font-bold">{c.code}</span>
                <span className="min-w-0 flex-1 truncate">{pick(c.name_i18n, locale)}</span>
                <span className={`badge h-6 px-2 text-xs ${c.launch_status === "live" ? "bg-trust-tint text-trust" : "bg-canvas text-ink-soft"}`}>{t(`launch.${c.launch_status}`)}</span>
              </button>
            </li>
          ))}
        </ul>
        {sel && ready.data ? (
          <section className="panel space-y-5 p-5">
            <h2 className="text-xl font-bold">{sel}</h2>
            <ol className="space-y-2">
              {ready.data.items.map((i) => (
                <li key={i.key} className="flex items-start gap-3">
                  {i.ok ? <CheckCircle2 size={20} className="text-trust" /> : i.severity === "blocker" ? <CircleAlert size={20} className="text-danger" /> : <CircleDashed size={20} className="text-ink-soft" />}
                  <span className="min-w-0 flex-1">
                    <span className="block font-medium">{t.has(`readiness.${i.key}`) ? t(`readiness.${i.key}`, Object.fromEntries(Object.entries(i.params).map(([k, v]) => [k, Array.isArray(v) ? v.join(", ") : String(v)]))) : i.key}</span>
                    {!i.ok && i.fix && <Link href={`/admin/r/${i.fix}`} className="text-sm font-semibold text-cobalt">{t("fixThis")}</Link>}
                  </span>
                </li>
              ))}
            </ol>
            {ready.data.launch_status !== "live" && (
              <div className="flex flex-wrap items-center gap-2 border-t border-line pt-4">
                <label className="text-sm text-ink-soft" htmlFor="copy">{t("copyFrom")}</label>
                <select id="copy" className="field h-10 w-auto" value={copyFrom} onChange={(e) => setCopyFrom(e.target.value)}>
                  {live.map((c) => <option key={c.code} value={c.code}>{c.code}</option>)}
                </select>
                <button className="btn-outline h-10" onClick={() => void launch(false)}>{t("copySetup")}</button>
                <button className="btn-primary ms-auto h-10" disabled={!ready.data.ready} onClick={() => void launch(true)}>
                  <Rocket size={16} /> {t("goLive")}
                </button>
              </div>
            )}
            {msg && <p className="text-sm" role="status">{msg}</p>}
          </section>
        ) : (
          <p className="panel p-8 text-center text-ink-soft">{t("pickCountry")}</p>
        )}
      </div>
    </div>
  );
}
