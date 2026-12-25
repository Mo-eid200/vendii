import { makeInitials, makeLogoUrl } from "@/lib/makeLogos";

/** A make's logo, tinted with the text colour so it reads on every theme; a letter tile when there is no logo. */
export function MakeLogo({ make, name, size = "md" }: { make: string; name: string; size?: "sm" | "md" }) {
  const url = makeLogoUrl(make);
  const box = size === "sm" ? "h-5 w-5 rounded-md" : "h-8 w-8 rounded-lg";
  const mark = size === "sm" ? "h-3.5 w-3.5" : "h-5 w-5";
  return (
    <span aria-hidden className={`${box} grid shrink-0 place-items-center border border-line bg-canvas text-ink`}>
      {url ? (
        <span className={`${mark} bg-current`}
              style={{ mask: `url(${url}) center / contain no-repeat`, WebkitMask: `url(${url}) center / contain no-repeat` }} />
      ) : (
        <span className={`${size === "sm" ? "text-[8px]" : "text-[10px]"} font-bold leading-none tracking-tight text-ink-soft`}>
          {makeInitials(name)}
        </span>
      )}
    </span>
  );
}
