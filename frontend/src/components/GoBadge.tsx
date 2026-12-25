/**
 * The VENDII Go mark: daily rentals of cars and places, VENDII's booking brand, set beside the VENDII logo.
 * "inverse" is the mark on the brand's own colour (inside the header's VENDII Go pill).
 */
export function GoBadge({ className = "inline-flex", size = "sm", tone = "brand" }: { className?: string; size?: "sm" | "lg"; tone?: "brand" | "inverse" }) {
  return (
    <span aria-hidden className={`${className} shrink-0 items-center justify-center rounded-full font-extrabold italic tracking-tight ${tone === "inverse" ? "bg-white text-[#4b23b8] shadow-sm" : "bg-book text-on-book"} ${size === "lg" ? "h-8 px-3 text-base" : "h-6 px-2 text-[12px]"}`}>
      Go
    </span>
  );
}
