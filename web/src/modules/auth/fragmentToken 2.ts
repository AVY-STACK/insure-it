/**
 * Invite and reset tokens arrive in the URL fragment (#t=...), which browsers never send to a
 * server or in Referer. Read it, then scrub it from the address bar.
 *
 * The token is kept in memory for the rest of the page's life: React StrictMode runs initialisers
 * twice in development, and the second read would otherwise find the fragment already gone.
 */
let held: string | null = null;

export function takeFragmentToken(): string | null {
  const params = new URLSearchParams(window.location.hash.replace(/^#/, ''));
  const token = params.get('t');
  if (token) {
    held = token;
    window.history.replaceState(null, '', window.location.pathname + window.location.search);
  }
  return held;
}

/** Only for tests: a new page load starts with nothing held. */
export function forgetFragmentToken(): void {
  held = null;
}
