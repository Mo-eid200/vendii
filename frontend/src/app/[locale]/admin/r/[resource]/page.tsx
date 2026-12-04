"use client";

import { useParams, useSearchParams } from "next/navigation";
import { Suspense, useMemo } from "react";
import { ResourceView } from "@/components/admin/ResourceView";
import { findResource, useAdminMeta } from "@/lib/admin";

export default function ResourcePage() {
  return (
    <Suspense>
      <Page />
    </Suspense>
  );
}

/** /admin/r/<resource>?f.category_id=…  opens any section pre-filtered (links from the tree, KPIs, etc.). */
function Page() {
  const { resource } = useParams<{ resource: string }>();
  const sp = useSearchParams();
  const meta = useAdminMeta();
  const res = findResource(meta.data, resource);
  const filters = useMemo(() => {
    const out: Record<string, string> = {};
    sp.forEach((v, k) => { if (k.startsWith("f.")) out[k.slice(2)] = v; });
    return out;
  }, [sp]);
  // New records in a filtered view start with the filter values filled in.
  const preset = useMemo(() => (Object.keys(filters).length ? { ...filters } : undefined), [filters]);
  if (!meta.data) return null;
  if (!res) return <p className="text-ink-soft">404</p>;
  return <ResourceView key={`${res.key}?${sp.toString()}`} res={res} initialFilters={filters} preset={preset} />;
}
