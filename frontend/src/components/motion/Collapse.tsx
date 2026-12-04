import type { ReactNode } from "react";

/** Height animates from 0 to its content without measuring (CSS grid rows). Content stays mounted so it can animate closed. */
export function Collapse({ open, children, className = "" }: { open: boolean; children: ReactNode; className?: string }) {
  return (
    <div className={`collapse ${className}`} data-open={open} aria-hidden={!open} inert={!open || undefined}>
      <div>{children}</div>
    </div>
  );
}
