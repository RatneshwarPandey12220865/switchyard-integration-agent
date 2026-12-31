import { NextResponse, type NextRequest } from "next/server";

// The browser only ever talks to this origin. API calls are forwarded at request time, so the
// same build runs against any backend.
export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  if (pathname.startsWith("/api/")) {
    const api = process.env.API_URL ?? "http://127.0.0.1:8100";
    return NextResponse.rewrite(new URL(pathname + search, api));
  }
  if (!request.cookies.has("switchyard_session")) {
    return NextResponse.redirect(new URL("/login", request.url));
  }
  return NextResponse.next();
}

export const config = { matcher: ["/((?!_next|login|icon.svg).*)"] };
