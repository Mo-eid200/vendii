import { ChevronLeft, ChevronRight } from "lucide-react";
import { useTranslations } from "next-intl";
import { Link } from "@/i18n/routing";

const WINDOW = 10;

/**
 * Numbered pages under the VENDII wordmark: "VEND" + one "I" per page in view, the current page's
 * "I" in cobalt, the brand dot over "Next". Like Google's Goooogle, but ours.
 * The wordmark always reads left to right (it is the brand); labels follow the page language.
 */
export function Pagination({ page, pages, pathname, query }: {
  page: number;
  pages: number;
  pathname: string;
  query: Record<string, string>;
}) {
  const t = useTranslations("pagination");
  if (pages <= 1) return null;
  const start = Math.max(1, Math.min(page - Math.floor(WINDOW / 2) + 1, pages - WINDOW + 1));
  const end = Math.min(pages, start + WINDOW - 1);
  const nums = Array.from({ length: end - start + 1 }, (_, i) => start + i);
  const { cursor: _cursor, page: _page, ...base } = query;
  const href = (p: number) => ({ pathname, query: p === 1 ? base : { ...base, page: String(p) } });
  const letter = "display font-bold leading-none text-[34px] sm:text-[46px]";

  return (
    <nav aria-label={t("label")} className="mt-12 flex justify-center">
      <div dir="ltr" className="flex items-end select-none">
        {/* VEND + previous */}
        <div className="flex flex-col items-end pe-0.5">
          <span aria-hidden className={`${letter} tracking-tight text-ink`}>VEND</span>
          <span className="mt-2 h-6">
            {page > 1 && (
              <Link href={href(page - 1)} rel="prev" className="inline-flex items-center gap-0.5 text-sm font-semibold text-cobalt hover:underline">
                <ChevronLeft size={16} aria-hidden /> {t("previous")}
              </Link>
            )}
          </span>
        </div>

        {/* one I per page */}
        {nums.map((n) => {
          const current = n === page;
          const inner = (
            <>
              <span aria-hidden className={`${letter} transition-colors ${current ? "text-cobalt" : "text-ink group-hover:text-cobalt/70"}`}>I</span>
              <span className={`mt-2 h-6 text-[15px] tabular ${current ? "font-bold text-ink" : "text-cobalt group-hover:underline"}`}>{n}</span>
            </>
          );
          const cls = "group flex w-5 flex-col items-center sm:w-[26px]";
          return current ? (
            <span key={n} className={cls} aria-current="page" aria-label={t("page", { n })}>{inner}</span>
          ) : (
            <Link key={n} href={href(n)} className={cls} aria-label={t("page", { n })}>{inner}</Link>
          );
        })}

        {/* brand dot + next */}
        <div className="flex flex-col items-start ps-0.5">
          <span aria-hidden className={`${letter} text-cobalt`}>.</span>
          <span className="mt-2 h-6">
            {page < pages && (
              <Link href={href(page + 1)} rel="next" className="inline-flex items-center gap-0.5 text-sm font-semibold text-cobalt hover:underline">
                {t("next")} <ChevronRight size={16} aria-hidden />
              </Link>
            )}
          </span>
        </div>
      </div>
    </nav>
  );
}
