"use client";

import { AlertCircle, Check, CheckCheck, Clock3 } from "lucide-react";
import { useTranslations } from "next-intl";

/**
 * Message state, like the messengers people know:
 *   clock = sending · ✓ = sent · ✓✓ grey = delivered to their device · ✓✓ blue = seen (only when both share receipts)
 * Ids are time-ordered (UUIDv7), so "seen up to X" is a string comparison.
 */
export function Ticks({ id, read, delivered, pending = false, failed = false, onDark = false }: {
  id: string; read: string | null | undefined; delivered: string | null | undefined;
  pending?: boolean; failed?: boolean; onDark?: boolean;
}) {
  const t = useTranslations("inbox");
  const soft = onDark ? "text-on-cobalt/55" : "text-ink-faint";
  if (failed) return <AlertCircle size={14} className="shrink-0 text-danger" aria-label={t("state.failed")} />;
  if (pending) return <Clock3 size={13} className={`shrink-0 ${soft}`} aria-label={t("state.sending")} />;
  if (read && read >= id)
    return <CheckCheck size={15} className={`shrink-0 transition-colors duration-[var(--d-slow)] ${onDark ? "text-[var(--tick-seen)]" : "text-cobalt"}`} aria-label={t("state.seen")} />;
  if (delivered && delivered >= id) return <CheckCheck size={15} className={`shrink-0 ${soft}`} aria-label={t("state.delivered")} />;
  return <Check size={15} className={`shrink-0 ${soft}`} aria-label={t("state.sent")} />;
}

export function TypingDots() {
  return <span className="inline-flex items-center gap-[3px]" aria-hidden><span className="typing-dot" /><span className="typing-dot" /><span className="typing-dot" /></span>;
}
