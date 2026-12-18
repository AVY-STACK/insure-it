import { useSyncExternalStore } from 'react';

/**
 * The short-lived step-one token lives in memory only: never in storage, a URL or the router
 * state, so a reload sends the person back to sign in.
 */
export interface Challenge {
  token: string;
  kind: 'totp' | 'mfa_setup' | 'password_change';
}

let current: Challenge | null = null;
const listeners = new Set<() => void>();

export function setChallenge(next: Challenge | null): void {
  current = next;
  listeners.forEach((l) => {
    l();
  });
}

export function getChallenge(): Challenge | null {
  return current;
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useChallenge(): Challenge | null {
  return useSyncExternalStore(subscribe, getChallenge);
}
