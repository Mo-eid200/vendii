import { BedDouble, KeyRound } from "lucide-react";
import { useTranslations } from "next-intl";
import { Link } from "@/i18n/routing";
import { GoBadge } from "./GoBadge";

/** The top of every VENDII Go page: the mark, and a switch between its two kinds of booking. */
export function GoTabs({ current }: { current: "rent" | "stays" }) {
  const t = useTranslations("nav");
  // Each side in its own neon: cyan for cars, magenta for stays. Full class names, so Tailwind sees them.
  const tone = {
    rent: { on: "bg-car text-on-car shadow-[0_0_16px_-4px_var(--color-car)]", off: "text-car hover:bg-car/12" },
    stays: { on: "bg-stay text-on-stay shadow-[0_0_16px_-4px_var(--color-stay)]", off: "text-stay hover:bg-stay/12" },
  } as const;
  const tab = (key: "rent" | "stays", href: "/rent" | "/stays", label: string, Icon: typeof KeyRound) => (
    <Link href={href} aria-current={current === key ? "page" : undefined}
          className={`inline-flex h-9 items-center gap-1.5 whitespace-nowrap rounded-full px-4 text-sm font-semibold transition ${current === key ? tone[key].on : tone[key].off}`}>
      <Icon size={15} aria-hidden /> {label}
    </Link>
  );
  return (
    <div className="flex flex-wrap items-center gap-3">
      <span className="inline-flex items-center gap-2 text-sm font-bold"><GoBadge /> {t("go")}</span>
      <nav aria-label={t("go")} className="flex gap-1 rounded-full bg-surface/70 p-1 ring-1 ring-line">
        {tab("rent", "/rent", t("rentCar"), KeyRound)}
        {tab("stays", "/stays", t("stays"), BedDouble)}
      </nav>
    </div>
  );
}
