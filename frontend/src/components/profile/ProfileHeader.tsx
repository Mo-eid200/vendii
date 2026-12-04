import { BadgeCheck, Clock3, Globe, MapPin, Star } from "lucide-react";
import type { ReactNode } from "react";
import { useTranslations } from "next-intl";
import type { Profile } from "@/lib/types";
import { Avatar } from "../Avatar";
import { TrustBadges, TrustScore } from "../TrustBadges";

const SOCIAL_LABEL: Record<string, string> = {
  website: "Website", facebook: "Facebook", instagram: "Instagram", tiktok: "TikTok", youtube: "YouTube", linkedin: "LinkedIn", x: "X",
};

/** Cover + photo/logo + name + trust. Businesses without a cover get a facade pattern in their own colour. */
export function ProfileHeader({ p, actions }: { p: Profile; actions?: ReactNode }) {
  const t = useTranslations("profile");
  const st = useTranslations("sellerType");
  const business = p.kind === "organization";
  return (
    <header className="overflow-hidden rounded-[var(--radius-page)] bg-surface shadow-[var(--shadow-card)]">
      <div className="relative h-36 bg-cobalt sm:h-56">
        {p.cover.large || p.cover.medium ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={p.cover.large ?? p.cover.medium ?? ""} alt="" className="h-full w-full object-cover" />
        ) : (
          <div aria-hidden className="absolute inset-0 grid grid-cols-12 gap-2 p-4 opacity-40">
            {Array.from({ length: 36 }, (_, i) => <span key={i} className={`rounded ${i % 7 === 3 ? "bg-signal" : "bg-white/20"}`} />)}
          </div>
        )}
      </div>
      <div className="px-5 pb-6 sm:px-8">
        <div className="-mt-12 flex flex-wrap items-end gap-4 sm:-mt-16">
          <div className="rounded-[26%] bg-surface p-1.5 shadow-[var(--shadow-card)] data-[round=true]:rounded-full" data-round={!business}>
            <Avatar name={p.name} images={p.avatar} type={p.seller_type} size="xl" />
          </div>
          <div className="ms-auto flex flex-wrap gap-2 pb-1">{actions}</div>
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-x-3 gap-y-1">
          <h1 className="text-[28px] font-bold sm:text-[36px]">{p.name}</h1>
          {p.verified && <BadgeCheck size={26} className="fill-trust text-surface" aria-label={t("verified")} />}
        </div>
        <p className="mt-1 text-ink-soft">
          {st(p.seller_type)}
          {p.city && <> <MapPin size={14} className="mb-0.5 inline" /> {p.city}</>}
        </p>
        {p.tagline && <p className="mt-3 max-w-2xl text-lg" dir="auto">{p.tagline}</p>}
        <div className="mt-4 flex flex-wrap items-center gap-4">
          <TrustScore score={p.trust_score} />
          <TrustBadges badges={p.badges} max={6} />
        </div>
        <dl className="mt-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Stat label={t("activeListings")} value={String(p.stats.active_listings)} />
          <Stat label={t("deals")} value={String(p.stats.completed_deals)} />
          <Stat label={t("rating")} value={p.stats.rating != null ? `${p.stats.rating.toFixed(1)}` : "—"}
                icon={p.stats.rating != null ? <Star size={16} className="fill-signal text-signal" /> : null}
                sub={p.stats.review_count ? t("reviews", { count: p.stats.review_count }) : undefined} />
          <Stat label={t("replies")} value={p.stats.median_response_minutes != null ? t("minutes", { m: p.stats.median_response_minutes }) : "—"}
                icon={<Clock3 size={16} className="text-ink-soft" />} />
        </dl>
        {Object.keys(p.social_links).length > 0 && (
          <ul className="mt-5 flex flex-wrap gap-2">
            {Object.entries(p.social_links).map(([k, href]) => (
              <li key={k}>
                <a href={href} target="_blank" rel="noopener noreferrer nofollow ugc" className="chip">
                  <Globe size={14} /> {SOCIAL_LABEL[k] ?? k}
                </a>
              </li>
            ))}
          </ul>
        )}
      </div>
    </header>
  );
}

function Stat({ label, value, sub, icon }: { label: string; value: string; sub?: string; icon?: ReactNode }) {
  return (
    <div className="rounded-[var(--radius-control)] bg-canvas p-4">
      <dt className="text-sm text-ink-soft">{label}</dt>
      <dd className="mt-1 flex items-center gap-1.5 text-xl font-bold tabular">{icon}{value}</dd>
      {sub && <dd className="text-xs text-ink-soft">{sub}</dd>}
    </div>
  );
}
