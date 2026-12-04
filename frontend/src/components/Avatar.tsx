import { BadgeCheck } from "lucide-react";
import type { Images, SellerType } from "@/lib/types";

const BUSINESS: ReadonlySet<string> = new Set(["agency", "developer", "dealership", "store", "company"]);
const SIZE = { xs: 28, sm: 40, md: 56, lg: 88, xl: 128 } as const;

/**
 * People get a round photo; businesses get a rounded-square logo on white (logos are padded, never cropped).
 * Without a picture: initials on a colour derived from the name, so the same seller always looks the same.
 */
export function Avatar({ name, images, type, size = "sm", verified = false, className = "", status }: {
  name: string;
  /** Live presence: a dot in the corner (green online, amber away, red busy; nothing when offline). */
  status?: "online" | "away" | "busy" | "offline" | null;
  images?: Partial<Images> | null;
  type?: SellerType | string | null;
  size?: keyof typeof SIZE;
  verified?: boolean;
  className?: string;
}) {
  const px = SIZE[size];
  const business = BUSINESS.has(type ?? "");
  const src = px <= 48 ? images?.small ?? images?.medium : px <= 96 ? images?.medium ?? images?.large : images?.large ?? images?.medium;
  const shape = business ? "rounded-[22%]" : "rounded-full";
  const initials = name.trim().split(/\s+/).slice(0, 2).map((w) => w[0]?.toUpperCase() ?? "").join("") || "V";
  const hue = [...name].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 360, 7);
  return (
    <span className={`relative inline-flex shrink-0 ${className}`} style={{ width: px, height: px }}>
      {src ? (
        // eslint-disable-next-line @next/next/no-img-element -- square webp variants made by the media worker
        <img src={src} alt="" width={px} height={px} loading="lazy"
             className={`h-full w-full ${shape} ${business ? "border border-line bg-white object-contain p-[6%]" : "object-cover"}`} />
      ) : (
        <span aria-hidden className={`flex h-full w-full items-center justify-center ${shape} font-semibold text-white`}
              style={{ background: `oklch(0.52 0.12 ${hue})`, fontSize: Math.max(11, px * 0.36) }}>
          {initials}
        </span>
      )}
      {status && status !== "offline" && (
        <span aria-hidden className={`absolute bottom-0 end-0 rounded-full ring-2 ring-surface transition-colors duration-[var(--d-base)] ${
          status === "online" ? "bg-trust" : status === "busy" ? "bg-danger" : "bg-signal"}`}
              style={{ width: Math.max(9, px * 0.27), height: Math.max(9, px * 0.27) }} />
      )}
      {verified && !status && (
        <span className="absolute -bottom-0.5 -end-0.5 rounded-full bg-surface p-[1px]" title="Verified">
          <BadgeCheck size={Math.max(14, px * 0.3)} className="fill-trust text-surface" />
        </span>
      )}
    </span>
  );
}
