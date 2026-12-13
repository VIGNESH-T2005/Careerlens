import { useEffect, useState } from "react";
import { errorMessage, isAbortError } from "./api/client.ts";
import type { ApiClient } from "./api/client.ts";
import type { SearchRequest, SearchResponse } from "./api/types.ts";
import { requestKey } from "./lib/profile.ts";

/** Returns `value` only after it has stopped changing for `delayMs` (avoids one request per keystroke). */
export function useDebounced<T>(value: T, delayMs: number): T {
  const [debounced, setDebounced] = useState<T>(value);
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), delayMs);
    return () => clearTimeout(timer);
  }, [value, delayMs]);
  return debounced;
}

export interface AsyncData<T> {
  data: T | null;
  loading: boolean;
  error: string | null;
  reload: () => void;
}

/** Runs `loader` on mount and whenever `deps` change, cancelling the previous request. */
export function useAsyncData<T>(loader: (signal: AbortSignal) => Promise<T>, deps: readonly unknown[]): AsyncData<T> {
  const [state, setState] = useState<{ data: T | null; loading: boolean; error: string | null }>({
    data: null,
    loading: true,
    error: null,
  });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setState((previous) => ({ ...previous, loading: true, error: null }));
    loader(controller.signal).then(
      (data) => setState({ data, loading: false, error: null }),
      (error: unknown) => {
        if (isAbortError(error)) return;
        setState((previous) => ({ ...previous, loading: false, error: errorMessage(error) }));
      },
    );
    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, attempt]);

  return { ...state, reload: () => setAttempt((count) => count + 1) };
}

export interface SearchState {
  data: SearchResponse | null; // the latest results (kept on screen while a new search runs)
  loading: boolean;
  error: string | null;
  retry: () => void;
}

/** Searches whenever the request changes (after a short pause), ignoring out-of-date responses. */
export function useSearch(client: ApiClient, request: SearchRequest | null, delayMs = 450): SearchState {
  const debounced = useDebounced(request, delayMs);
  const key = requestKey(debounced);
  const waiting = requestKey(request) !== key; // the user is still typing

  const [state, setState] = useState<{ data: SearchResponse | null; loading: boolean; error: string | null }>({
    data: null,
    loading: false,
    error: null,
  });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!debounced) {
      setState({ data: null, loading: false, error: null });
      return;
    }
    const controller = new AbortController();
    setState((previous) => ({ ...previous, loading: true, error: null }));
    client.search(debounced, controller.signal).then(
      (data) => setState({ data, loading: false, error: null }),
      (error: unknown) => {
        if (isAbortError(error)) return;
        setState((previous) => ({ ...previous, loading: false, error: errorMessage(error) }));
      },
    );
    return () => controller.abort();
    // `key` stands for `debounced`: the effect should only run when the search really changed.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, attempt, client]);

  return {
    ...state,
    loading: request !== null && (state.loading || waiting),
    retry: () => setAttempt((count) => count + 1),
  };
}
