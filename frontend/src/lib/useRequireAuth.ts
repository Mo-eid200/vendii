"use client";

import { useEffect } from "react";
import { usePathname, useRouter } from "@/i18n/routing";
import { useAuth } from "./auth";

/** Sends signed-out visitors to /login and brings them back afterwards. */
export function useRequireAuth() {
  const auth = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  useEffect(() => {
    if (auth.ready && !auth.session) router.replace({ pathname: "/login", query: { next: pathname } });
  }, [auth.ready, auth.session, router, pathname]);
  return auth;
}
