"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, MessageCircle, Phone } from "lucide-react";
import { useTranslations } from "next-intl";
import { CompanyPhoneCard } from "@/components/account/CompanyPhoneCard";
import { OtpVerify } from "@/components/account/OtpVerify";
import { WhatsAppIcon } from "@/components/listing/ListingExtras";
import { api } from "@/lib/api";
import { useWorkspace } from "@/lib/workspace";

export interface Contact { chat: boolean; phone: boolean; whatsapp: boolean }

interface Overview { verification: { phone: string | null; phone_verified: boolean } }
interface CompanyPhone { contact_phone: string | null; phone_verified: boolean; my_role: string }

/**
 * Whose number buyers would call: a person's own verified phone, or, when acting for a business, the company's number.
 * A company listing never falls back to the number of the colleague who posted it.
 */
function usePhoneSource() {
  const ws = useWorkspace();
  const asBusiness = ws.mode === "business" && ws.business !== null;
  const personal = useQuery({ queryKey: ["dashboard"], queryFn: () => api<Overview>("/v1/me/dashboard"), enabled: !asBusiness });
  const company = useQuery({
    queryKey: ["business", ws.business?.account_id],
    queryFn: () => api<CompanyPhone>("/v1/business"),
    enabled: asBusiness,
  });
  return asBusiness
    ? { asBusiness, loading: company.isLoading, verified: Boolean(company.data?.phone_verified), company: company.data,
        personal: undefined, accountId: ws.business?.account_id }
    : { asBusiness, loading: personal.isLoading, verified: Boolean(personal.data?.verification.phone_verified), company: undefined,
        personal: personal.data?.verification, accountId: undefined };
}

/** How buyers reach the seller. Calls and WhatsApp need a verified number; VENDII chat is always on. */
export function useContactReady(c: Contact): { ready: boolean; loading: boolean } {
  const src = usePhoneSource();
  const needsPhone = c.phone || c.whatsapp;
  return { ready: !needsPhone || src.verified, loading: src.loading };
}

export function ContactChoice({ value, onChange }: { value: Contact; onChange(v: Contact): void }) {
  const t = useTranslations("sell.contact");
  const qc = useQueryClient();
  const src = usePhoneSource();
  const needsPhone = (value.phone || value.whatsapp) && !src.loading && !src.verified;
  const canManage = src.company?.my_role === "owner" || src.company?.my_role === "admin";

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
      {src.asBusiness && src.verified && (value.phone || value.whatsapp) && (
        <p className="text-[13px] text-ink-soft">{t("companyNumber")} <span dir="ltr" className="tabular">{src.company?.contact_phone}</span></p>
      )}
      {needsPhone && src.asBusiness && src.company && (
        <div className="rounded-[var(--radius-card)] border border-signal/50 bg-signal-tint/40 p-4">
          <p className="mb-3 text-sm font-semibold">{canManage ? t("companyVerifyFirst") : t("companyAskManager")}</p>
          {canManage && (
            <CompanyPhoneCard business={src.company} canManage
                              onChange={(out) => qc.setQueryData(["business", src.accountId], out)} />
          )}
        </div>
      )}
      {needsPhone && !src.asBusiness && (
        <div className="rounded-[var(--radius-card)] border border-signal/50 bg-signal-tint/40 p-4">
          <p className="mb-3 text-sm font-semibold">{t("verifyFirst")}</p>
          <OtpVerify kind="phone" current={src.personal?.phone ?? null} verified={false}
                     onDone={() => void qc.invalidateQueries({ queryKey: ["dashboard"] })} />
        </div>
      )}
    </div>
  );
}
