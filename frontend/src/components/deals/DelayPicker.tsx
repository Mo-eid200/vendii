"use client";

import { useTranslations } from "next-intl";

export const DELAYS = [0, 15, 60, 180, 720, 1440] as const;

/** How long the agent waits before each answer, so it doesn't reply in a second like a machine. */
export function DelayPicker({ id, value, onChange }: { id: string; value: number; onChange(minutes: number): void }) {
  const t = useTranslations("deals");
  return (
    <div>
      <label className="label" htmlFor={id}>{t("replyDelay")}</label>
      <select id={id} className="field" value={value} onChange={(e) => onChange(Number(e.target.value))}>
        {DELAYS.map((m) => <option key={m} value={m}>{t(`delay.${m}`)}</option>)}
      </select>
      <p className="hint">{t("replyDelayHint")}</p>
    </div>
  );
}

/** "Right away", "1 hour"… for a delay that may not be one of the picker's values. */
export function delayLabel(t: (key: string) => string, minutes: number): string {
  const known = (DELAYS as readonly number[]).includes(minutes);
  return t(`delay.${known ? minutes : 60}`);
}
