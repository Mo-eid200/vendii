import type { MetadataRoute } from "next";

/** Installable on phones (Add to Home Screen) — opens straight into search. */
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "VENDII — homes and cars",
    short_name: "VENDII",
    start_url: "/sq",
    display: "standalone",
    background_color: "#f3f5f8",
    theme_color: "#2747d6",
    icons: [
      { src: "/icon-192.png", sizes: "192x192", type: "image/png" },
      { src: "/icon-512.png", sizes: "512x512", type: "image/png" },
      { src: "/icon-512-maskable.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
    shortcuts: [
      { name: "Search", url: "/sq/search" },
      { name: "Post a listing", url: "/sq/sell" },
    ],
  };
}
