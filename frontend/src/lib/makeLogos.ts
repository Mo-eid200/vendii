/**
 * Make logos in /public/makes. The full-colour logos (<key>.webp, 96×96, trimmed and centred) come from the
 * car-logos-dataset by filippofilip95 (MIT licence for the dataset); a few motorcycle makes that it lacks use a
 * one-colour drawing from Simple Icons (<key>.svg, CC0-1.0). Every mark stays the trademark of its owner: VENDII shows
 * it only to name the make a listing is for, as marketplaces do. A make with neither gets a neutral letter tile.
 */
const COLOUR: ReadonlySet<string> = new Set([
  "abarth", "acura", "alfa_romeo", "alpine", "aston_martin", "audi", "bentley", "bmw", "bmw_motorrad", "bugatti",
  "buick", "byd", "cadillac", "chery", "chevrolet", "chrysler", "citroen", "cupra", "dacia", "daewoo", "dodge",
  "ds_automobiles", "ferrari", "fiat", "fisker", "ford", "geely", "genesis", "gmc", "great_wall", "haval", "honda",
  "hummer", "hyundai", "infiniti", "isuzu", "iveco", "jaecoo", "jaguar", "jeep", "kgm", "kia", "ktm", "lada",
  "lamborghini", "lancia", "land_rover", "leapmotor", "lexus", "lincoln", "lotus", "lucid", "lynk_and_co",
  "mahindra", "maserati", "mazda", "mclaren", "mercedes_benz", "mg", "mini", "mitsubishi", "nio", "nissan", "omoda",
  "opel", "ora", "peugeot", "polestar", "porsche", "ram", "renault", "rivian", "rolls_royce", "rover", "saab",
  "seat", "skoda", "smart", "ssangyong", "subaru", "suzuki", "tata", "tesla", "toyota", "triumph", "uaz",
  "volkswagen", "volvo", "xpeng", "zastava", "zeekr",
]);
const MONO: ReadonlySet<string> = new Set(["ducati", "husqvarna", "piaggio", "vespa", "yamaha"]);

export const MAKE_LOGOS: ReadonlySet<string> = new Set([...COLOUR, ...MONO]);

export function makeLogoUrl(make: string): string | null {
  if (COLOUR.has(make)) return `/makes/${make}.webp`;
  if (MONO.has(make)) return `/makes/${make}.svg`;
  return null;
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
