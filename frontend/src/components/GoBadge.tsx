/**
 * The VENDII Go mark: daily rentals of cars and places, VENDII's booking brand, set beside the VENDII logo.
 * It keeps the VENDII Go violet on every page, also inside Rent a car (cyan) and Stays (magenta).
 * "inverse" adds a lift for when it sits on a dark pill.
 */
export function GoBadge({ className = "inline-flex", size = "sm", tone = "brand" }: { className?: string; size?: "sm" | "lg"; tone?: "brand" | "inverse" }) {
  return (
    <span aria-hidden className={`${className} shrink-0 items-center justify-center rounded-full font-extrabold italic tracking-tight ${tone === "inverse" ? "bg-go text-on-go shadow-sm" : "bg-go text-on-go"} ${size === "lg" ? "h-8 px-3 text-base" : "h-6 px-2 text-[12px]"}`}>
      Go
    </span>
  );
}
