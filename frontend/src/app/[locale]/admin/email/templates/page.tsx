"use client";

import { useQuery } from "@tanstack/react-query";
import { FileText, Loader2, Search, Send } from "lucide-react";
import { useTranslations } from "next-intl";
import { useDeferredValue, useMemo, useState } from "react";
import { EmailTabs } from "@/components/admin/EmailTabs";
import { useToast } from "@/components/admin/ui";
import { ProblemNote } from "@/components/billing/bits";
import { api, ApiError } from "@/lib/api";

interface Entry {
  name: string; template: string; variant: string | null; group: string; badge: string; tone: string;
  sender: string; reply_to: string | null; languages: string[];
}
interface Shown { name: string; locale: string; subject: string; html: string; text: string }

const GROUP_ORDER = ["account", "security", "team", "listings", "rentals", "deals", "jobs", "activity", "billing", "marketing", "staff"];
const LANG_NAME: Record<string, string> = { en: "English", sq: "Shqip", it: "Italiano", ar: "العربية" };

/** "security_alert.password_changed" → "Security alert · password changed". */
const pretty = (name: string) => {
  const [tpl, variant] = name.split(".");
  const words = (x: string) => x.replaceAll("_", " ");
  const head = words(tpl!);
  return `${head[0]!.toUpperCase()}${head.slice(1)}${variant ? ` · ${words(variant)}` : ""}`;
};

/** Every email the platform sends, rendered by the same code that sends it, with sample data. */
export default function EmailTemplatesPage() {
  const t = useTranslations("emailGallery");
  const toast = useToast();
  const [q, setQ] = useState("");
  const dq = useDeferredValue(q.trim().toLowerCase());
  const [pick, setPick] = useState<string>("team_invite");
  const [lang, setLang] = useState("en");
  const [view, setView] = useState<"html" | "text">("html");
  const [busy, setBusy] = useState(false);
  const list = useQuery({ queryKey: ["email-templates"], queryFn: () => api<Entry[]>("/v1/admin/email-templates"), staleTime: 300_000 });
  const entry = list.data?.find((e) => e.name === pick);
  const locale = entry && !entry.languages.includes(lang) ? entry.languages[0]! : lang;
  const shown = useQuery({
    queryKey: ["email-template", pick, locale], enabled: !!entry,
    queryFn: () => api<Shown>(`/v1/admin/email-templates/${encodeURIComponent(pick)}`, { query: { locale } }),
    staleTime: 300_000,
  });
  const groups = useMemo(() => {
    const rows = (list.data ?? []).filter((e) => !dq || e.name.includes(dq) || pretty(e.name).toLowerCase().includes(dq) || e.sender.toLowerCase().includes(dq));
    return GROUP_ORDER.map((g) => [g, rows.filter((e) => e.group === g)] as const).filter(([, r]) => r.length > 0);
  }, [list.data, dq]);

  async function test() {
    setBusy(true);
    try {
      const r = await api<{ sent_to: string }>(`/v1/admin/email-templates/${encodeURIComponent(pick)}/test`, { method: "POST", body: { locale } });
      toast(t("testSent", { email: r.sent_to }));
    } catch (e) {
      toast(e instanceof ApiError ? e.problem.title : String(e), "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <header>
        <h1 className="flex items-center gap-2 font-display text-2xl font-bold"><FileText size={22} /> {t("title")}</h1>
        <p className="mt-1 text-sm text-ink-soft">{t("subtitle", { n: list.data?.length ?? 0 })}</p>
      </header>
      <EmailTabs />
      <ProblemNote error={list.error} fallback={t("loadFailed")} />

      <div className="grid gap-4 lg:grid-cols-[300px_1fr]">
        <aside className="panel flex max-h-[78vh] flex-col overflow-hidden">
          <div className="relative border-b border-line p-3">
            <Search size={15} className="pointer-events-none absolute start-6 top-1/2 -translate-y-1/2 text-ink-faint" />
            <input className="field h-10 ps-9" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("search")} />
          </div>
          <div className="flex-1 overflow-y-auto p-2">
            {list.isLoading && <div className="skeleton h-64" />}
            {groups.map(([g, rows]) => (
              <div key={g} className="mb-3">
                <p className="px-2 pb-1 text-[11px] font-semibold uppercase tracking-wide text-ink-faint">{t(`group.${g}`)} · {rows.length}</p>
                {rows.map((e) => (
                  <button key={e.name} type="button" onClick={() => setPick(e.name)}
                          className={`block w-full rounded-lg px-2.5 py-2 text-start ${pick === e.name ? "bg-cobalt-tint text-cobalt" : "hover:bg-canvas"}`}>
                    <span className="block truncate text-sm font-semibold">{pretty(e.name)}</span>
                    <span className="block truncate text-[11px] text-ink-faint" dir="ltr">{e.sender}</span>
                  </button>
                ))}
              </div>
            ))}
          </div>
        </aside>

        <section className="panel min-w-0 overflow-hidden">
          {entry ? (
            <>
              <div className="space-y-3 border-b border-line p-4">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="me-auto text-lg font-bold">{pretty(entry.name)}</h2>
                  <div className="flex rounded-full bg-canvas p-0.5" role="group" aria-label={t("language")}>
                    {entry.languages.map((l) => (
                      <button key={l} type="button" onClick={() => setLang(l)}
                              className={`rounded-full px-3 py-1 text-xs font-semibold ${locale === l ? "bg-surface shadow-sm" : "text-ink-soft"}`}>
                        {LANG_NAME[l] ?? l}
                      </button>
                    ))}
                  </div>
                  <div className="flex rounded-full bg-canvas p-0.5" role="group" aria-label={t("version")}>
                    {(["html", "text"] as const).map((v) => (
                      <button key={v} type="button" onClick={() => setView(v)}
                              className={`rounded-full px-3 py-1 text-xs font-semibold ${view === v ? "bg-surface shadow-sm" : "text-ink-soft"}`}>
                        {t(`view.${v}`)}
                      </button>
                    ))}
                  </div>
                  <button type="button" className="btn-primary h-9" disabled={busy} onClick={() => void test()}>
                    {busy ? <Loader2 size={15} className="animate-spin" /> : <Send size={15} className="rtl:-scale-x-100" />} {t("sendTest")}
                  </button>
                </div>
                <dl className="grid gap-x-4 gap-y-1 text-sm sm:grid-cols-[auto_1fr]">
                  <dt className="text-ink-soft">{t("subject")}</dt><dd className="font-semibold" dir="auto">{shown.data?.subject ?? "…"}</dd>
                  <dt className="text-ink-soft">{t("from")}</dt><dd dir="ltr" className="text-start">{entry.sender}</dd>
                  <dt className="text-ink-soft">{t("replyTo")}</dt><dd dir="ltr" className="text-start">{entry.reply_to ?? t("noReplyTo")}</dd>
                </dl>
                <p className="text-xs text-ink-faint">{t("sampleNote")}</p>
              </div>
              {shown.isLoading && <div className="skeleton m-4 h-[60vh]" />}
              {shown.data && view === "html" && (
                <iframe title={shown.data.subject} sandbox="" srcDoc={shown.data.html} className="block h-[70vh] w-full bg-[#0c0d10]" />
              )}
              {shown.data && view === "text" && (
                <pre className="max-h-[70vh] overflow-auto whitespace-pre-wrap p-4 font-sans text-sm" dir="auto">{shown.data.text}</pre>
              )}
            </>
          ) : <div className="p-8 text-center text-ink-faint">{t("pick")}</div>}
        </section>
      </div>
    </div>
  );
}
