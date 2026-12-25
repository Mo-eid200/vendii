import { makeInitials, makeLogoUrl } from "@/lib/makeLogos";

/**
 * A make's real logo on a small white tile, so dark and light marks both read on every theme. A make without a logo
 * gets a neutral letter tile of the same size, so the column of logos stays even.
 */
export function MakeLogo({ make, name, size = "md" }: { make: string; name: string; size?: "sm" | "md" }) {
  const url = makeLogoUrl(make);
  const box = size === "sm" ? "h-6 w-6 rounded-md" : "h-9 w-9 rounded-[10px]";
  const pad = size === "sm" ? "p-[3px]" : "p-1";
  if (!url) {
    return (
      <span aria-hidden className={`${box} grid shrink-0 place-items-center bg-canvas ring-1 ring-line`}>
        <span className={`${size === "sm" ? "text-[8px]" : "text-[10px]"} font-bold leading-none tracking-tight text-ink-soft`}>
          {makeInitials(name)}
        </span>
      </span>
    );
  }
  return (
    <span aria-hidden className={`${box} ${pad} grid shrink-0 place-items-center bg-white shadow-[0_1px_2px_rgba(0,0,0,.08)] ring-1 ring-black/[.06]`}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={url} alt="" width={96} height={96} loading="lazy" decoding="async" draggable={false}
           className="h-full w-full object-contain" />
    </span>
  );
}
