import { useQuery } from "@tanstack/react-query";
import { API_URL, api, currentAccessToken } from "./api";
import type { I18nLabel } from "./types";

export type FieldKind =
  | "text" | "textarea" | "char" | "ltree" | "enum" | "int" | "number" | "money" | "bool" | "uuid" | "ref"
  | "i18n" | "json" | "tags" | "refs" | "date" | "datetime" | "point" | "range" | "image";

export interface AdminField {
  name: string;
  kind: FieldKind;
  label: I18nLabel;
  required: boolean;
  readonly: boolean;
  create_only: boolean;
  list: boolean;
  search: boolean;
  filter: boolean;
  sort: boolean;
  options: string[];
  ref: string | null;
  max_length: number | null;
  min: number | null;
  max: number | null;
  help: I18nLabel | null;
  detail_only: boolean;
}

export interface AdminAction {
  key: string;
  label: I18nLabel;
  confirm: boolean;
  needs_reason: boolean;
  danger: boolean;
}

export interface AdminResource {
  key: string;
  title: I18nLabel;
  description: I18nLabel | null;
  pk: string[];
  default_sort: string;
  can_create: boolean;
  can_update: boolean;
  can_delete: boolean;
  soft_delete: boolean;
  hide_deleted: string | null;
  actions: AdminAction[];
  fields: AdminField[];
}

export interface AdminMeta {
  sections: { key: string; title: I18nLabel; resources: AdminResource[] }[];
  permissions: string[];
  is_owner: boolean;
}

export type Row = Record<string, unknown> & { _key: string };

export interface ListResponse {
  items: Row[];
  total: number;
  total_capped: boolean;
  page: number;
  page_size: number;
}

export interface WriteResponse {
  row: Row;
  catalog: { published: Record<string, number>; errors: Record<string, string> } | null;
}

export function useAdminMeta(enabled = true) {
  return useQuery({
    queryKey: ["admin-meta"],
    queryFn: () => api<AdminMeta>("/v1/admin/meta"),
    enabled,
    staleTime: 5 * 60_000,
    retry: false,
  });
}

export function findResource(meta: AdminMeta | undefined, key: string): AdminResource | undefined {
  return meta?.sections.flatMap((s) => s.resources).find((r) => r.key === key);
}

/** Primary key → the opaque row key the API uses (base64url of a JSON string array). */
export function encodeKey(values: unknown[]): string {
  const json = JSON.stringify(values.map(String));
  const b64 = btoa(String.fromCharCode(...new TextEncoder().encode(json)));
  return b64.replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export async function downloadCsv(resource: string, query: Record<string, string>): Promise<void> {
  const url = new URL(`/v1/admin/r/${resource}/export.csv`, API_URL);
  for (const [k, v] of Object.entries(query)) if (v) url.searchParams.set(k, v);
  const token = currentAccessToken();
  const res = await fetch(url, { headers: token ? { Authorization: `Bearer ${token}` } : {}, credentials: "include" });
  if (!res.ok) throw new Error(`export failed (${res.status})`);
  const blob = await res.blob();
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `${resource}.csv`;
  a.click();
  URL.revokeObjectURL(a.href);
}

/** Batches reference-label lookups: many cells asking for the same table become one request. */
const pending = new Map<string, { ids: Set<string>; timer: ReturnType<typeof setTimeout>; waiters: (() => void)[] }>();
const labelCache = new Map<string, string>();

export function cachedLabel(resource: string, id: string): string | undefined {
  return labelCache.get(`${resource}:${id}`);
}

export function requestLabels(resource: string, ids: string[]): Promise<void> {
  const missing = ids.filter((id) => id && !labelCache.has(`${resource}:${id}`));
  if (missing.length === 0) return Promise.resolve();
  return new Promise((resolve) => {
    let batch = pending.get(resource);
    if (!batch) {
      batch = {
        ids: new Set(),
        waiters: [],
        timer: setTimeout(async () => {
          const b = pending.get(resource)!;
          pending.delete(resource);
          const list = [...b.ids];
          try {
            for (let i = 0; i < list.length; i += 150) {
              const chunk = list.slice(i, i + 150);
              const found = await api<{ value: string; label: string }[]>(`/v1/admin/r/${resource}/lookup`, {
                query: { ids: chunk.join(",") },
              });
              for (const f of found) labelCache.set(`${resource}:${f.value}`, f.label);
              for (const id of chunk) if (!labelCache.has(`${resource}:${id}`)) labelCache.set(`${resource}:${id}`, id.slice(0, 8));
            }
          } catch {
            for (const id of list) labelCache.set(`${resource}:${id}`, id.slice(0, 8));
          }
          b.waiters.forEach((w) => w());
        }, 30),
      };
      pending.set(resource, batch);
    }
    missing.forEach((id) => batch!.ids.add(id));
    batch.waiters.push(resolve);
  });
}
