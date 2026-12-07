"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, MessageCircle, Phone } from "lucide-react";
import { useTranslations } from "next-intl";
import { OtpVerify } from "@/components/account/OtpVerify";
import { WhatsAppIcon } from "@/components/listing/ListingExtras";
import { api } from "@/lib/api";

export interface Contact { chat: boolean; phone: boolean; whatsapp: boolean }

interface Overview { verification: { phone: string | null; phone_verified: boolean } }

/** How buyers reach the seller. Calls and WhatsApp need a verified phone; VENDII chat is always on. */
export function useContactReady(c: Contact): { ready: boolean; loading: boolean } {
  const q = useQuery({ queryKey: ["dashboard"], queryFn: () => api<Overview>("/v1/me/dashboard") });
  const needsPhone = c.phone || c.whatsapp;
  return { ready: !needsPhone || Boolean(q.data?.verification.phone_verified), loading: q.isLoading };
}

export function ContactChoice({ value, onChange }: { value: Contact; onChange(v: Contact): void }) {
  const t = useTranslations("sell.contact");
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["dashboard"], queryFn: () => api<Overview>("/v1/me/dashboard") });
  const v = q.data?.verification;
  const needsPhone = (value.phone || value.whatsapp) && v && !v.phone_verified;

  const opt = (key: keyof Contact, icon: React.ReactNode, locked = false) => {
    const on = value[key];
    return (
      <button type="button" aria-pressed={on} disabled={locked}
              onClick={() => onChange({ ...value, [key]: !on })}
              className={`flex items-center gap-3 rounded-[var(--radius-control)] border p-3.5 text-start transition ${on ? "border-cobalt bg-cobalt-tint/50" : "border-line-strong hover:border-cobalt/50"} ${locked ? "cursor-default" : ""}`}>
        <span className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full ${on ? "bg-cobalt text-on-cobalt" : "bg-canvas text-ink-soft"}`}>{icon}</span>
        <span className="min-w-0 flex-1">
          <span className="block text-sm font-semibold">{t(`${key}.title`)}</span>
          <span className="block text-[13px] text-ink-soft">{t(`${key}.body`)}</span>
        </span>
        <span className={`flex h-5 w-5 items-center justify-center rounded-md border ${on ? "border-cobalt bg-cobalt text-on-cobalt" : "border-line-strong"}`}>
          {on && <Check size={13} />}
        </span>
      </button>
    );
  };

  return (
    <div className="space-y-3">
      <div className="grid gap-2 sm:grid-cols-3">
        {opt("chat", <MessageCircle size={17} />, true)}
        {opt("phone", <Phone size={17} />)}
        {opt("whatsapp", <WhatsAppIcon size={17} />)}
      </div>
      {needsPhone && (
        <div className="rounded-[var(--radius-card)] border border-signal/50 bg-signal-tint/40 p-4">
          <p className="mb-3 text-sm font-semibold">{t("verifyFirst")}</p>
          <OtpVerify kind="phone" current={v?.phone ?? null} verified={false}
                     onDone={() => void qc.invalidateQueries({ queryKey: ["dashboard"] })} />
        </div>
      )}
    </div>
  );
}
