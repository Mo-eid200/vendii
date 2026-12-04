import { redirect } from "next/navigation";

/** Old address; the seller dashboard lives under /account now. */
export default async function OldMyListings({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  redirect(`/${locale}/account/listings`);
}
