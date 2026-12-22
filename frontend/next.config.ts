import type { NextConfig } from "next";
import createNextIntlPlugin from "next-intl/plugin";

// Where the messages bar (Q-pip) runs: it may frame /embed pages. Locally, the dev Q-pip on any port.
const MESSAGES_ORIGIN = process.env.NODE_ENV === "production"
  ? "https://chat.vendii.net"
  : "https://chat.vendii.net http://localhost:* http://127.0.0.1:*";

const withNextIntl = createNextIntlPlugin("./src/i18n/request.ts");

/** The API host the web app proxies `/v1/*` to (see src/lib/api.ts for why the browser calls its own origin). */
const API_UPSTREAM = (process.env.API_INTERNAL_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "").replace(/\/$/, "");

/** Every host media can be served from: the configured CDN/media URL plus local MinIO for development. */
function mediaPatterns(): NonNullable<NextConfig["images"]>["remotePatterns"] {
  const out: NonNullable<NonNullable<NextConfig["images"]>["remotePatterns"]> = [
    { protocol: "http", hostname: "localhost", port: "9000" },
    { protocol: "https", hostname: "media.vendii.com" },
    { protocol: "https", hostname: "*.r2.dev" },
    { protocol: "https", hostname: "*.r2.cloudflarestorage.com" },
  ];
  for (const raw of [process.env.NEXT_PUBLIC_MEDIA_URL, process.env.NEXT_PUBLIC_SITE_URL]) {
    if (!raw) continue;
    try {
      const u = new URL(raw);
      out.push({ protocol: u.protocol.replace(":", "") as "http" | "https", hostname: u.hostname, ...(u.port ? { port: u.port } : {}) });
    } catch {
      /* ignore malformed values */
    }
  }
  return out;
}

const config: NextConfig = {
  output: "standalone",
  reactStrictMode: true,
  poweredByHeader: false,
  images: { remotePatterns: mediaPatterns() },
  async rewrites() {
    // On Vercel, vercel.json stamps these proxied requests with X-Vendii-Edge-Key (VENDII_EDGE_KEY), so the
    // API believes the visitor address only for requests that really came through this site.
    if (!API_UPSTREAM || process.env.NEXT_PUBLIC_API_SAME_ORIGIN === "false") return [];
    return [{ source: "/v1/:path*", destination: `${API_UPSTREAM}/v1/:path*` }];
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          { key: "Permissions-Policy", value: "camera=(), microphone=(self), geolocation=(self)" },
          ...(process.env.NODE_ENV === "production"
            ? [{ key: "Strict-Transport-Security", value: "max-age=31536000" }]
            : []),
        ],
      },
      {
        // No other site may frame VENDII pages (clickjacking on sign-in, payments, chat). 'self' keeps
        // same-origin previews working; old browsers read X-Frame-Options, new ones frame-ancestors.
        source: "/((?!embed/).*)",
        headers: [
          { key: "X-Frame-Options", value: "SAMEORIGIN" },
          { key: "Content-Security-Policy", value: "frame-ancestors 'self'" },
        ],
      },
      {
        // The few pages that open inside the messages bar (its gear): only the bar (Q-pip) may frame them.
        source: "/embed/:path*",
        headers: [{ key: "Content-Security-Policy", value: `frame-ancestors 'self' ${MESSAGES_ORIGIN}` }],
      },
    ];
  },
};

export default withNextIntl(config);
