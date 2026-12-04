import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import type { I18nLabel } from "./types";

export interface SiteConfig {
  country: string;
  currency: string | null;
  flags: Record<string, boolean>;
  settings: Record<string, unknown>;
  languages: { code: string; name_native: string; direction: string; is_default: boolean }[];
  sectors: { key: string; name: string; name_i18n: I18nLabel; icon: string | null }[];
}

/** Feature switches and public settings from the Owner Dashboard. Unknown flags default to ON so a
 *  missing row never hides a working feature. */
export function useSiteConfig() {
  const q = useQuery({ queryKey: ["site-config"], queryFn: () => api<SiteConfig>("/v1/site/config"), staleTime: 60_000 });
  const flag = (key: string) => q.data?.flags[key] ?? true;
  return { ...q, flag };
}
