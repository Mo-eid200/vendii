"use client";

import { useQueryClient } from "@tanstack/react-query";
import { BellRing, Eye, MonitorSmartphone, Volume2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState, type ReactNode } from "react";
import { StatusPicker } from "@/components/live/StatusPicker";
import { Switch } from "@/components/motion/Switch";
import { api } from "@/lib/api";
import { useMyPresence, type MyPresence } from "@/lib/live";
import { play, unlock } from "@/lib/sound";

/** Status, privacy (last seen, read receipts), sounds and desktop alerts. */
export default function MessengerSettings() {
  const t = useTranslations("messenger");
  const qc = useQueryClient();
  const me = useMyPresence();
  const p = me.data;
  const [perm, setPerm] = useState(typeof Notification !== "undefined" ? Notification.permission : "denied");

  async function save(body: Partial<MyPresence>) {
    qc.setQueryData<MyPresence>(["me-presence"], (old) => (old ? { ...old, ...body } : old)); // flip at once
    const out = await api<MyPresence>("/v1/me/presence", { method: "PUT", body }).catch(() => null);
    if (out) qc.setQueryData(["me-presence"], out);
    else void qc.invalidateQueries({ queryKey: ["me-presence"] });
  }
  async function desktop(on: boolean) {
    if (on && typeof Notification !== "undefined" && Notification.permission === "default") {
      setPerm(await Notification.requestPermission());
    }
    await save({ desktop_alerts: on });
  }

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <header>
        <h1 className="text-[28px] font-bold">{t("title")}</h1>
        <p className="mt-1 text-ink-soft">{t("subtitle")}</p>
      </header>

      <section className="panel p-3 sm:p-4">
        <h2 className="px-2 pb-2 pt-1 font-bold">{t("status")}</h2>
        <StatusPicker />
      </section>

      <section className="panel divide-y divide-line">
        <h2 className="px-5 pb-2 pt-4 font-bold">{t("privacy")}</h2>
        <Toggle icon={<Eye size={18} />} title={t("lastSeen")} hint={t("lastSeenHint")} on={p?.show_last_seen ?? true}
                onChange={(v) => void save({ show_last_seen: v })} />
        <Toggle icon={<Eye size={18} />} title={t("receipts")} hint={t("receiptsHint")} on={p?.read_receipts ?? true}
                onChange={(v) => void save({ read_receipts: v })} />
      </section>

      <section className="panel divide-y divide-line">
        <h2 className="px-5 pb-2 pt-4 font-bold">{t("alerts")}</h2>
        <Toggle icon={<Volume2 size={18} />} title={t("sound")} hint={t("soundHint")} on={p?.sound ?? true}
                onChange={(v) => void save({ sound: v })}
                extra={<button type="button" className="text-sm font-semibold text-cobalt" onClick={() => { unlock(); setTimeout(() => play("message"), 30); }}>{t("try")}</button>} />
        <Toggle icon={<MonitorSmartphone size={18} />} title={t("desktop")} on={Boolean(p?.desktop_alerts)} onChange={(v) => void desktop(v)}
                hint={perm === "denied" ? t("desktopBlocked") : t("desktopHint")} />
        <div className="flex items-start gap-3 px-5 py-4 text-sm text-ink-soft"><BellRing size={18} className="mt-0.5 shrink-0" /> {t("muteTip")}</div>
      </section>
    </div>
  );
}

function Toggle({ icon, title, hint, on, onChange, extra }: {
  icon: ReactNode; title: string; hint: string; on: boolean; onChange(v: boolean): void; extra?: ReactNode;
}) {
  return (
    <div className="flex items-start gap-3 px-5 py-4">
      <span className="mt-0.5 text-ink-soft">{icon}</span>
      <div className="min-w-0 flex-1">
        <p className="font-semibold">{title}</p>
        <p className="text-sm text-ink-soft">{hint}</p>
        {extra && <div className="mt-1">{extra}</div>}
      </div>
      <Switch on={on} onChange={onChange} label={title} />
    </div>
  );
}
