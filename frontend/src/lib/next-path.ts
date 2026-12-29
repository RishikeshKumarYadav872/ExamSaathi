const PAGES = /^\/(dashboard|documents|chat|learn|history|settings|evaluation)(?=[/?]|$)/;

/**
 * Where to go after the login. The address comes from the URL, so anybody can write a link
 * with it. Only our own pages are allowed, or the link could lead to a copy of our login page.
 */
export function safeNextPath(path: string | null): string {
  return path !== null && PAGES.test(path) ? path : "/dashboard";
}
