import { CardGrid } from "../loading";

export default function SearchLoading() {
  return (
    <div className="container-page space-y-6 py-8" aria-busy="true">
      <div className="skeleton h-14 w-full" />
      <div className="flex gap-2">{Array.from({ length: 5 }, (_, i) => <div key={i} className="skeleton h-9 w-24 rounded-full" />)}</div>
      <CardGrid n={12} />
    </div>
  );
}
