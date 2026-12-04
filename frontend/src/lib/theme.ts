/** Themes and the cookie that remembers a visitor's choice. Plain module: the server layout reads it too. */
export const DARK_THEMES = ["dusk", "graphite", "midnight"] as const;
export const LIGHT_THEMES = ["daylight", "mist"] as const;
export const THEMES = ["system", ...DARK_THEMES, ...LIGHT_THEMES] as const;
export type Theme = (typeof THEMES)[number];
export const DEFAULT_THEME: Theme = "graphite";
export const THEME_COOKIE = "vendii_theme";

export function isTheme(v: unknown): v is Theme {
  return typeof v === "string" && (THEMES as readonly string[]).includes(v);
}
