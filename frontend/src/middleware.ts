import createMiddleware from "next-intl/middleware";
import { routing } from "./i18n/routing";

export default createMiddleware(routing);

// /embed pages (shown inside the messages bar) carry their language in the path themselves.
export const config = { matcher: ["/((?!api|v1|_next|_vercel|embed/|.*\\..*).*)"] };
