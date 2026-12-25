/** Every Stays page takes its own VENDII Go neon for the bookings accent (see .go-stay in globals.css). */
export default function Layout({ children }: { children: React.ReactNode }) {
  return <div className="go-stay">{children}</div>;
}
