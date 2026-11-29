"use client";
import { useEffect, useRef, useState } from "react";
import { Button } from "../ui/button";

export type Me = {
  id: string;
  username: string;
  budget: number;
  timezone: string;
};
export type Note = {
  id: string;
  title: string;
  passage: string;
  decision: string;
  version: number;
  prompt: string | null;
  reference: string | null;
  due_at: string | null;
};
export type Plan = {
  budget: number;
  due_count: number;
  next_due: string | null;
  items: { id: string; title: string; revision: number }[];
  session: { id: string; status: string; cursor: number; total: number } | null;
};
type Question = {
  id: string;
  prompt: string;
  title: string;
  revision: number;
  prompt_version: number;
  reference: string | null;
  passage: string | null;
};
export type Session = {
  id: string;
  status: string;
  cursor: number;
  total: number;
  version: number;
  revealed: boolean;
  missed: boolean;
  answer: string;
  saved_at: string;
  question: Question | null;
};
export type Attempt = {
  key: string;
  item_id: string;
  prompt: string;
  reference: string;
  answer: string;
  missed: boolean;
  rating: string;
  reviewed_at: string;
  due_at: string;
  prompt_version: number;
  rubric_version: number;
  revealed_at: string;
  source_version: number;
  algorithm: string;
};

export function clearDrafts() {
  for (const key of Object.keys(localStorage)) {
    if (key.startsWith("recallshift:")) localStorage.removeItem(key);
  }
}

export async function api<T>(
  path: string,
  method = "GET",
  body?: unknown,
  owner?: string,
): Promise<T> {
  const response = await fetch("/api" + path, {
    method,
    cache: "no-store",
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      "X-RecallShift": "1",
      ...(owner && { "X-Expected-Owner": owner }),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (response.status === 401 && !path.startsWith("/auth/")) {
    clearDrafts();
    location.replace("/login?next=" + encodeURIComponent(location.pathname));
    throw new Error("Sign in to continue.");
  }
  const result = await response.json().catch(() => null);
  if (!response.ok)
    throw new Error(
      typeof result?.detail === "string"
        ? result.detail
        : response.status === 422
          ? "Check the fields and try again."
          : "The request failed. Try again.",
    );
  return result as T;
}

export function useResource<T>(path: string, owner?: string) {
  const [value, setValue] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [sequence, setSequence] = useState(0);
  useEffect(() => {
    let current = true;
    setValue(null);
    setError("");
    api<T>(path, "GET", undefined, owner)
      .then((data) => {
        if (current) setValue(data);
      })
      .catch((e) => {
        if (current) setError(e.message);
      });
    return () => {
      current = false;
    };
  }, [path, owner, sequence]);
  return { value, setValue, error, retry: () => setSequence((s) => s + 1) };
}

export function Waiting({
  error,
  retry,
}: {
  error: string;
  retry: () => void;
}) {
  return error ? (
    <div role="alert">
      <p>{error}</p>
      <Button onClick={retry}>Retry</Button>
    </div>
  ) : (
    <p role="status">Loading workspace…</p>
  );
}

export function useAction() {
  const lock = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function run(fn: () => Promise<void>) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError("");
    try {
      await fn();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Please try again.");
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  return { busy, run, error: error && <p role="alert">{error}</p> };
}

export function date(value: string, me: Me) {
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: me.timezone,
  }).format(new Date(value));
}
