"use client";

import { ArrowLeft, Building2, Check, Loader2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";
import { BusinessForm, businessBody, EMPTY_BUSINESS, type BusinessFields } from "@/components/account/BusinessForm";
import { Link, useRouter } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { useWorkspace } from "@/lib/workspace";

/** Open a business account next to your personal one. You become its owner and switch to it. */
export default function NewBusinessPage() {
  const t = useTranslations("business");
  const router = useRouter();
  const ws = useWorkspace();
  const [form, setForm] = useState<BusinessFields>(EMPTY_BUSINESS);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErrors({});
    setError(null);
    try {
      const out = await api<{ account_id: string }>("/v1/businesses", { method: "POST", body: businessBody(form), actingAccount: "" });
      await ws.refresh();
      ws.switchToBusiness(out.account_id);
      router.push("/account/business?welcome=1");
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.problem.code === "org_exists") setErrors({ registration_number: t("errors.orgExists") });
        else if (err.problem.code === "too_many_businesses") setError(t("errors.tooMany"));
        else {
          const f = err.fieldErrors();
          setErrors(Object.fromEntries(Object.keys(f).map((k) => [k.split(".").at(-1) ?? k, t("errors.invalid")])));
          if (!Object.keys(f).length) setError(err.problem.title);
        }
      } else setError(t("errors.network"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-6">
      <Link href="/account" className="inline-flex items-center gap-1.5 text-sm text-ink-soft hover:text-ink"><ArrowLeft size={15} className="rtl:rotate-180" /> {t("back")}</Link>
      <header className="flex items-start gap-4">
        <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-cobalt-tint text-cobalt"><Building2 size={24} /></span>
        <div>
          <h1 className="text-[30px] font-bold leading-tight">{t("newTitle")}</h1>
          <p className="mt-1 max-w-2xl text-ink-soft">{t("newIntro")}</p>
        </div>
      </header>

      <ul className="grid gap-3 sm:grid-cols-3">
        {(["perk1", "perk2", "perk3"] as const).map((k) => (
          <li key={k} className="panel flex items-start gap-2.5 p-3.5 text-sm">
            <Check size={16} className="mt-0.5 shrink-0 text-cobalt" /> {t(k)}
          </li>
        ))}
      </ul>

      <section className="card p-6 sm:p-7">
        <BusinessForm value={form} onChange={setForm} errors={errors} disabled={busy} />
      </section>

      {error && <p className="rounded-lg bg-danger-tint p-3 text-sm text-danger" role="alert">{error}</p>}
      <div className="flex flex-wrap items-center gap-3">
        <button type="submit" className="btn-primary" disabled={busy || form.legal_name.trim().length < 2 || !form.logo_media_id}>
          {busy ? <Loader2 size={18} className="animate-spin" /> : <Building2 size={18} />} {t("create")}
        </button>
        <p className="text-sm text-ink-faint">{t("createHint")}</p>
      </div>
    </form>
  );
}
