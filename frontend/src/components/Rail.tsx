import { ChevronLeft, ChevronRight } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "@/i18n/routing";
import type { ListingCard as Card } from "@/lib/types";
import { ListingCard, type CardLabels } from "./ListingCard";
import { cardSpan } from "@/lib/promo";

/** A titled, horizontally scrolling row of cards (grid on wide screens when it fits). */
export function Rail({ id, title, subtitle, moreHref, moreLabel, items, locale, labels, accent, bare = false }: {
  id: string;
  title: string;
  subtitle?: string;
  moreHref?: { pathname: string; query?: Record<string, string> };
  moreLabel?: string;
  items: Card[];
  locale: string;
  labels: CardLabels;
  accent?: ReactNode;
  /** Inside a page that already has a container. */
  bare?: boolean;
}) {
  if (!items.length) return null;
  return (
    <section aria-labelledby={`${id}-title`} className={bare ? "py-10 sm:py-14" : "container-page py-10 sm:py-14"}>
      <div className="mb-5 flex items-end gap-4">
        {accent}
        <div className="me-auto min-w-0">
          <h2 id={`${id}-title`} className="section-title">{title}</h2>
          {subtitle && <p className="mt-1 text-ink-soft">{subtitle}</p>}
        </div>
        {moreHref && moreLabel && (
          <Link href={moreHref} className="btn-outline h-10 shrink-0 px-4 text-sm">
            {moreLabel}
            <ChevronRight size={16} className="rtl:hidden" aria-hidden />
            <ChevronLeft size={16} className="hidden rtl:block" aria-hidden />
          </Link>
        )}
      </div>
      <div className="scroller -mx-4 px-4 sm:mx-0 sm:px-0 lg:grid lg:grid-cols-4 lg:overflow-visible">
        {items.slice(0, 8).map((item, i) => (
          <div key={item.id} className={`shrink-0 snap-start lg:w-auto ${cardSpan(item) ? "w-[92%] sm:w-[88%] lg:col-span-2" : "w-[78%] sm:w-[44%]"}`}>
            <ListingCard item={item} locale={locale} labels={labels} priority={i < 2} />
          </div>
        ))}
      </div>
    </section>
  );
}
