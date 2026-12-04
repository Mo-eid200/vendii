"use client";

import { useQueryClient } from "@tanstack/react-query";
import { Bot, Lock, Radar } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";
import { api, ApiError } from "@/lib/api";
import { toMinor } from "@/lib/format";
import type { Hunt, Strategy } from "@/lib/types";
import { Collapse } from "@/components/motion/Collapse";
import { StrategyPicker } from "./StrategyPicker";

/** On a saved search: let an agent negotiate on new matches, up to a sealed budget. */
export function HuntButton({ savedSearchId, hunt }: { savedSearchId: string; hunt?: Hunt }) {
  const t = useTranslations("deals");
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [budget, setBudget] = useState("");
  const [discount, setDiscount] = useState(12);
  const [strategy, setStrategy] = useState<Strategy>("balanced");
  const [error, setError] = useState<string | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["hunts"] });

  if (hunt && hunt.status !== "ended") {
    const active = hunt.status === "active";
    return (
      <button type="button" className={`chip ${active ? "border-transparent bg-trust-tint text-trust" : ""}`}
              onClick={async () => { await api(`/v1/hunts/${hunt.id}`, { method: "PATCH", body: { status: active ? "paused" : "active" } }); await refresh(); }}>
        <Radar size={14} className={active ? "animate-pulse" : ""} /> {active ? t("huntOn") : t("huntPaused")}
      </button>
    );
  }
  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const max = toMinor(budget, "EUR");
    if (!max) return;
    try {
      await api("/v1/hunts", { method: "POST", body: { saved_search_id: savedSearchId, max_amount: max, currency: "EUR",
                                                        opening_discount_pct: discount, strategy } });
      setOpen(false);
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.title : t("errorGeneric"));
    }
  }
  return (
    <>
      <button type="button" className="chip border-transparent bg-cobalt text-on-cobalt" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
        <Bot size={14} /> {t("letAgentHunt")}
      </button>
      <Collapse open={open} className="basis-full">
        <form onSubmit={submit} className="mt-3 space-y-4 rounded-[var(--radius-card)] bg-canvas p-4 ring-1 ring-line">
          <p className="text-sm text-ink-soft">{t("huntHow")}</p>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="label" htmlFor={`b-${savedSearchId}`}>{t("maxPrice")}</label>
              <input id={`b-${savedSearchId}`} className="field" inputMode="decimal" value={budget} onChange={(e) => setBudget(e.target.value)} required placeholder="EUR" />
              <p className="hint flex items-center gap-1.5"><Lock size={12} /> {t("limitSealed")}</p>
            </div>
            <div>
              <label className="label" htmlFor={`d-${savedSearchId}`}>{t("openBelow", { pct: discount })}</label>
              <input id={`d-${savedSearchId}`} type="range" min={0} max={30} step={1} value={discount}
                     onChange={(e) => setDiscount(Number(e.target.value))} className="mt-3 w-full accent-[var(--cobalt)]" />
            </div>
          </div>
          <StrategyPicker value={strategy} onChange={setStrategy} />
          {error && <p className="text-sm text-danger" role="alert">{error}</p>}
          <button type="submit" className="btn-primary w-full"><Radar size={16} /> {t("startHunt")}</button>
          <p className="text-xs text-ink-faint">{t("agentNeverCloses")}</p>
        </form>
      </Collapse>
    </>
  );
}
