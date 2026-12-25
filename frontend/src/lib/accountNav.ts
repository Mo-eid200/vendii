import {
  BadgeCheck, BarChart3, BedDouble, Bell, Bookmark, Bot, Briefcase, Building2, CalendarClock, CarFront, ClipboardList, Construction, CreditCard,
  Gauge, Handshake, IdCard, KeyRound, LayoutList, Megaphone, MessageCircleMore, MessagesSquare, ReceiptText, Rss,
  ShieldCheck, Sparkles, Target, UserRound, UserRoundSearch, UsersRound, Wallet, type LucideIcon,
} from "lucide-react";
import { MANAGER_ROLES, SELLER_ROLES } from "./agency";
import { PROJECT_ORG_KINDS } from "./projects";

/** Company roles, from the most rights to the fewest: the owner, admins, then staff (managers, agents, members). */
export const ADMINS = ["owner", "admin"] as const;

export type NavItem = { href: string; key: string; icon: LucideIcon; roles?: readonly string[]; kinds?: readonly string[] };
/** A heading in the menu with the pages under it. The first group of each menu has no heading (key null). */
export type NavGroup = { key: string | null; items: NavItem[] };

/** What you can do as yourself. */
export const PERSONAL: NavGroup[] = [
  {
    key: null, items: [
      { href: "/account", key: "overview", icon: Gauge },
      { href: "/inbox", key: "inbox", icon: MessagesSquare },
      { href: "/account/communications", key: "communications", icon: MessageCircleMore },
    ],
  },
  {
    key: "buySell", items: [
      { href: "/account/listings", key: "listings", icon: LayoutList },
      { href: "/account/deals", key: "deals", icon: Handshake },
      { href: "/account/viewings", key: "viewings", icon: CalendarClock },
      { href: "/account/rentals", key: "rentals", icon: KeyRound },
      { href: "/account/car-rentals", key: "carRentals", icon: CarFront },
      { href: "/account/stays", key: "stays", icon: BedDouble },
      { href: "/account/payments", key: "payments", icon: Wallet },
      { href: "/account/mediation", key: "mediation", icon: Handshake },
    ],
  },
  {
    key: "saved", items: [
      { href: "/account/saved", key: "saved", icon: Bookmark },
      { href: "/account/following", key: "following", icon: Rss },
    ],
  },
  {
    key: "jobs", items: [
      { href: "/account/jobs", key: "jobsForYou", icon: Sparkles },
      { href: "/account/applications", key: "applications", icon: ClipboardList },
      { href: "/account/career", key: "career", icon: IdCard },
    ],
  },
  {
    key: "settings", items: [
      { href: "/account/profile", key: "profile", icon: UserRound },
      { href: "/account/verification", key: "verification", icon: BadgeCheck },
      { href: "/account/security", key: "security", icon: ShieldCheck },
      { href: "/account/notifications", key: "notifications", icon: Bell },
      { href: "/account/plan", key: "plan", icon: CreditCard },
      { href: "/account/invoices", key: "invoices", icon: ReceiptText },
      { href: "/account/assistant", key: "assistant", icon: Bot },
    ],
  },
];

/**
 * What a business can do, in the order a company works: what it offers (listings), the clients and deals that come
 * from them, the company itself (details, public page, team, hiring), then the plan and settings. Each page shows
 * to the roles that can use it: the owner and admins see everything; staff see the daily work.
 */
export const BUSINESS: NavGroup[] = [
  {
    key: null, items: [
      { href: "/account", key: "overview", icon: Gauge },
      { href: "/inbox", key: "inbox", icon: MessagesSquare },
      { href: "/account/communications", key: "communications", icon: MessageCircleMore },
    ],
  },
  {
    key: "listings", items: [
      { href: "/account/listings", key: "companyListings", icon: LayoutList },
      { href: "/account/business/projects", key: "projects", icon: Construction, roles: MANAGER_ROLES, kinds: PROJECT_ORG_KINDS },
      { href: "/account/business/feeds", key: "feeds", icon: Rss, roles: MANAGER_ROLES },
      { href: "/account/marketing", key: "marketing", icon: Megaphone, roles: ADMINS },
    ],
  },
  {
    key: "deals", items: [
      { href: "/account/business/leads", key: "leads", icon: Target, roles: SELLER_ROLES },
      { href: "/account/deals", key: "deals", icon: Handshake },
      { href: "/account/viewings", key: "viewings", icon: CalendarClock },
      { href: "/account/rentals", key: "rentals", icon: KeyRound },
      { href: "/account/car-rentals", key: "carRentals", icon: CarFront },
      { href: "/account/stays", key: "stays", icon: BedDouble },
      { href: "/account/mediation", key: "mediation", icon: Handshake },
    ],
  },
  {
    key: "company", items: [
      { href: "/account/business", key: "company", icon: Building2, roles: ADMINS },
      { href: "/account/profile", key: "companyProfile", icon: UserRound, roles: MANAGER_ROLES },
      { href: "/account/business/team", key: "team", icon: UsersRound },
      { href: "/account/business/performance", key: "performance", icon: BarChart3, roles: SELLER_ROLES },
      { href: "/account/hiring", key: "hiring", icon: UserRoundSearch, roles: MANAGER_ROLES },
      { href: "/account/workspace", key: "workspace", icon: Briefcase },
    ],
  },
  {
    key: "account", items: [
      { href: "/account/plan", key: "businessPlan", icon: CreditCard, roles: ADMINS },
      { href: "/account/invoices", key: "invoices", icon: ReceiptText, roles: ADMINS },
      // The money of bookings paid on VENDII (car rentals, Stays): the company's, so its owner and admins only.
      { href: "/account/payments", key: "payments", icon: Wallet, roles: ADMINS },
      { href: "/account/assistant", key: "assistant", icon: Bot, roles: MANAGER_ROLES },
      // Each person's own sign-in (two-step sign-in, Google/Apple/Microsoft), whatever their role in the company.
      { href: "/account/security", key: "security", icon: ShieldCheck },
    ],
  },
];

export interface NavContext { role: string | null; kind: string | null }

/** The menu this person sees: pages their role and company type allow, and no heading left with nothing under it. */
export function visibleNav(groups: NavGroup[], ctx: NavContext): NavGroup[] {
  return groups
    .map((g) => ({
      ...g,
      items: g.items.filter((n) => (!n.roles || n.roles.includes(ctx.role ?? ""))
        && (!n.kinds || n.kinds.includes(ctx.kind ?? ""))),
    }))
    .filter((g) => g.items.length > 0);
}
