/** Shown instantly while a page loads on the server. Same rhythm as the real pages, so nothing jumps when it arrives. */
export default function Loading() {
  return (
    <div className="container-page space-y-8 py-10" aria-busy="true" aria-live="polite">
      <div className="skeleton h-10 w-2/3 max-w-lg" />
      <div className="skeleton h-14 w-full max-w-2xl" />
      <CardGrid />
    </div>
  );
}

export function CardGrid({ n = 8 }: { n?: number }) {
  return (
    <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
      {Array.from({ length: n }, (_, i) => (
        <div key={i} className="overflow-hidden rounded-[var(--radius-card)] bg-surface shadow-[var(--shadow-card)]">
          <div className="skeleton aspect-[4/3] rounded-none" />
          <div className="space-y-2.5 p-4">
            <div className="skeleton h-5 w-1/2" />
            <div className="skeleton h-4 w-5/6" />
            <div className="skeleton h-4 w-2/3" />
          </div>
        </div>
      ))}
    </div>
  );
}
