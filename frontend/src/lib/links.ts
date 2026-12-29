export type WebLink = { href: string; site: string };

/**
 * Checks an address from the web before it becomes a link. The API checks it too, but here it
 * would run: a click on "javascript:..." executes code on our page.
 *
 * The site comes from the browser's own reading of the address, so it is where the click goes.
 */
export function toWebLink(url: string): WebLink | null {
  let parsed: URL;
  try {
    parsed = new URL(url);
  } catch {
    return null;
  }
  if (!["http:", "https:"].includes(parsed.protocol) || parsed.username || parsed.password) {
    return null;
  }
  return { href: parsed.href, site: parsed.hostname.replace(/^www\./, "") };
}
