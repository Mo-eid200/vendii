"use client";

import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode, type RefObject } from "react";
import { createPortal } from "react-dom";

const EDGE = 8; // keep this far from the window's edges
const SCOPES = [".go-car", ".go-stay"]; // colour scopes a panel must keep after it leaves its section

/**
 * A panel that opens next to its button, drawn at the top of the page so no section, scroll box or card can clip it.
 * It sits under the button when there is room and flips above it when there isn't, keeps inside the window, follows
 * the button while the page scrolls, and lines up with the button's start edge (right in Arabic). On phones it can open
 * as a sheet from the bottom instead (`sheet`). A press outside the button and the panel calls `onDismiss`.
 */
export function Floating({
  anchor, open, onDismiss, children, className = "", matchWidth = false, align = "start", gap = 6,
  maxHeight = 360, sheet = false, id, role, ariaLabel,
}: {
  anchor: RefObject<HTMLElement | null>; open: boolean; onDismiss(): void; children: ReactNode; className?: string;
  /** Same width as the button (lists). Otherwise the panel's own width classes apply. */
  matchWidth?: boolean; align?: "start" | "end"; gap?: number; maxHeight?: number;
  /** Below the `sm` width, open as a bottom sheet with a dimmed page behind it. */
  sheet?: boolean; id?: string; role?: string; ariaLabel?: string;
}) {
  const panel = useRef<HTMLDivElement>(null);
  const [style, setStyle] = useState<CSSProperties>({ position: "fixed", top: 0, left: 0, visibility: "hidden" });
  const [asSheet, setAsSheet] = useState(false);
  const [scope, setScope] = useState("");
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);

  useLayoutEffect(() => {
    if (!open) return;
    const el = anchor.current;
    if (el) setScope(SCOPES.map((s) => (el.closest(s) ? s.slice(1) : "")).filter(Boolean).join(" "));
    let frame = 0;
    const place = () => {
      const a = anchor.current, p = panel.current;
      if (!a || !p) return;
      const vw = window.innerWidth, vh = window.innerHeight;
      if (sheet && vw < 640) { setAsSheet(true); setStyle({}); return; }
      setAsSheet(false);
      const r = a.getBoundingClientRect();
      const rtl = getComputedStyle(a).direction === "rtl";
      const width = matchWidth ? r.width : Math.min(p.offsetWidth || r.width, vw - 2 * EDGE);
      // start edge: left in LTR, right in RTL; "end" is the other side
      const fromLeft = (align === "start") !== rtl;
      let left = fromLeft ? r.left : r.right - width;
      left = Math.max(EDGE, Math.min(left, vw - width - EDGE));
      const below = vh - r.bottom - gap - EDGE, above = r.top - gap - EDGE;
      const want = Math.min(maxHeight, p.scrollHeight || maxHeight);
      const up = below < want && above > below;
      const room = Math.max(160, Math.min(maxHeight, up ? above : below));
      setStyle({
        position: "fixed", left, width: matchWidth ? width : undefined, maxHeight: room, visibility: "visible",
        ...(up ? { bottom: vh - r.top + gap } : { top: r.bottom + gap }),
      });
    };
    const schedule = () => { cancelAnimationFrame(frame); frame = requestAnimationFrame(place); };
    place();
    schedule(); // once more after the panel has its real size
    window.addEventListener("scroll", schedule, true);
    window.addEventListener("resize", schedule);
    const watch = typeof ResizeObserver !== "undefined" ? new ResizeObserver(schedule) : null;
    if (panel.current) watch?.observe(panel.current);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("scroll", schedule, true);
      window.removeEventListener("resize", schedule);
      watch?.disconnect();
    };
  }, [open, anchor, matchWidth, align, gap, maxHeight, sheet]);

  useEffect(() => {
    if (!open) return;
    const away = (e: PointerEvent) => {
      const t = e.target as Node;
      if (!panel.current?.contains(t) && !anchor.current?.contains(t)) onDismiss();
    };
    document.addEventListener("pointerdown", away);
    return () => document.removeEventListener("pointerdown", away);
  }, [open, anchor, onDismiss]);

  if (!open || !mounted) return null;
  return createPortal(
    <div className={scope}>
      {asSheet && <div aria-hidden className="fixed inset-0 z-[70] bg-night/45 backdrop-blur-[2px]" />}
      <div ref={panel} id={id} role={role} aria-label={ariaLabel} style={style}
           className={`z-[71] flex flex-col overflow-hidden bg-raised shadow-[var(--shadow-float)] ring-1 ring-line motion-safe:animate-[pop-in_140ms_var(--ease-out)]
                       ${asSheet ? "fixed inset-x-0 bottom-0 max-h-[80vh] rounded-t-3xl pb-[env(safe-area-inset-bottom)]" : "rounded-2xl"} ${className}`}>
        {children}
      </div>
    </div>,
    document.body,
  );
}
