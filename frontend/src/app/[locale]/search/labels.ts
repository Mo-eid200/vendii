import { getTranslations } from "next-intl/server";
import type { CardLabels } from "@/components/ListingCard";

/** Labels the listing cards need, resolved once per request on the server. */
export async function getCardLabels(): Promise<CardLabels & { sectors: Record<string, string> }> {
  const tx = await getTranslations("tx");
  const period = await getTranslations("period");
  const listing = await getTranslations("listing");
  const sectors = await getTranslations("sectors");
  const card = await getTranslations("card");
  const st = await getTranslations("sellerType");
  const rent = await getTranslations("carRental.section");
  return {
    tx: { sale: tx("sale"), rent_long: tx("rent_long"), rent_short: tx("rent_short"), job: tx("job") },
    period: Object.fromEntries(["once", "month", "night", "week", "day", "year", "hour"].map((p) => [p, period(p)])),
    priceOnRequest: listing("priceOnRequest"),
    promoted: card("promoted"),
    photoOf: card.raw("photoOf") as string,
    flash: card("flash"),
    endsIn: card("endsIn"),
    halo: card("halo"),
    views: card.raw("views") as string,  // template; the card fills {n}
    viewsOne: card.raw("viewsOne") as string,  // "1 view", not "1 views"
    also: card.raw("also") as string,    // template; the card fills #
    reduced: card.raw("reduced") as string,  // template; the card fills {pct}
    perM2: card.raw("perM2") as string,      // template; the card fills {v}
    tour: card("tour"),
    video: card("video"),
    verifiedListing: card("verifiedListing"),
    rented: card("rented"),
    newBuild: card("newBuild"),
    sellerType: Object.fromEntries(["private", "broker", "agency", "developer", "dealership", "store", "company"].map((k) => [k, st(k)])),
    // A car card says "هجين · يدوي" in Arabic, not "Hybrid · Manual".
    fuel: rent.raw("fuel") as Record<string, string>,
    gearbox: rent.raw("spec") as Record<string, string>,
    sectors: { real_estate: sectors("real_estate"), vehicles: sectors("vehicles"), jobs: sectors("jobs") },
  };
}
