"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";

export class ApiError extends Error {
  status: number;
  data: unknown;
  constructor(status: number, message: string, data: unknown) {
    super(message);
    this.status = status;
    this.data = data;
  }
}

function messageFrom(data: unknown, status: number): string {
  if (data && typeof data === "object") {
    const d = data as { detail?: unknown; errors?: { field: string; message: string }[] };
    if (Array.isArray(d.errors) && d.errors.length) {
      return d.errors.map((e) => (e.field ? `${e.field}: ${e.message}` : e.message)).join(" · ");
    }
    if (typeof d.detail === "string") return d.detail;
    if (d.detail && typeof d.detail === "object" && "message" in d.detail) {
      return String((d.detail as { message: string }).message);
    }
  }
  if (status === 429) return "Too many requests — please wait a moment.";
  if (status >= 500) return "The server hit an error. Please try again.";
  return `Request failed (${status})`;
}

export async function api<T = unknown>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, headers, ...rest } = init;
  const res = await fetch(`/api/v1${path}`, {
    credentials: "include",
    ...rest,
    headers: { ...(json !== undefined ? { "content-type": "application/json" } : {}), ...headers },
    body: json !== undefined ? JSON.stringify(json) : rest.body,
  });
  if (res.status === 204) return undefined as T;
  const ct = res.headers.get("content-type") ?? "";
  const data = ct.includes("application/json") ? await res.json() : await res.text();
  if (!res.ok) {
    if (res.status === 401 && typeof window !== "undefined" && !path.startsWith("/auth/login")) {
      // Hard navigation on session expiry drops all in-memory customer data from the previous session.
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination
      window.location.href = "/login";
    }
    throw new ApiError(res.status, messageFrom(data, res.status), data);
  }
  return data as T;
}

/** Minimal data hook: loading / error / data / reload. Refetches when `path` changes. */
export function useApi<T>(path: string | null, deps: unknown[] = []) {
  const depKey = JSON.stringify(deps);
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const key = path ? `${path}|${depKey}` : null;
  const [doneKey, setDoneKey] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const seq = useRef(0);

  const load = useCallback(async (silent = false) => {
    if (!path) return;
    const id = ++seq.current;
    if (!silent) setBusy(true);
    try {
      const d = await api<T>(path);
      if (id === seq.current) {
        setData(d);
        setError(null);
      }
    } catch (e) {
      if (id === seq.current) setError(e instanceof Error ? e.message : "Failed to load");
    } finally {
      if (id === seq.current) { setBusy(false); setDoneKey(key); }
    }
  }, [path, key]);

  // Initial / key-change fetch: `loading` is derived from doneKey, so no synchronous setState here.
  useEffect(() => {
    if (!path) return;
    const id = ++seq.current;
    api<T>(path)
      .then((d) => { if (id === seq.current) { setData(d); setError(null); } })
      .catch((e) => { if (id === seq.current) setError(e instanceof Error ? e.message : "Failed to load"); })
      .finally(() => { if (id === seq.current) { setBusy(false); setDoneKey(key); } });
  }, [path, key]);

  const loading = !!key && (doneKey !== key || busy);

  return { data, error, loading, reload: load, setData };
}

export async function download(path: string, filename: string) {
  const res = await fetch(`/api/v1${path}`, { credentials: "include" });
  if (!res.ok) throw new ApiError(res.status, "Export failed", null);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

const noopSubscribe = () => () => {};
/** Read a URL query parameter on the client without useSearchParams (which needs a Suspense boundary). */
export function useQueryParam(name: string): string | null {
  return useSyncExternalStore(noopSubscribe, () => new URLSearchParams(window.location.search).get(name), () => null);
}
