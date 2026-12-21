"use client";

import { useQuery } from "@tanstack/react-query";
import { LifeBuoy, X } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";
import { usePathname } from "@/i18n/routing";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { loadQpip, qpipTheme, type QpipWidget } from "@/lib/qpip";
import { dockHidden, useDockConfig } from "./MessagingDock";

// Places with their own chat or a composer at the bottom: no floating help button there.
const HIDDEN = [/^\/inbox/, /^\/admin/, /^\/account\/workspace/, /^\/account\/deals\/./];

/** "Help" button: VENDII's support team on Q-pip. Loads nothing until it is pressed. Signed-in people who have the
 *  messages bar reach support from there instead. */
export function SupportChat() {
  const t = useTranslations("support");
  const { session } = useAuth();
  const dock = useDockConfig();
  const locale = useLocale();
  const pathname = usePathname();
  const cfg = useQuery({
    queryKey: ["support-chat"],
    queryFn: () => api<{ enabled: boolean; tenant_id: string | null; embed_base: string | null }>("/v1/support/chat"),
    staleTime: 10 * 60_000,
  });
  const widget = useRef<QpipWidget | null>(null);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const rtl = locale === "ar";

  useEffect(() => widget.current?.setLanguage(locale), [locale]);
  useEffect(() => { if (open && HIDDEN.some((r) => r.test(pathname))) { widget.current?.close(); setOpen(false); } }, [pathname, open]);

  if (!cfg.data?.enabled || HIDDEN.some((r) => r.test(pathname))) return null;
  if (session && dock.data?.enabled && !dockHidden()) return null;

  async function toggle() {
    if (widget.current) {
      if (open) widget.current.close(); else widget.current.open();
      setOpen(!open);
      return;
    }
    setLoading(true);
    try {
      const sdk = await loadQpip(cfg.data!.embed_base!);
      widget.current = sdk.widget({ tenantId: cfg.data!.tenant_id, lang: locale, theme: qpipTheme(), position: rtl ? "left" : "right" });
      widget.current.open();
      setOpen(true);
    } catch {
      setOpen(false);
    } finally {
      setLoading(false);
    }
  }

  return (
    <>
      {/* Q-pip draws its own round button; ours replaces it so it matches the site and can hide per page.
          Q-pip 4.2+ names it qpip-…-btn; older servers used wasl-…-btn. */}
      <style>{`[id^="qpip-"][id$="-btn"],[id^="wasl-"][id$="-btn"]{display:none!important}`}</style>
      <button type="button" onClick={() => void toggle()} aria-expanded={open} aria-label={open ? t("close") : t("open")}
              className={`motion-pop fixed bottom-5 z-40 inline-flex h-12 items-center gap-2 rounded-full bg-cobalt px-4 font-semibold text-on-cobalt shadow-[var(--shadow-pop,var(--shadow-card))] transition-transform duration-[var(--d-fast)] hover:scale-[1.03] active:scale-95 ${rtl ? "left-5" : "right-5"}`}>
        {open ? <X size={19} /> : <LifeBuoy size={19} className={loading ? "animate-spin" : ""} />}
        <span className="hidden sm:inline">{open ? t("close") : t("open")}</span>
      </button>
    </>
  );
}
