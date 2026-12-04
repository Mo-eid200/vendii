"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { OtpVerify } from "@/components/account/OtpVerify";
import { TrustBadges } from "@/components/TrustBadges";
import { api } from "@/lib/api";

interface Overview {
  verification: { email: string | null; email_verified: boolean; phone: string | null; phone_verified: boolean };
  trust: { score: number | null; badges: string[] };
}

export default function Verification() {
  const t = useTranslations("verify");
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["dashboard"], queryFn: () => api<Overview>("/v1/me/dashboard") });
  const v = q.data?.verification;
  const refresh = () => void qc.invalidateQueries({ queryKey: ["dashboard"] });
  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-[30px] font-bold">{t("title")}</h1>
        <p className="mt-1 max-w-2xl text-ink-soft">{t("intro")}</p>
      </div>
      {q.data && <TrustBadges badges={q.data.trust.badges} max={9} />}
      {v ? (
        <>
          <OtpVerify kind="phone" current={v.phone} verified={v.phone_verified} onDone={refresh} />
          <OtpVerify kind="email" current={v.email} verified={v.email_verified} onDone={refresh} />
        </>
      ) : <div className="skeleton h-40" />}
      <section className="panel p-5 sm:p-6">
        <h2 className="text-lg font-bold">{t("idTitle")}</h2>
        <p className="mt-1 text-sm text-ink-soft">{t("idBody")}</p>
      </section>
    </div>
  );
}
