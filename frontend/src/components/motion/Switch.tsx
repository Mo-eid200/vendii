"use client";

/** On/off switch whose knob springs across. */
export function Switch({ on, onChange, label }: { on: boolean; onChange(v: boolean): void; label: string }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={label} onClick={() => onChange(!on)}
            className={`relative h-7 w-12 shrink-0 rounded-full transition-colors duration-[var(--d-base)] ${on ? "bg-cobalt" : "bg-line-strong"}`}>
      <span className={`absolute top-1 h-5 w-5 rounded-full bg-white shadow transition-[inset-inline-start] duration-[var(--d-base)] ease-[var(--ease-spring)] ${on ? "start-6" : "start-1"}`} />
    </button>
  );
}
