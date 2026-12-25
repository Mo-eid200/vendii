/**
 * Makes that have a logo in /public/makes/<key>.svg. The drawings come from Simple Icons (simple-icons 16.41.0,
 * released under CC0-1.0). The marks themselves stay the trademarks of their owners; VENDII shows them only to name
 * the make a listing is for. A make without a file here gets a neutral letter tile instead (see MakeLogo).
 */
export const MAKE_LOGOS: ReadonlySet<string> = new Set([
  "acura", "aston_martin", "audi", "bentley", "bmw", "bugatti", "cadillac", "chevrolet", "chrysler", "citroen", "dacia",
  "ds_automobiles", "ducati", "ferrari", "fiat", "ford", "honda", "husqvarna", "hyundai", "infiniti", "iveco", "jeep",
  "kia", "ktm", "lada", "lamborghini", "lucid", "mahindra", "maserati", "mazda", "mclaren", "mg", "mini", "mitsubishi",
  "nissan", "opel", "peugeot", "piaggio", "polestar", "porsche", "ram", "renault", "rolls_royce", "seat", "skoda",
  "smart", "subaru", "suzuki", "tata", "tesla", "toyota", "vespa", "volkswagen", "volvo", "yamaha",
]);

export function makeLogoUrl(make: string): string | null {
  return MAKE_LOGOS.has(make) ? `/makes/${make}.svg` : null;
}

/** Letters for a make without a logo: "Mercedes-Benz" → "MB", "Land Rover" → "LR", "BYD" → "BYD", "Lexus" → "L". */
export function makeInitials(name: string): string {
  const clean = name.trim();
  if (/^[A-Z0-9]{2,3}$/.test(clean)) return clean;
  const words = clean.split(/[\s\-&]+/).filter(Boolean);
  if (words.length === 0) return "?";
  return words.slice(0, 2).map((w) => w[0]!.toLocaleUpperCase()).join("");
}

/** Lower-case, accents off, so "skoda" finds "Škoda" and "citroen" finds "Citroën". */
export function foldForSearch(s: string): string {
  return s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase();
}
