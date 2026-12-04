import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

// Cheap server-side gate: no session cookie → login. The API still validates the JWT on every call.
export function proxy(request: NextRequest) {
  const hasSession = request.cookies.has("ef_session");
  const { pathname } = request.nextUrl;
  if (pathname === "/") {
    return NextResponse.redirect(new URL(hasSession ? "/overview" : "/login", request.url));
  }
  if (pathname === "/login") return NextResponse.next();
  if (!hasSession) return NextResponse.redirect(new URL("/login", request.url));
  return NextResponse.next();
}

export const config = {
  matcher: ["/((?!api|_next/static|_next/image|favicon.ico).*)"],
};
