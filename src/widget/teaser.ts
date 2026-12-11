/**
 * How often the proactive greeting (teaser) may appear for one visitor.
 *  - session: once per browser tab session (sessionStorage)
 *  - day:     once per 24 hours (localStorage timestamp)
 *  - always:  on every page load
 * Storage failures (private mode, blocked storage) fall back to showing it.
 */
import type { TeaserFrequency } from './appearance';

const DAY_MS = 24 * 60 * 60 * 1000;

export function teaserStorageKey(publicKey: string): string {
  return `dataspeak_teaser_${publicKey}`;
}

export function canShowTeaser(publicKey: string, frequency: TeaserFrequency, now: number = Date.now()): boolean {
  if (frequency === 'always') return true;
  try {
    if (frequency === 'session') {
      return window.sessionStorage.getItem(teaserStorageKey(publicKey)) === null;
    }
    const last = Number(window.localStorage.getItem(teaserStorageKey(publicKey)));
    return !Number.isFinite(last) || last <= 0 || now - last >= DAY_MS;
  } catch {
    return true;
  }
}

export function markTeaserShown(publicKey: string, frequency: TeaserFrequency, now: number = Date.now()): void {
  if (frequency === 'always') return;
  try {
    const store = frequency === 'session' ? window.sessionStorage : window.localStorage;
    store.setItem(teaserStorageKey(publicKey), String(now));
  } catch {
    // Storage blocked: the teaser may show again, which is harmless.
  }
}
