/** The kind of ad being imported, guessed from its link or text before anything is read (the seller confirms it). */
export type ImportKind = "real_estate" | "vehicles" | "jobs";

// Words that ad sites put in their links and that sellers write in their ads, in the languages VENDII serves.
const WORDS: Record<ImportKind, string[]> = {
  vehicles: [
    "makina", "makine", "automjet", "vetur", "auto", "car", "cars", "vehicle", "motor", "moto", "furgon", "kamion",
    "truck", "van", "scooter", "skuter", "bmw", "audi", "mercedes", "volkswagen", "toyota", "benz", "golf", "km",
    "سيارة", "سيارات", "مركبة", "دراجة", "veicol", "autovettur", "macchina",
  ],
  real_estate: [
    "prona", "pasuri", "apartament", "shtepi", "shtëpi", "vile", "vila", "toke", "tokë", "zyre", "dyqan", "garsonier",
    "property", "apartment", "house", "flat", "villa", "land", "office", "home", "real-estate", "realestate", "rent",
    "qira", "shitje", "m2", "شقة", "عقار", "منزل", "فيلا", "أرض", "immobil", "appartament", "casa", "affitto",
  ],
  jobs: [
    "pune", "punë", "punesim", "punësim", "job", "jobs", "career", "careers", "vacancy", "hiring", "recruit", "cv",
    "وظيفة", "وظائف", "lavoro", "offerta-lavoro",
  ],
};

/** The likeliest kind for a link or a pasted ad, or null when nothing points one way. */
export function detectImportKind(input: string): ImportKind | null {
  const text = decodeURIComponent(safe(input)).toLowerCase();
  const tokens = text.split(/[^\p{L}\p{N}]+/u).filter(Boolean);
  const score: Record<ImportKind, number> = { real_estate: 0, vehicles: 0, jobs: 0 };
  for (const kind of Object.keys(WORDS) as ImportKind[]) {
    for (const w of WORDS[kind]) {
      if (/[\u0600-\u06FF]/.test(w) ? text.includes(w) : tokens.some((t) => t === w || (w.length >= 5 && t.startsWith(w)))) score[kind] += 1;
    }
  }
  const best = (Object.entries(score) as [ImportKind, number][]).sort((a, b) => b[1] - a[1]);
  return best[0]![1] > 0 && best[0]![1] > best[1]![1] ? best[0]![0] : null;
}

function safe(s: string): string {
  try { decodeURIComponent(s); return s; } catch { return s.replace(/%/g, " "); }
}
