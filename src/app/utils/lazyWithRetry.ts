export const CHUNK_RELOAD_STORAGE_KEY = "dataspeak_chunk_reload_attempted";

const CHUNK_ERROR_PATTERNS = [
  "failed to fetch dynamically imported module",
  "importing a module script failed",
  "loading chunk",
  "chunkloaderror",
  "dynamically imported module",
  "error loading dynamically imported module",
  "failed to fetch",
  "load failed",
];

export interface LazyWithRetryOptions {
  retries?: number;
  baseDelayMs?: number;
  reloadOnChunkError?: boolean;
  storage?: Storage | null;
  reloadFn?: () => void;
}

/** Returns true when an error looks like a transient network or stale-chunk import failure. */
export function isChunkLoadError(error: unknown): boolean {
  if (!error) return false;
  const parts: string[] = [];
  if (typeof error === "string") {
    parts.push(error);
  } else if (typeof error === "object") {
    const errObj = error as { name?: unknown; message?: unknown };
    if (typeof errObj.name === "string") parts.push(errObj.name);
    if (typeof errObj.message === "string") parts.push(errObj.message);
  }
  const haystack = parts.join(" ").toLowerCase();
  return CHUNK_ERROR_PATTERNS.some((pattern) => haystack.includes(pattern));
}

function resolveStorage(storage?: Storage | null): Storage | null {
  if (storage !== undefined) return storage;
  if (typeof window === "undefined") return null;
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}

/** Clears the one-shot reload guard so future deploys or manual retries can reload cleanly. */
export function clearChunkReloadGuard(storage?: Storage | null): void {
  const target = resolveStorage(storage);
  if (!target) return;
  try {
    target.removeItem(CHUNK_RELOAD_STORAGE_KEY);
  } catch {
    // Ignore storage access errors in restricted browsing contexts.
  }
}

/**
 * Triggers at most one hard reload per browser session when a stale chunk hash is encountered.
 * Returns true if a reload was initiated, false if already attempted this session.
 */
export function attemptChunkReloadOnce(
  storage?: Storage | null,
  reloadFn?: () => void
): boolean {
  const target = resolveStorage(storage);
  if (target) {
    try {
      if (target.getItem(CHUNK_RELOAD_STORAGE_KEY) === "1") {
        return false;
      }
      target.setItem(CHUNK_RELOAD_STORAGE_KEY, "1");
    } catch {
      // If sessionStorage is unavailable, avoid triggering an unguarded reload loop.
      return false;
    }
  } else if (typeof window === "undefined") {
    return false;
  }

  const doReload = reloadFn ?? (() => window.location.reload());
  doReload();
  return true;
}

function wait(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

/**
 * Wraps a dynamic import() with exponential backoff + jitter retries for chunk/network errors,
 * plus a sessionStorage-guarded single page reload if a deploy rotated chunk hashes.
 */
export function lazyWithRetry<T>(
  importer: () => Promise<T>,
  options: LazyWithRetryOptions = {}
): () => Promise<T> {
  const {
    retries = 3,
    baseDelayMs = 350,
    reloadOnChunkError = true,
    storage,
    reloadFn,
  } = options;

  return async () => {
    let lastError: unknown;
    const maxAttempts = Math.max(1, retries + 1);

    for (let attempt = 0; attempt < maxAttempts; attempt++) {
      try {
        const mod = await importer();
        clearChunkReloadGuard(storage);
        return mod;
      } catch (err) {
        lastError = err;
        if (!isChunkLoadError(err)) {
          throw err;
        }
        const hasMoreAttempts = attempt < maxAttempts - 1;
        if (hasMoreAttempts) {
          if (baseDelayMs > 0) {
            const backoff = baseDelayMs * Math.pow(2, attempt);
            const jitter = Math.floor(Math.random() * Math.min(100, baseDelayMs));
            await wait(backoff + jitter);
          }
          continue;
        }
      }
    }

    if (reloadOnChunkError && isChunkLoadError(lastError)) {
      attemptChunkReloadOnce(storage, reloadFn);
    }
    throw lastError;
  };
}

/**
 * Registers a global listener for Vite's `vite:preloadError` event to recover from
 * post-deploy chunk hash mismatches with at most one automatic reload per session.
 */
export function installVitePreloadErrorHandler(
  targetWindow?: Window,
  storage?: Storage | null,
  reloadFn?: () => void
): () => void {
  const win = targetWindow ?? (typeof window !== "undefined" ? window : undefined);
  if (!win) return () => {};

  const handler = (event: Event) => {
    const reloaded = attemptChunkReloadOnce(storage, reloadFn);
    if (reloaded) {
      event.preventDefault();
    }
  };

  win.addEventListener("vite:preloadError", handler);
  return () => win.removeEventListener("vite:preloadError", handler);
}
