"use client";

import { useEffect } from "react";
import { useRouter } from "@/i18n/routing";

/** Message settings moved into the Communications center; old links and bookmarks land there. */
export default function MessengerSettingsMoved() {
  const router = useRouter();
  useEffect(() => router.replace("/account/communications"), [router]);
  return <div className="mx-auto max-w-2xl"><div className="skeleton h-40" /></div>;
}
