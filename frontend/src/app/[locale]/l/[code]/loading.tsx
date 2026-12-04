export default function ListingLoading() {
  return (
    <div className="container-page grid gap-8 py-8 lg:grid-cols-[1fr_380px]" aria-busy="true">
      <div className="space-y-5">
        <div className="skeleton aspect-[16/10] w-full rounded-[var(--radius-page)]" />
        <div className="skeleton h-9 w-3/4" />
        <div className="skeleton h-5 w-1/3" />
        <div className="space-y-2.5">{Array.from({ length: 5 }, (_, i) => <div key={i} className="skeleton h-4" style={{ width: `${92 - i * 9}%` }} />)}</div>
      </div>
      <div className="space-y-4">
        <div className="skeleton h-40 w-full rounded-[var(--radius-card)]" />
        <div className="skeleton h-28 w-full rounded-[var(--radius-card)]" />
      </div>
    </div>
  );
}
