import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "./api";

/**
 * Fetch a resource. While `poll(data)` returns true the resource is re-fetched every `interval` ms.
 * `reload()` re-fetches immediately and restarts polling (e.g. after an action resumes a run).
 */
export function useApi<T>(path: string | null, options: { poll?: (data: T) => boolean; interval?: number } = {}) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(Boolean(path));
  const [nonce, setNonce] = useState(0);
  const pollRef = useRef(options.poll);
  pollRef.current = options.poll;
  const interval = options.interval ?? 1500;
  const lastPath = useRef<string | null>(null);

  const load = useCallback(async (silent: boolean) => {
    if (!path) return undefined;
    if (!silent) setLoading(true);
    try {
      const result = await api<T>(path);
      setData(result);
      setError(null);
      return result;
    } catch (err) {
      setError(err instanceof ApiError ? err : new ApiError(0, String(err)));
      return undefined;
    } finally {
      if (!silent) setLoading(false);
    }
  }, [path]);

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const silent = lastPath.current === path && nonce > 0;
    lastPath.current = path;
    const tick = async (quiet: boolean) => {
      const result = await load(quiet);
      if (!cancelled && result !== undefined && pollRef.current?.(result)) timer = setTimeout(() => void tick(true), interval);
    };
    void tick(silent);
    return () => { cancelled = true; if (timer) clearTimeout(timer); };
  }, [load, interval, nonce, path]);

  const reload = useCallback(() => setNonce((n) => n + 1), []);
  return { data, error, loading, reload, setData };
}
