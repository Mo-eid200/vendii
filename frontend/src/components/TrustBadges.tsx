import { BadgeCheck, Building2, Clock3, IdCard, Mail, Phone, ShieldCheck, Star, Trophy } from "lucide-react";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

const ICONS: Record<string, ReactNode> = {
  phone_verified: <Phone size={14} />,
  email_verified: <Mail size={14} />,
  id_verified: <IdCard size={14} />,
  business_verified: <Building2 size={14} />,
  licensed_agent: <ShieldCheck size={14} />,
  fast_responder: <Clock3 size={14} />,
  top_rated: <Star size={14} />,
  established: <Trophy size={14} />,
  trusted_seller: <BadgeCheck size={14} />,
  original_photos: <BadgeCheck size={14} />,
  verified_listing: <ShieldCheck size={14} />,
};
const ORDER = ["verified_listing", "trusted_seller", "business_verified", "licensed_agent", "id_verified", "top_rated", "fast_responder",
               "phone_verified", "established", "email_verified", "original_photos"];

/** Trust badges explain themselves on hover/focus; green is used for nothing else on the site. */
export function TrustBadges({ badges, max = 4, compact = false }: { badges: string[]; max?: number; compact?: boolean }) {
  const t = useTranslations("trust");
  const sorted = [...new Set(badges)].filter((b) => ICONS[b]).sort((a, b) => ORDER.indexOf(a) - ORDER.indexOf(b));
  if (!sorted.length) return null;
  return (
    <ul className="flex flex-wrap gap-1.5" aria-label={t("badges")}>
      {sorted.slice(0, max).map((b) => (
        <li key={b} className={compact ? "badge-trust h-6 px-2 text-xs" : "badge-trust"} title={t(`why.${b}`)}>
          {ICONS[b]} {t(`badge.${b}`)}
        </li>
      ))}
    </ul>
  );
}

export function TrustScore({ score }: { score: number | null | undefined }) {
  const t = useTranslations("trust");
  if (score == null) return null;
  const level = score >= 80 ? "high" : score >= 55 ? "good" : "new";
  return (
    <span className="inline-flex items-center gap-2 text-sm" title={t("scoreHelp")}>
      <span className="relative h-1.5 w-16 overflow-hidden rounded-full bg-line" aria-hidden>
        <span className={`absolute inset-y-0 start-0 rounded-full ${level === "new" ? "bg-ink-faint" : "bg-trust"}`}
              style={{ width: `${score}%` }} />
      </span>
      <span className="font-semibold tabular">{score}</span>
      <span className="text-ink-soft">{t(`level.${level}`)}</span>
    </span>
  );
}
