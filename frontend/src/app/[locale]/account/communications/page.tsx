"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Briefcase, History, MessagesSquare, PanelBottom, UsersRound } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useState, type ReactNode } from "react";
import { MessengerPrefs, Toggle } from "@/components/account/MessengerPrefs";
import { CompanyGroups } from "@/components/business/CompanyGroups";
import { TeamInvites } from "@/components/business/TeamInvites";
import { DockSkinPicker, DOCK_SKINS, type DockSkin } from "@/components/live/DockSkinPicker";
import { dockHidden, setDockHidden, useDockConfig } from "@/components/live/MessagingDock";
import { Link } from "@/i18n/routing";
import { isManager } from "@/lib/agency";
import { api, ApiError } from "@/lib/api";
import { relativeTime } from "@/lib/format";
import { useWorkspace } from "@/lib/workspace";

/**
 * The Communications center: everything about talking on VENDII in one place. Where your conversations are
 * (messages, older chats, your team's chat), the messages bar, your status, privacy and alerts, and for a business,
 * who answers each buyer.
 */
export default function CommunicationsCenter() {
  const t = useTranslations("communications");
  const ws = useWorkspace();
  const dock = useDockConfig();
  const hub = dock.data?.spaces.some((s) => s.kind === "hub");
  const business = ws.mode === "business" ? ws.business : null;
  const [hidden, setHidden] = useState(dockHidden);
  const qc = useQueryClient();
  const [skinBusy, setSkinBusy] = useState(false);
  const asSkin = (v: string | null | undefined): DockSkin | null => (DOCK_SKINS as readonly string[]).includes(v ?? "") ? (v as DockSkin) : null;
  async function pickSkin(v: DockSkin | null) {
    setSkinBusy(true);
    try {
      await api("/v1/me/presence", { method: "PUT", body: { dock_skin: v ?? "" } });
      await qc.invalidateQueries({ queryKey: ["messaging-dock"] });
    } finally {
      setSkinBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <header>
        <h1 className="text-[28px] font-bold">{t("title")}</h1>
        <p className="mt-1 text-ink-soft">{business ? t("subtitleBusiness", { name: business.display_name }) : t("subtitle")}</p>
      </header>

      <section className="grid gap-3 sm:grid-cols-3">
        {hub && <Place href="/messages" icon={<MessagesSquare size={20} />} title={t("messages")} hint={t("messagesHint")} />}
        <Place href="/inbox" icon={<History size={20} />} title={hub ? t("olderChats") : t("inbox")} hint={hub ? t("olderChatsHint") : t("inboxHint")} />
        {business && <Place href="/account/workspace" icon={<Briefcase size={20} />} title={t("teamChat")} hint={t("teamChatHint")} />}
      </section>

      {dock.data?.enabled && (
        <section className="panel divide-y divide-line">
          <h2 className="px-5 pb-2 pt-4 font-bold">{t("bar")}</h2>
          <Toggle icon={<PanelBottom size={18} />} title={t("showBar")} hint={t("showBarHint")} on={!hidden}
                  onChange={(v) => { setDockHidden(!v); setHidden(!v); }} />
          <div className="space-y-3 px-5 py-4">
            <div>
              <p className="font-semibold">{t("barLook")}</p>
              <p className="text-sm text-ink-soft">{business ? t("barLookHintBusiness") : t("barLookHint")}</p>
            </div>
            <DockSkinPicker value={asSkin(dock.data.my_skin)} siteDefault={asSkin(dock.data.site_skin) ?? "neon"}
                            disabled={skinBusy} onChange={(v) => void pickSkin(v)} />
          </div>
        </section>
      )}

      <MessengerPrefs />

      {business && (business.role === "owner" || business.role === "admin") && (
        <section className="space-y-3">
          <div className="flex flex-wrap items-end gap-3">
            <div className="me-auto">
              <h2 className="font-bold">{t("team")}</h2>
              <p className="text-sm text-ink-soft">{t("teamHint")}</p>
            </div>
            <Link href="/account/business/team" className="btn-outline h-10 text-sm"><UsersRound size={16} /> {t("manageTeam")}</Link>
          </div>
          <TeamInvites accountId={business.account_id} />
          <CompanyGroups accountId={business.account_id} />
        </section>
      )}

      {business && isManager(business.role) && hub && <BuyerChats accountId={business.account_id} />}
    </div>
  );
}

function Place({ href, icon, title, hint }: { href: string; icon: ReactNode; title: string; hint: string }) {
  return (
    <Link href={href} className="panel flex items-start gap-3 p-4 transition-colors hover:bg-canvas">
      <span className="mt-0.5 text-cobalt">{icon}</span>
      <span className="min-w-0">
        <span className="block font-semibold">{title}</span>
        <span className="block text-sm text-ink-soft">{hint}</span>
      </span>
    </Link>
  );
}

interface Chat {
  deal_key: string; listing_id: string; title: string; public_code: string; closed_reason: string | null; closed_at: string | null;
  created_at: string; answered_by: string | null; answered_by_name: string | null; buyer_name: string;
}
interface Member { user_id: string; role: string; display_name: string | null; email: string | null }
const ANSWERS = new Set(["owner", "admin", "manager", "agent"]);

/** A business's buyer chats on the messages hub, and who answers each. */
function BuyerChats({ accountId }: { accountId: string }) {
  const t = useTranslations("communications");
  const locale = useLocale();
  const qc = useQueryClient();
  const key = ["business-listing-chats", accountId];
  const chats = useQuery({ queryKey: key, queryFn: () => api<Chat[]>(`/v1/me/businesses/${accountId}/listing-chats`) });
  const members = useQuery({ queryKey: ["business-members"], queryFn: () => api<{ items: Member[] }>("/v1/business/members") });
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const people = (members.data?.items ?? []).filter((m) => ANSWERS.has(m.role));

  async function hand(chat: Chat, userId: string) {
    setBusy(chat.deal_key);
    setError(null);
    try {
      await api(`/v1/messaging/listing-chats/${encodeURIComponent(chat.deal_key)}/answerer`, { method: "PUT", body: { user_id: userId } });
      await qc.invalidateQueries({ queryKey: key });
    } catch (e) {
      setError(e instanceof ApiError ? e.problem.title : t("failed"));
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="panel space-y-3 p-5">
      <div>
        <h2 className="font-bold">{t("buyers")}</h2>
        <p className="text-sm text-ink-soft">{t("buyersHint")}</p>
      </div>
      {error && <p role="alert" className="rounded-md bg-danger/10 p-2 text-sm text-danger">{error}</p>}
      {chats.isLoading ? <div className="skeleton h-24" /> : (chats.data ?? []).length === 0 ? (
        <p className="text-sm text-ink-faint">{t("noBuyers")}</p>
      ) : (
        <ul className="divide-y divide-line">
          {chats.data!.map((c) => (
            <li key={c.deal_key} className="flex flex-wrap items-center gap-3 py-3 text-sm">
              <div className="me-auto min-w-0">
                <p className="truncate font-semibold">{c.buyer_name}</p>
                <p className="truncate text-ink-soft">
                  <Link href={`/l/${c.public_code}`} className="hover:underline">{c.title}</Link>
                  {" · "}{relativeTime(c.created_at, locale)}
                  {c.closed_at && <span className="ms-1 text-ink-faint">· {t("closed")}</span>}
                </p>
              </div>
              <label className="flex items-center gap-2">
                <span className="text-xs text-ink-faint">{t("answeredBy")}</span>
                <select className="field h-9 w-48" value={c.answered_by ?? ""} disabled={busy === c.deal_key}
                        onChange={(e) => e.target.value && void hand(c, e.target.value)}>
                  {!c.answered_by && <option value="">—</option>}
                  {people.map((m) => <option key={m.user_id} value={m.user_id}>{m.display_name || m.email || m.user_id.slice(0, 8)}</option>)}
                </select>
              </label>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
