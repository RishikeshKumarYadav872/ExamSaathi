/**
 * The Content Security Policy: what the browser may load and run on our pages.
 *
 * Even if an attacker manages to put a <script> into a page, the browser does not run it: it
 * lacks the random number ("nonce") that only this one reply knows.
 */
export function pagePolicy(nonce: string, isDevelopment: boolean): string {
  return [
    "default-src 'self'",
    // "strict-dynamic": scripts that we trust may load the other parts of the app. Browsers then
    // ignore 'self', so an uploaded file could not be used as a script either.
    // React needs eval() for its error messages during development only.
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${isDevelopment ? " 'unsafe-eval'" : ""}`,
    "worker-src 'self'",
    // Styles cannot run code. The progress bars and the PDF viewer need them.
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data:",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");
}

/** For script files. The one that opens PDFs runs on its own, and follows its own policy. */
export const FILE_POLICY = "default-src 'self'; object-src 'none'; frame-ancestors 'none'";

/** For replies of the API, such as a PDF: opened directly, they can do nothing at all. */
export const API_POLICY = "default-src 'none'; frame-ancestors 'none'; sandbox";
