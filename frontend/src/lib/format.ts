import type { I18nLabel, Money } from "./types";

export const MINOR: Record<string, number> = { EUR: 2, ALL: 2, USD: 2, GBP: 2, JPY: 0 };

/** Minor units → localized string. Whole amounts drop the decimals ("€150,000" not "€150,000.00"). */
export function formatMoney(m: Pick<Money, "amount" | "currency">, locale: string): string | null {
  if (m.amount == null || !m.currency) return null;
  const digits = MINOR[m.currency] ?? 2;
  const major = m.amount / 10 ** digits;
  const whole = Number.isInteger(major);
  return new Intl.NumberFormat(intlLocale(locale), {
    style: "currency",
    currency: m.currency,
    minimumFractionDigits: whole ? 0 : digits,
    maximumFractionDigits: whole ? 0 : digits,
  }).format(major);
}

/** Minor units → the plain number a person types back into a price field ("150000", "99.5"). */
export function fromMinor(amount: number, currency: string): string {
  const digits = MINOR[currency] ?? 2;
  return String(amount / 10 ** digits);
}

/** Human input in major units → minor units, without float drift. */
export function toMinor(input: string, currency: string): number | null {
  const cleaned = input.replace(/[\s'_]/g, "").replace(/,(?=\d{3}\b)/g, "").replace(",", ".");
  if (!/^\d+(\.\d+)?$/.test(cleaned)) return null;
  const digits = MINOR[currency] ?? 2;
  const [whole = "0", frac = ""] = cleaned.split(".");
  return Number(whole) * 10 ** digits + Number((frac + "0".repeat(digits)).slice(0, digits) || 0);
}

export function pick(label: I18nLabel | null | undefined, locale: string): string {
  if (!label) return "";
  return label[locale] ?? label.en ?? Object.values(label)[0] ?? "";
}

/** A percentage as a person reads it: 2.5 → "2.5%" ("2,5 %" in Italian, Arabic digits in Arabic). */
export function formatPercent(value: number, locale: string): string {
  return new Intl.NumberFormat(intlLocale(locale), { style: "percent", maximumFractionDigits: 2 }).format(value / 100);
}

export function intlLocale(locale: string): string {
  return { sq: "sq-AL", en: "en-GB", it: "it-IT", ar: "ar" }[locale] ?? locale;
}

const UNIT_LABEL: Record<string, string> = { m2: "m²", ft2: "ft²", km: "km", mi: "mi", kW: "kW", hp: "hp", kWh: "kWh" };
const TO_DISPLAY: Record<string, (v: number) => number> = {
  "m2>ft2": (v) => v / 0.09290304,
  "km>mi": (v) => v / 1.609344,
  "kW>hp": (v) => v / 0.745699872,
};

export function formatMeasure(value: number, canonical: string, locale: string, display = canonical): string {
  const conv = TO_DISPLAY[`${canonical}>${display}`];
  const v = conv ? conv(value) : value;
  return `${new Intl.NumberFormat(intlLocale(locale), { maximumFractionDigits: v < 10 ? 1 : 0 }).format(v)} ${UNIT_LABEL[display] ?? display}`;
}

export function relativeTime(iso: string, locale: string): string {
  const diff = (new Date(iso).getTime() - Date.now()) / 1000;
  const rtf = new Intl.RelativeTimeFormat(intlLocale(locale), { numeric: "auto" });
  const steps: [Intl.RelativeTimeFormatUnit, number][] = [["minute", 60], ["hour", 3600], ["day", 86400], ["week", 604800], ["month", 2592000]];
  let unit: Intl.RelativeTimeFormatUnit = "second";
  let value = diff;
  for (const [u, s] of steps) {
    if (Math.abs(diff) >= s) {
      unit = u;
      value = diff / s;
    }
  }
  return rtf.format(Math.round(value), unit);
}

/** A listing code as people read and say it: VH482913 → VH-482913 (older random codes stay as they are). */
export function displayCode(code: string | null | undefined): string {
  if (!code) return "";
  const m = /^([A-Z]{2})(\d{6,8})$/.exec(code);
  return m ? `${m[1]}-${m[2]}` : code;
}
