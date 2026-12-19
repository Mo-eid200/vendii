"use client";

import { useQuery } from "@tanstack/react-query";
import { Check, Copy, Download, KeyRound, ShieldCheck, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";
import { useRouter } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useWorkspace } from "@/lib/workspace";
import { QrCode } from "@/components/account/QrCode";
import { SignInMethods } from "@/components/account/SignInMethods";

/** The account the authenticator entry is named after: the part of the otpauth:// link after "VENDII:". */
function accountOf(uri: string): string {
  const label = decodeURIComponent(uri.replace(/^otpauth:\/\/totp\//, "").split("?")[0] ?? "");
  return label.includes(":") ? label.slice(label.indexOf(":") + 1) : label;
}

/** Two-step sign-in, a copy of your data, and closing your account. */
export default function Security() {
  const t = useTranslations("security");
  const { signIn, signOut } = useAuth();
  const ws = useWorkspace();
  // Two-step sign-in belongs to the person, so it shows the same in the personal and the company menu. Downloading
  // data and closing the account are about the personal account, so they stay there.
  const personal = ws.mode === "personal";
  const router = useRouter();
  const dash = useQuery({ queryKey: ["dashboard"], queryFn: () => api<{ verification: { mfa_enabled: boolean } }>("/v1/me/dashboard") });
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null);
  const [code, setCode] = useState("");
  const [recovery, setRecovery] = useState<string[] | null>(null);
  const [copied, setCopied] = useState<"key" | "codes" | null>(null);
  const [confirmText, setConfirmText] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [enabledNow, setEnabledNow] = useState(false);
  const mfaOn = dash.data?.verification.mfa_enabled || enabledNow;

  async function confirmMfa(e: FormEvent) {
    e.preventDefault();
    try {
      const r = await api<{ recovery_codes: string[]; session: Parameters<typeof signIn>[0] }>("/v1/me/mfa/totp/confirm", { method: "POST", body: { code } });
      signIn(r.session);
      setEnabledNow(true);
      setRecovery(r.recovery_codes);
      setSetup(null);
    } catch (err) {
      setMsg(err instanceof ApiError ? err.problem.title : t("wrongCode"));
    }
  }

  /** A new key each time: setting up again replaces a key that was never confirmed, so an old one stops working. */
  async function startSetup() {
    setMsg(null);
    setCode("");
    try {
      setSetup(await api<{ secret: string; otpauth_uri: string }>("/v1/me/mfa/totp/setup", { method: "POST", body: {} }));
    } catch (err) {
      setMsg(err instanceof ApiError ? err.problem.title : t("failed"));
    }
  }

  async function copy(text: string, what: "key" | "codes") {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(what);
      setTimeout(() => setCopied(null), 2000);
    } catch { /* clipboard blocked: the text is still on screen to copy by hand */ }
  }

  function downloadCodes(codes: string[]) {
    const text = `${t("recoveryFileTitle")}\n${t("recoveryBody")}\n\n${codes.join("\n")}\n`;
    const url = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: "vendii-recovery-codes.txt" });
    a.click();
    URL.revokeObjectURL(url);
  }

  async function exportData() {
    const data = await api<unknown>("/v1/me/export");
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: "vendii-my-data.json" });
    a.click();
    URL.revokeObjectURL(url);
  }

  async function deleteAccount(e: FormEvent) {
    e.preventDefault();
    try {
      await api("/v1/me/delete", { method: "POST", body: { confirm: "DELETE" } });
      await signOut();
      router.replace("/");
    } catch (err) {
      setMsg(err instanceof ApiError ? err.problem.title : t("failed"));
    }
  }

  return (
    <div className="space-y-5">
      <h1 className="text-[30px] font-bold">{t("title")}</h1>

      <section className="panel space-y-4 p-5 sm:p-6">
        <div className="flex items-start gap-3">
          <KeyRound className="mt-0.5 text-cobalt" />
          <div className="me-auto">
            <h2 className="text-lg font-bold">{t("mfaTitle")}</h2>
            <p className="text-sm text-ink-soft">{t("mfaBody")}</p>
            {ws.isStaff && <p className="mt-1 text-sm text-ink-soft">{t("mfaStaff")}</p>}
          </div>
          {mfaOn && <span className="badge-trust"><ShieldCheck size={14} /> {t("on")}</span>}
        </div>
        {!mfaOn && !setup && (
          <button className="btn-primary" onClick={() => void startSetup()}>{t("turnOn")}</button>
        )}
        {setup && (
          <form onSubmit={confirmMfa} className="flex flex-col gap-6 sm:flex-row sm:items-start">
            <QrCode value={setup.otpauth_uri} label={t("qrLabel")} />
            <div className="min-w-0 flex-1 space-y-4">
              <ol className="list-decimal space-y-3 ps-5 text-sm">
                <li>{t("step1")}</li>
                <li>
                  {t("stepScan")}{" "}
                  <a className="font-semibold text-cobalt sm:hidden" href={setup.otpauth_uri}>{t("openApp")}</a>
                  <span className="mt-2 block text-ink-soft">{t("step2")}</span>
                  <span className="mt-1.5 flex flex-wrap items-center gap-2">
                    <code className="rounded bg-canvas px-2 py-1 font-mono text-[13px] tracking-wider break-all" dir="ltr">{setup.secret}</code>
                    <button type="button" className="btn-ghost h-8 px-2 text-xs" onClick={() => void copy(setup.secret, "key")}>
                      {copied === "key" ? <Check size={14} /> : <Copy size={14} />} {copied === "key" ? t("copied") : t("copy")}
                    </button>
                  </span>
                  <span className="mt-1 block text-xs text-ink-faint">{t("keyAccount", { email: accountOf(setup.otpauth_uri) })}</span>
                </li>
                <li>{t("step3")}</li>
              </ol>
              <div className="flex flex-wrap gap-2">
                <input className="field w-40 text-center tracking-[0.4em] tabular" inputMode="numeric" autoComplete="one-time-code" maxLength={6}
                       value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} aria-label={t("code")} dir="ltr" autoFocus />
                <button className="btn-primary" disabled={code.length !== 6}>{t("confirm")}</button>
                <button type="button" className="btn-ghost" onClick={() => { setSetup(null); setCode(""); setMsg(null); }}>{t("cancel")}</button>
              </div>
              {msg && <p className="text-sm text-danger" role="alert">{msg}</p>}
              <p className="border-t border-line pt-3 text-sm text-ink-soft">
                {t("newKeyHint")}{" "}
                <button type="button" className="font-semibold text-cobalt" onClick={() => void startSetup()}>{t("newKey")}</button>
              </p>
            </div>
          </form>
        )}
        {recovery && (
          <div className="space-y-3 rounded-[var(--radius-control)] bg-signal-tint p-4">
            <div>
              <p className="font-semibold">{t("recoveryTitle")}</p>
              <p className="text-sm">{t("recoveryBody")}</p>
            </div>
            <ul className="grid grid-cols-2 gap-1 font-mono text-sm sm:grid-cols-5" dir="ltr">{recovery.map((c) => <li key={c}>{c}</li>)}</ul>
            <div className="flex flex-wrap gap-2">
              <button type="button" className="btn-outline h-9 text-sm" onClick={() => downloadCodes(recovery)}>
                <Download size={15} /> {t("downloadCodes")}
              </button>
              <button type="button" className="btn-outline h-9 text-sm" onClick={() => void copy(recovery.join("\n"), "codes")}>
                {copied === "codes" ? <Check size={15} /> : <Copy size={15} />} {copied === "codes" ? t("copied") : t("copyCodes")}
              </button>
              <button type="button" className="btn-primary h-9 text-sm" onClick={() => setRecovery(null)}>{t("savedCodes")}</button>
            </div>
          </div>
        )}
      </section>

      <SignInMethods />
      {personal ? (<>
      <section className="panel space-y-3 p-5 sm:p-6">
        <h2 className="text-lg font-bold">{t("exportTitle")}</h2>
        <p className="text-sm text-ink-soft">{t("exportBody")}</p>
        <button className="btn-outline" onClick={() => void exportData().catch(() => setMsg(t("failed")))}><Download size={16} /> {t("export")}</button>
      </section>

      <section className="panel space-y-3 border-danger/30 p-5 sm:p-6">
        <h2 className="text-lg font-bold text-danger">{t("deleteTitle")}</h2>
        <p className="text-sm text-ink-soft">{t("deleteBody")}</p>
        <form onSubmit={deleteAccount} className="flex flex-wrap gap-2">
          <input className="field max-w-xs" value={confirmText} onChange={(e) => setConfirmText(e.target.value)} placeholder="DELETE" dir="ltr" aria-label={t("typeDelete")} />
          <button className="btn-danger" disabled={confirmText !== "DELETE"}><Trash2 size={16} /> {t("delete")}</button>
        </form>
        <p className="text-xs text-ink-soft">{t("typeDelete")}</p>
      </section>
      </>) : (
        <p className="text-sm text-ink-soft">{t("personalOnly")}</p>
      )}
      {msg && !setup && <p className="text-sm text-danger" role="alert">{msg}</p>}
    </div>
  );
}
