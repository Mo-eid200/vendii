/** Every Rent a car page takes its own VENDII Go neon for the bookings accent (see .go-car in globals.css). */
export default function Layout({ children }: { children: React.ReactNode }) {
  return <div className="go-car">{children}</div>;
}
