"use client";

import { Check, Moon, Palette, Sun, SunMedium, Sunset } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState, type ReactNode } from "react";

export const THEMES = ["system", "daylight", "mist", "dusk", "midnight"] as const;
export type Theme = (typeof THEMES)[number];
export const THEME_COOKIE = "vendii_theme";

const SWATCH: Record<Theme, { bg: string; fg: string; accent: string; icon: ReactNode }> = {
  system: { bg: "linear-gradient(135deg,#f3f5f8 50%,#0b0e14 50%)", fg: "#182033", accent: "#2747d6", icon: <SunMedium size={14} /> },
  daylight: { bg: "#f3f5f8", fg: "#182033", accent: "#2747d6", icon: <Sun size={14} /> },
  mist: { bg: "#e8edeb", fg: "#1d2a2b", accent: "#2b52c4", icon: <Sun size={14} /> },
  dusk: { bg: "#1a1f2b", fg: "#e7eaf1", accent: "#8ea1ff", icon: <Sunset size={14} /> },
  midnight: { bg: "#0b0e14", fg: "#edf0f6", accent: "#7f97ff", icon: <Moon size={14} /> },
};

/** Four looks plus "follow my device". Saved in a cookie so the server renders the right theme (no flash). */
export function ThemeSwitcher({ initial }: { initial: Theme }) {
  const t = useTranslations("theme");
  const [theme, setTheme] = useState<Theme>(initial);
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !box.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);

  function choose(next: Theme) {
    setTheme(next);
    document.documentElement.dataset.theme = next;
    document.cookie = `${THEME_COOKIE}=${next}; path=/; max-age=31536000; samesite=lax`;
    setOpen(false);
  }

  return (
    <div className="relative" ref={box}>
      <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-haspopup="menu"
              className="btn-icon h-9 w-9 text-ink-soft" aria-label={t("choose")}>
        <Palette size={18} />
      </button>
      {open && (
        <div role="menu" className="absolute end-0 top-11 z-40 w-60 rounded-[var(--radius-card)] bg-raised p-2 shadow-[var(--shadow-float)] ring-1 ring-line">
          {THEMES.map((k) => {
            const sw = SWATCH[k];
            return (
              <button key={k} role="menuitemradio" aria-checked={theme === k} onClick={() => choose(k)}
                      className={`flex w-full items-center gap-3 rounded-[var(--radius-control)] p-2 text-start transition-colors hover:bg-ink/5 ${theme === k ? "bg-ink/5" : ""}`}>
                <span className="relative flex h-9 w-12 shrink-0 items-end justify-end overflow-hidden rounded-lg ring-1 ring-line"
                      style={{ background: sw.bg, color: sw.fg }}>
                  <span className="m-1 h-2.5 w-5 rounded-full" style={{ background: sw.accent }} />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="flex items-center gap-1.5 text-sm font-semibold">{sw.icon} {t(`name.${k}`)}</span>
                  <span className="block text-xs text-ink-soft">{t(`hint.${k}`)}</span>
                </span>
                {theme === k && <Check size={16} className="text-cobalt" />}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
