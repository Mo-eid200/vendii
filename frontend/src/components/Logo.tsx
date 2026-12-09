/**
 * The VENDII logo: the colour V (with the ring and the pin) and "ENDII" with its swoosh. The word is drawn
 * through a mask in the theme's ink colour, so it reads on every theme, light or dark, without a second file.
 * Both layers share one size (461 × 160), so they stack exactly.
 */
export function Logo({ className = "h-10" }: { className?: string }) {
  return (
    <span className={`relative inline-block aspect-[461/160] shrink-0 ${className}`}>
      <span aria-hidden className="absolute inset-0 bg-ink"
            style={{ maskImage: "url(/brand/vendii-logo-text.png)", WebkitMaskImage: "url(/brand/vendii-logo-text.png)",
                     maskSize: "100% 100%", WebkitMaskSize: "100% 100%", maskRepeat: "no-repeat", WebkitMaskRepeat: "no-repeat" }} />
      {/* eslint-disable-next-line @next/next/no-img-element -- small static brand asset, same box as the mask */}
      <img src="/brand/vendii-logo-mark.png" alt="VENDII" width={461} height={160} className="absolute inset-0 h-full w-full" />
    </span>
  );
}
