import { ApiUnavailableError } from "./api";

export type LoadResult<T> = { ok: true; data: T } | { ok: false; error: string };

/** Render-safe data loading: an unreachable API yields an explicit unavailable state, never invented data. */
export async function safeLoad<T>(fn: () => Promise<T>): Promise<LoadResult<T>> {
  try {
    return { ok: true, data: await fn() };
  } catch (err) {
    const message = err instanceof ApiUnavailableError ? err.message : err instanceof Error ? err.message : String(err);
    return { ok: false, error: message };
  }
}
