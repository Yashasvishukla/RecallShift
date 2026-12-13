"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "../ui/button";

type Provider = "openrouter" | "groq" | "xai";
export type Me = {
  id: string;
  username: string;
  budget: number;
  timezone: string;
  ai_processing: boolean;
  brief_provider: Provider | null;
  formatter_provider: Provider;
  formatter_name: string;
  formatter_model: string;
  review_time: string;
};
export type ImportStatus = {
  id: string;
  stage: "parse" | "embed" | "extract" | "done";
  status: "queued" | "running" | "ready" | "failed" | "cancelled";
  version: number;
  message: string | null;
  passages?: number;
  indexed_passages?: number;
};
export type SourceKind = "note" | "text" | "url" | "pdf";
export type SourceChunk = {
  ordinal: number;
  page: number;
  start_offset: number;
  end_offset: number;
  passage: string;
};
export type Candidate = {
  id: string;
  ordinal: number;
  source_version: number;
  origin: "manual" | "grok" | "groq" | "openrouter";
  model: string | null;
  prompt: string;
  reference: string;
  decision: "pending" | "approved" | "rejected";
  version: number;
};
export type Note = {
  id: string;
  title: string;
  passage: string;
  kind: SourceKind;
  location: string | null;
  final_url: string | null;
  job?: ImportStatus;
  chunks?: SourceChunk[];
  candidates?: Candidate[];
  decision: string;
  version: number;
  prompt: string | null;
  reference: string | null;
  due_at: string | null;
  passage_cards: number;
  schedule_contexts: boolean;
};
export const practiceLabels = { recall: "Recall", connect: "Connect", apply: "Apply" };
type PracticeMode = keyof typeof practiceLabels;
export type Evidence = {
  id: string;
  source_id: string;
  source_version: number;
  title: string;
  prompt: string;
  quote: string;
  ordinal: number | null;
  page: number | null;
};
export type Plan = {
  budget: number;
  retention: { target: number; reviews: number; recalled: number; points: number; recalled_points: number; mean_prediction: number | null };
  due_count: number;
  next_due: string | null;
  items: { id: string; title: string; mode: PracticeMode; reason: string }[];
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
  source_id: string | null;
  page: number | null;
  ordinal: number | null;
  mode: PracticeMode;
  reason: string | null;
  contexts: { title: string; prompt: string }[];
  points: { label: string; text: string; context?: string; context_id?: string }[];
  evidence: Evidence[];
  can_load_examples: boolean;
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
  source_id: string | null;
  connection_id: string | null;
  practice_mode: PracticeMode;
  chunk_ordinal: number | null;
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
  point_results: { total: number; correct: number; points: { text: string; context?: string; recalled: boolean }[] } | null;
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
  const retry = useCallback(() => setSequence((s) => s + 1), []);
  return { value, setValue, error, retry };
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

export function localDateISO(timeZone: string, value = new Date()) {
  const parts = new Intl.DateTimeFormat("en", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" })
    .formatToParts(value);
  return ["year", "month", "day"].map((part) => parts.find(({ type }) => type === part)?.value).join("-");
}

export function calendarHref(value: string, me: Me) {
  return "/calendar?day=" + localDateISO(me.timezone, new Date(value));
}
