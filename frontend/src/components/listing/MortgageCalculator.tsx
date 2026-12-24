"use client";

import { useLocale, useTranslations } from "next-intl";
import { useId, useState } from "react";
import { formatMoney } from "@/lib/format";

/** Annuity payment = P·r / (1 − (1+r)^−n). Indicative only; banks add fees and insurance. */
export function monthlyPayment(principal: number, annualRatePct: number, years: number): number {
  const n = years * 12;
  const r = annualRatePct / 100 / 12;
  if (n <= 0) return 0;
  if (r === 0) return principal / n;
  return (principal * r) / (1 - (1 + r) ** -n);
}

/** A home loan by default; for a vehicle the same calculator with car-loan terms (shorter, smaller deposit). */
export function MortgageCalculator({ price, currency, kind = "home" }: { price: number; currency: string; kind?: "home" | "car" }) {
  const car = kind === "car";
  const t = useTranslations(car ? "carLoan" : "mortgage");
  const locale = useLocale();
  const id = useId();
  const [downPct, setDownPct] = useState(car ? 20 : 30);
  const [rate, setRate] = useState(car ? 7 : 4.5);
  const [years, setYears] = useState(car ? 5 : 25);
  const loan = Math.round(price * (1 - downPct / 100));
  const pay = Math.round(monthlyPayment(loan, rate, years));
  const fmt = (v: number) => formatMoney({ amount: v, currency }, locale);
  return (
    <section className="panel p-5" aria-labelledby={`${id}-t`}>
      <h2 id={`${id}-t`} className="text-lg font-bold">{t("title")}</h2>
      <p className="mt-3 display text-3xl font-bold tabular">{fmt(pay)}<span className="text-base font-medium text-ink-soft"> {t("perMonth")}</span></p>
      <div className="mt-4 grid gap-4 sm:grid-cols-3">
        <Slider id={`${id}-d`} label={t("down")} value={downPct} min={0} max={80} step={5} suffix="%" onChange={setDownPct} />
        <Slider id={`${id}-r`} label={t("rate")} value={rate} min={1} max={12} step={0.1} suffix="%" onChange={setRate} />
        <Slider id={`${id}-y`} label={t("years")} value={years} min={car ? 1 : 5} max={car ? 8 : 35} step={1} suffix="" onChange={setYears} />
      </div>
      <p className="mt-3 text-sm text-ink-soft">{t("loan", { amount: fmt(loan) ?? "" })} {t("disclaimer")}</p>
    </section>
  );
}

function Slider({ id, label, value, min, max, step, suffix, onChange }: {
  id: string; label: string; value: number; min: number; max: number; step: number; suffix: string; onChange(v: number): void;
}) {
  return (
    <div>
      <label htmlFor={id} className="flex justify-between text-sm"><span className="text-ink-soft">{label}</span><span className="font-semibold tabular">{value}{suffix}</span></label>
      <input id={id} type="range" min={min} max={max} step={step} value={value} onChange={(e) => onChange(Number(e.target.value))}
             className="mt-2 w-full accent-[var(--color-cobalt)]" />
    </div>
  );
}
