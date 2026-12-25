"use client";

import { Check, ChevronDown, Search, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { MakeLogo } from "@/components/MakeLogo";
import { foldForSearch } from "@/lib/makeLogos";

export interface PickOption { value: string; label: string }

/**
 * A searchable list for long option sets (makes, models). Opens under the field on wide screens and as a sheet from
 * the bottom on phones. Type to filter, arrows to move, Enter to pick, Escape to close. With `logos`, every row carries
 * the make's logo at its end edge, so the logos line up in one column (right in LTR, left in RTL).
 */
export function ListPicker({
  id, options, value, onChange, emptyLabel, placeholder, logos = false, disabled = false, invalid = false,
  ariaLabel, describedBy, title,
}: {
  id?: string; options: PickOption[]; value?: string; onChange(v: string | undefined): void;
  /** Label of a first row that clears the choice ("Any", "—"). Leave out when a choice is required. */
  emptyLabel?: string; placeholder?: string; logos?: boolean; disabled?: boolean; invalid?: boolean;
  ariaLabel?: string; describedBy?: string; title?: string;
}) {
  const t = useTranslations("picker");
  const auto = useId();
  const listId = `${id ?? auto}-list`;
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLUListElement>(null);

  const rows = useMemo<PickOption[]>(() => {
    const q = foldForSearch(query.trim());
    const hits = q ? options.filter((o) => foldForSearch(o.label).includes(q) || o.value.includes(q.replace(/\s+/g, "_"))) : options;
    // Names that start with the query come first: "se" → SEAT before Mercedes-Benz.
    const sorted = q ? [...hits].sort((a, b) => Number(!foldForSearch(a.label).startsWith(q)) - Number(!foldForSearch(b.label).startsWith(q))) : hits;
    return emptyLabel !== undefined && !q ? [{ value: "", label: emptyLabel }, ...sorted] : sorted;
  }, [options, query, emptyLabel]);

  const current = options.find((o) => o.value === value);

  const show = () => {
    if (disabled) return;
    setQuery("");
    const at = rows.findIndex((r) => r.value === (value ?? ""));
    setActive(at < 0 ? 0 : at);
    setOpen(true);
  };
  const close = (focusBack = true) => {
    setOpen(false);
    if (focusBack) trigger.current?.focus();
  };
  const choose = (v: string) => {
    onChange(v || undefined);
    close();
  };

  useEffect(() => {
    if (!open) return;
    input.current?.focus({ preventScroll: true });
    const away = (e: PointerEvent) => { if (!root.current?.contains(e.target as Node)) close(false); };
    document.addEventListener("pointerdown", away);
    return () => document.removeEventListener("pointerdown", away);
  }, [open]);

  useEffect(() => { setActive(0); }, [query]);

  useEffect(() => {
    if (!open) return;
    list.current?.querySelector<HTMLElement>(`[data-i="${active}"]`)?.scrollIntoView({ block: "nearest" });
  }, [active, open]);

  const onKey = (e: React.KeyboardEvent) => {
    const last = rows.length - 1;
    if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(last, a + 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(0, a - 1)); }
    else if (e.key === "Home" && !query) { e.preventDefault(); setActive(0); }
    else if (e.key === "End" && !query) { e.preventDefault(); setActive(last); }
    else if (e.key === "PageDown") { e.preventDefault(); setActive((a) => Math.min(last, a + 8)); }
    else if (e.key === "PageUp") { e.preventDefault(); setActive((a) => Math.max(0, a - 8)); }
    else if (e.key === "Enter") { e.preventDefault(); const r = rows[active]; if (r) choose(r.value); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
    else if (e.key === "Tab") close(false);
  };

  return (
    <div ref={root} className="relative">
      <button ref={trigger} id={id} type="button" disabled={disabled} aria-haspopup="listbox" aria-expanded={open}
              aria-controls={open ? listId : undefined} aria-label={ariaLabel} aria-describedby={describedBy}
              aria-invalid={invalid || undefined}
              onClick={() => (open ? close() : show())}
              onKeyDown={(e) => { if (!open && (e.key === "ArrowDown" || e.key === "ArrowUp")) { e.preventDefault(); show(); } }}
              className={`field flex items-center gap-2.5 text-start disabled:cursor-not-allowed disabled:opacity-60 ${invalid ? "border-danger" : ""} ${open ? "border-cobalt ring-4 ring-cobalt/12" : ""}`}>
        <span className={`min-w-0 flex-1 truncate ${current ? "" : "text-ink-soft"}`}>
          {current?.label ?? (value ? value : placeholder ?? emptyLabel ?? t("choose"))}
        </span>
        {logos && current && <MakeLogo make={current.value} name={current.label} size="sm" />}
        <ChevronDown aria-hidden className={`h-4 w-4 shrink-0 text-ink-faint transition-transform ${open ? "rotate-180" : ""}`} />
      </button>

      {open && (
        <>
          <div aria-hidden className="fixed inset-0 z-40 bg-night/40 sm:hidden" />
          <div role="dialog" aria-label={title ?? ariaLabel}
               className="fixed inset-x-0 bottom-0 z-50 flex max-h-[78vh] flex-col rounded-t-2xl border border-line bg-raised pb-[env(safe-area-inset-bottom)] shadow-[var(--shadow-float)]
                          sm:absolute sm:inset-x-0 sm:bottom-auto sm:top-full sm:mt-1.5 sm:max-h-[22rem] sm:rounded-2xl">
            <div className="flex items-center justify-between px-4 pt-3 sm:hidden">
              <p className="text-sm font-semibold">{title ?? ariaLabel}</p>
              <button type="button" onClick={() => close()} aria-label={t("close")}
                      className="grid h-8 w-8 place-items-center rounded-full text-ink-soft hover:bg-canvas"><X className="h-4 w-4" /></button>
            </div>
            <div className="relative p-2">
              <Search aria-hidden className="pointer-events-none absolute start-5 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-faint" />
              <input ref={input} type="search" value={query} onChange={(e) => setQuery(e.target.value)} onKeyDown={onKey}
                     role="combobox" aria-expanded aria-controls={listId} aria-autocomplete="list"
                     aria-activedescendant={rows[active] ? `${listId}-${active}` : undefined}
                     placeholder={logos ? t("searchMakes") : t("search")} aria-label={logos ? t("searchMakes") : t("search")}
                     className="h-10 w-full rounded-xl border border-line bg-canvas ps-9 pe-3 text-[15px] outline-none placeholder:text-ink-faint focus:border-cobalt" />
            </div>
            <ul ref={list} id={listId} role="listbox" aria-label={title ?? ariaLabel}
                className="quiet-scroll min-h-0 flex-1 overflow-y-auto overscroll-contain px-1.5 pb-1.5">
              {rows.length === 0 && <li className="px-3 py-6 text-center text-sm text-ink-soft">{t("noMatch")}</li>}
              {rows.map((o, i) => {
                const selected = (value ?? "") === o.value;
                return (
                  <li key={o.value || "_none"} id={`${listId}-${i}`} data-i={i} role="option" aria-selected={selected}
                      onPointerMove={() => setActive(i)} onClick={() => choose(o.value)}
                      className={`flex h-11 cursor-pointer select-none items-center gap-3 rounded-xl px-2.5 text-[15px] transition-colors duration-[var(--d-fast)]
                                  ${i === active ? "bg-canvas" : ""} ${selected ? "font-semibold text-cobalt-strong" : ""}`}>
                    <Check aria-hidden className={`h-4 w-4 shrink-0 ${selected ? "text-cobalt" : "invisible"}`} />
                    <span className={`min-w-0 flex-1 truncate ${o.value ? "" : "text-ink-soft"}`}>{o.label}</span>
                    {logos && (o.value ? <MakeLogo make={o.value} name={o.label} /> : <span aria-hidden className="h-8 w-8 shrink-0" />)}
                  </li>
                );
              })}
            </ul>
          </div>
        </>
      )}
    </div>
  );
}
