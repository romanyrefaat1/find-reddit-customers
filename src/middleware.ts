import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

/**
 * Beta lock middleware: prevents all pages other than /beta from mounting
 * and redirects visitors to /beta.
 * To disable later, set BETA_LOCK_ENABLED=false in your environment or remove this file.
 */
export function middleware(request: NextRequest) {
  const { pathname } = request.nextUrl;

  // Support shorthand /app/run/<runId> and /runs/<runId> links by redirecting to /app/runs/<runId>
  if (pathname.startsWith("/app/run/")) {
    const url = request.nextUrl.clone();
    url.pathname = `/app/runs/${pathname.slice("/app/run/".length)}`;
    return NextResponse.redirect(url);
  }

  if (pathname.startsWith("/runs/")) {
    const url = request.nextUrl.clone();
    url.pathname = `/app/runs/${pathname.slice("/runs/".length)}`;
    return NextResponse.redirect(url);
  }

  if (process.env.BETA_LOCK_ENABLED === "false") {
    return NextResponse.next();
  }

  // Allow /beta, the /api/beta signup endpoint, /app/runs/*, /api/research, Next.js internals, and static files
  if (
    pathname === "/beta" ||
    pathname.startsWith("/beta/") ||
    pathname === "/api/beta" ||
    pathname.startsWith("/_next/") ||
    pathname === "/favicon.ico" ||
    pathname === "/robots.txt" ||
    pathname === "/sitemap.xml" ||
    // pathname.startsWith("/app/runs/") ||
    pathname === "/api/research"
  ) {
    return NextResponse.next();
  }

  const url = request.nextUrl.clone();
  url.pathname = "/beta";
  url.search = "";
  return NextResponse.redirect(url);
}

export const config = {
  matcher: [
    /*
     * Match all request paths except static asset extensions.
     */
    "/((?!.*\\.(?:svg|png|jpg|jpeg|gif|webp|ico|css|js|map)$).*)",
  ],
};
