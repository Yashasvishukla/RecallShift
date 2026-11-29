"use client";
import { useSyncExternalStore } from "react";

export type Rating = "Again" | "Hard" | "Good" | "Easy";
export type Attempt = { answer: string; rating: Rating; at: string };
export type Workspace = {
  answers: Attempt[];
  draft: string;
  revealed: boolean;
  failed: boolean;
  budget: number;
  capture: { title: string; body: string; accepted: boolean } | null;
  edge: "suggested" | "saved" | "dismissed";
  read: boolean;
};
const initial: Workspace = {
  answers: [],
  draft: "",
  revealed: false,
  failed: false,
  budget: 10,
  capture: null,
  edge: "suggested",
  read: false,
};
const key = "revision.wireframe.v1";
let cached: string | null = null,
  value: Workspace = initial,
  volatile = false;
function read() {
  if (volatile) return value;
  try {
    const raw = localStorage.getItem(key);
    if (raw !== cached) {
      cached = raw;
      const parsed = raw ? JSON.parse(raw) : null;
      value =
        parsed && Array.isArray(parsed.answers)
          ? { ...initial, ...parsed }
          : initial;
    }
  } catch {
    volatile = true;
  }
  return value;
}
function listen(fn: () => void) {
  window.addEventListener("storage", fn);
  window.addEventListener("revision-change", fn);
  return () => {
    window.removeEventListener("storage", fn);
    window.removeEventListener("revision-change", fn);
  };
}
export function useWorkspace() {
  return useSyncExternalStore(listen, read, () => initial);
}
export function change(update: (current: Workspace) => Workspace) {
  value = update(read());
  try {
    const raw = JSON.stringify(value);
    localStorage.setItem(key, raw);
    cached = raw;
    volatile = false;
  } catch {
    volatile = true;
  }
  window.dispatchEvent(new Event("revision-change"));
}
