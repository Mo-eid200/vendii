import type { MetadataRoute } from "next";

const SITE = (process.env.NEXT_PUBLIC_SITE_URL || "https://vendii.net").replace(/\/$/, "");

/** Search engines: everything public, nothing private (accounts, dashboards, messages, sign-in, drafts). */
export default function robots(): MetadataRoute.Robots {
  const privatePaths = ["/account", "/admin", "/inbox", "/me", "/login", "/auth", "/sell"];
  return {
    rules: [{ userAgent: "*", allow: "/", disallow: ["/api/", "/*?*cursor=", ...privatePaths.flatMap((p) => [p, `/*${p}`])] }],
    sitemap: `${SITE}/sitemap.xml`,
    host: SITE,
  };
}
