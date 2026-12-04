"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocale } from "next-intl";
import { useEffect, useState } from "react";
import { useRouter } from "@/i18n/routing";
import { api, browserCountry, setBrowserCountry } from "@/lib/api";
import { pick } from "@/lib/format";
import type { I18nLabel } from "@/lib/types";

interface Country { code: string; name_i18n: I18nLabel; default_currency: string }

function flag(code: string): string {
  return String.fromCodePoint(...[...code.toUpperCase()].map((c) => 0x1f1a5 + c.charCodeAt(0)));
}

/** Only live countries are listed (new ones appear once the owner launches them from the dashboard). */
export function CountrySwitcher() {
  const locale = useLocale();
  const router = useRouter();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["countries"], queryFn: () => api<Country[]>("/v1/geo/countries"), staleTime: 10 * 60_000 });
  const [current, setCurrent] = useState<string | undefined>(undefined);
  useEffect(() => setCurrent(browserCountry() ?? q.data?.[0]?.code), [q.data]);
  if (!q.data || q.data.length < 2) return null;
  return (
    <label className="relative">
      <span className="sr-only">Country</span>
      <select
        value={current}
        onChange={(e) => {
          setBrowserCountry(e.target.value);
          setCurrent(e.target.value);
          void qc.invalidateQueries();
          router.refresh();
        }}
        className="h-9 appearance-none rounded-full border border-line-strong bg-surface ps-3 pe-3 text-sm"
      >
        {q.data.map((c) => <option key={c.code} value={c.code}>{flag(c.code)} {pick(c.name_i18n, locale)}</option>)}
      </select>
    </label>
  );
}
