"use client";

import { useTranslations } from "next-intl";
import { AgentPanel } from "@/components/live/AgentSheet";
import { useAuth } from "@/lib/auth";

/** The AI agent's settings and the offers in chats, inside the messages bar (its gear → AI agent). */
export default function AgentInBar() {
  const t = useTranslations("barSettings");
  const { session, ready } = useAuth();
  if (!ready) return null;
  if (!session) return <p className="p-4 text-sm text-ink-soft">{t("signInFirst")}</p>;
  return <div className="p-3"><AgentPanel /></div>;
}
