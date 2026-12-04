import type { ReactNode } from "react";

/** Re-mounts on every navigation, so each new page settles in once. The header and footer stay still. */
export default function Template({ children }: { children: ReactNode }) {
  return <div className="page-enter">{children}</div>;
}
