/** The access token lives here, in memory only. Never storage, never a cookie, never a URL. */
let accessToken: string | null = null;
const listeners = new Set<() => void>();

export const tokenStore = {
  get: (): string | null => accessToken,
  set(token: string | null): void {
    accessToken = token;
  },
};

/** Fired when a refresh fails and the session is over. */
export function onSessionEnded(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function emitSessionEnded(): void {
  listeners.forEach((l) => {
    l();
  });
}
