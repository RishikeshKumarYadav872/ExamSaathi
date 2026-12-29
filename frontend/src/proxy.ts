import { type NextRequest, NextResponse } from "next/server";

import { pagePolicy } from "./lib/csp";

/** Runs before every page. Next.js reads the nonce from the header and adds it to its scripts. */
export function proxy(request: NextRequest) {
  const nonce = crypto.randomUUID();
  const policy = pagePolicy(nonce, process.env.NODE_ENV === "development");
  const headers = new Headers(request.headers);
  headers.set("x-nonce", nonce);
  headers.set("Content-Security-Policy", policy);
  const response = NextResponse.next({ request: { headers } });
  response.headers.set("Content-Security-Policy", policy);
  return response;
}

// Everything except the API and files, which have a fixed policy in next.config.ts.
export const config = { matcher: "/((?!api/|_next/|pdfjs/|favicon.ico).*)" };
