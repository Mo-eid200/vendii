"use client";

import { X } from "lucide-react";
import { useLocale } from "next-intl";
import { useState } from "react";
import { pick } from "@/lib/format";
import { useSiteConfig } from "@/lib/site";
import type { I18nLabel } from "@/lib/types";

/** Site-wide banner, edited in Dashboard → Website → Platform settings → site.announcement. */
export function Announcement() {
  const locale = useLocale();
  const { data } = useSiteConfig();
  const [hidden, setHidden] = useState(false);
  const raw = data?.settings["site.announcement"];
  const text = typeof raw === "string" ? raw : raw && typeof raw === "object" ? pick(raw as I18nLabel, locale) : "";
  if (!text || hidden) return null;
  return (
    <div className="bg-ink text-on-ink" role="status">
      <div className="container-page flex items-center gap-3 py-2 text-sm">
        <p className="flex-1 text-center">{text}</p>
        <button onClick={() => setHidden(true)} aria-label="close"><X size={14} /></button>
      </div>
    </div>
  );
}
