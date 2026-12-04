import { Clock3, MessageSquareReply } from "lucide-react";
import { useTranslations } from "next-intl";
import { Link } from "@/i18n/routing";
import type { Listing } from "@/lib/types";
import { Avatar } from "../Avatar";
import { TrustBadges, TrustScore } from "../TrustBadges";

/** Who is selling: photo or logo, type, trust score and badges, response time, link to the profile. */
export function SellerCard({ seller }: { seller: Listing["seller"] }) {
  const t = useTranslations("listing");
  const st = useTranslations("sellerType");
  const name = seller.name ?? seller.display_name;
  const href = seller.handle ? `/u/${seller.handle}` : `/u/${seller.id}`;
  return (
    <div className="space-y-3">
      <Link href={href} className="flex items-center gap-3 rounded-[var(--radius-control)] p-1 -m-1 transition-colors hover:bg-canvas">
        <Avatar name={name} images={seller.avatar} type={seller.seller_type} size="md" verified={seller.verified} />
        <div className="min-w-0">
          <p className="truncate font-semibold">{name}</p>
          <p className="text-sm text-ink-soft">
            {st(seller.seller_type ?? "private")}
            {seller.member_since && <> {t("since", { year: seller.member_since.slice(0, 4) })}</>}
          </p>
        </div>
      </Link>
      <TrustScore score={seller.trust_score} />
      <TrustBadges badges={seller.badges ?? []} max={3} compact />
      <ul className="space-y-1 text-sm text-ink-soft">
        {seller.median_response_minutes != null && (
          <li className="flex items-center gap-2"><Clock3 size={15} /> {t("repliesIn", { minutes: seller.median_response_minutes })}</li>
        )}
        {seller.response_rate != null && (
          <li className="flex items-center gap-2"><MessageSquareReply size={15} /> {t("responseRate", { pct: Math.round(Number(seller.response_rate)) })}</li>
        )}
      </ul>
    </div>
  );
}
