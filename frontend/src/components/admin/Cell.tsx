"use client";

import { Check, Minus } from "lucide-react";
import { useEffect, useState } from "react";
import { cachedLabel, requestLabels, type AdminField } from "@/lib/admin";
import { intlLocale, pick } from "@/lib/format";
import type { I18nLabel } from "@/lib/types";
import { Badge, statusTone } from "./ui";

export function RefLabel({ resource, id }: { resource: string; id: string }) {
  const [label, setLabel] = useState(() => cachedLabel(resource, id));
  useEffect(() => {
    if (label) return;
    let live = true;
    void requestLabels(resource, [id]).then(() => live && setLabel(cachedLabel(resource, id)));
    return () => { live = false; };
  }, [resource, id, label]);
  return <span title={id} className="text-ink">{label ?? "…"}</span>;
}

export function Cell({ field, value, locale, full = false }: { field: AdminField; value: unknown; locale: string; full?: boolean }) {
  if (value === null || value === undefined || value === "") return <span className="text-ink-faint">—</span>;
  switch (field.kind) {
    case "bool":
      return value ? <Check size={16} className="text-brand" aria-label="yes" /> : <Minus size={16} className="text-ink-faint" aria-label="no" />;
    case "i18n":
      return <span>{pick(value as I18nLabel, locale)}</span>;
    case "enum":
      return field.name.includes("status") || field.name === "level" || field.name === "state"
        ? <Badge tone={statusTone(String(value))}>{String(value)}</Badge>
        : <span>{String(value)}</span>;
    case "ref":
      return field.ref ? <RefLabel resource={field.ref} id={String(value)} /> : <span>{String(value)}</span>;
    case "refs":
    case "tags": {
      const items = value as unknown[];
      return (
        <span className="flex flex-wrap gap-1">
          {items.slice(0, full ? 999 : 4).map((x, i) => (
            <span key={i} className="rounded bg-ink/5 px-1.5 py-0.5 text-xs">
              {field.kind === "refs" && field.ref ? <RefLabel resource={field.ref} id={String(x)} /> : String(x)}
            </span>
          ))}
          {!full && items.length > 4 && <span className="text-xs text-ink-faint">+{items.length - 4}</span>}
        </span>
      );
    }
    case "datetime": {
      const d = new Date(String(value));
      return <time dateTime={String(value)} title={d.toISOString()}>{d.toLocaleString(intlLocale(locale), { dateStyle: "medium", timeStyle: "short" })}</time>;
    }
    case "date":
      return <time>{new Date(String(value)).toLocaleDateString(intlLocale(locale), { dateStyle: "medium" })}</time>;
    case "money":
      return <span className="tabular-nums">{(Number(value) / 100).toLocaleString(intlLocale(locale), { minimumFractionDigits: 0, maximumFractionDigits: 2 })}</span>;
    case "int":
    case "number":
      return <span className="tabular-nums">{Number(value).toLocaleString(intlLocale(locale))}</span>;
    case "json": {
      const text = JSON.stringify(value, null, full ? 2 : 0);
      return full
        ? <pre className="max-h-72 overflow-auto rounded-lg bg-ink/[0.04] p-2 text-xs" dir="ltr">{text}</pre>
        : <code className="line-clamp-1 max-w-[22ch] text-xs text-ink-soft" dir="ltr">{text}</code>;
    }
    case "point": {
      const p = value as { lat: number; lng: number };
      return <span className="tabular-nums text-xs" dir="ltr">{p.lat.toFixed(5)}, {p.lng.toFixed(5)}</span>;
    }
    case "uuid":
      return <code className="text-xs text-ink-soft" dir="ltr" title={String(value)}>{full ? String(value) : String(value).slice(0, 8)}</code>;
    case "ltree":
    case "range":
      return <code className="text-xs" dir="ltr">{String(value)}</code>;
    case "image":
      // eslint-disable-next-line @next/next/no-img-element
      return <img src={String(value)} alt="" className={full ? "max-h-48 rounded-lg" : "h-9 w-16 rounded-md object-cover"} />;
    case "textarea":
      return full ? <p className="whitespace-pre-wrap">{String(value)}</p> : <span className="line-clamp-2 max-w-[40ch]">{String(value)}</span>;
    default:
      return <span className={full ? "" : "line-clamp-1 max-w-[32ch]"}>{String(value)}</span>;
  }
}
