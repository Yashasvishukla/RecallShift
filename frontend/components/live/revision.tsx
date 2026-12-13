"use client";
import { useState } from "react";
import { Button } from "../ui/button";
import { api, Session, useAction } from "./client";

const headings = {
  core: "Core idea",
  why: "Why it works",
  example: "Example",
  limit: "Conditions and limits",
  connection: "Related context",
};
type Point = NonNullable<Session["question"]>["points"][number];
type Section = "core" | "why" | "example" | "limit";

function placePoint({ label, text }: Point): { section: Section; text: string } {
  const scenario = text.match(/^(Mechanism|Workload rationale|Reversal condition):\s+([\s\S]+)/);
  if (scenario) {
    const section = scenario[1] === "Mechanism" ? "core" : scenario[1] === "Workload rationale" ? "why" : "limit";
    return { section, text: scenario[2] };
  }
  if (/^(?:for example|for instance)\b/i.test(text)) return { section: "example", text };
  if (label === "Rationale") return { section: "why", text };
  if (label === "Constraint") return { section: "limit", text };
  return { section: "core", text };
}

export function ReferenceAnswer({ points, checked, setChecked, disabled, missed }: {
  points: Point[];
  checked: number[];
  setChecked: (next: number[]) => void;
  disabled: boolean;
  missed: boolean;
}) {
  const groups = new Map<string, { title?: string; sections: Partial<Record<Section, { index: number; text: string }[]>> }>();
  points.forEach((point, index) => {
    const key = point.context_id ?? point.context ?? "";
    const group = groups.get(key) ?? { title: point.context, sections: {} };
    const { section, text } = placePoint(point);
    (group.sections[section] ??= []).push({ index, text });
    groups.set(key, group);
  });
  return (
    <fieldset className="revision-answer" disabled={disabled || missed}>
      <legend>Reference answer</legend>
      {!missed && <p>Check each point you included in your answer.</p>}
      {[...groups].map(([key, group]) => (
        <div className="revision-context" key={key}>
          {group.title && <h2>{group.title}</h2>}
          {(["core", "why", "example", "limit"] as const).map((section) => {
            const entries = group.sections[section];
            if (!entries) return null;
            return (
              <div className="revision-section" key={section}>
                <h3>{headings[section]}</h3>
                <ul className={missed ? "revision-bullets" : undefined}>
                  {entries.map(({ index, text }) => (
                    <li key={index}>
                      {missed ? text : (
                        <label className="check">
                          <input type="checkbox" checked={checked.includes(index)}
                            onChange={(event) => setChecked(event.target.checked
                              ? [...checked, index] : checked.filter((value) => value !== index))} />
                          {text}
                        </label>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            );
          })}
        </div>
      ))}
    </fieldset>
  );
}

type Example = {
  category: Exclude<keyof typeof headings, "core">;
  source_id: string;
  ordinal: number | null;
  page: number | null;
  title: string;
  quote: string;
};

export function RevisionExamples({ session, owner, provider, disabled }: { session: Session; owner: string; provider: string; disabled: boolean }) {
  const [entries, setEntries] = useState<Example[] | null>(null);
  const { busy, run, error } = useAction();
  return (
    <details className="revision-examples">
      <summary>More from your notes</summary>
      {entries === null ? (
        <>
          <p>Send this question, its reference answer, and selected excerpts from your library to {provider}.</p>
          <Button variant="secondary" disabled={busy || disabled} onClick={() => void run(async () => {
            const result = await api<{ entries: Example[] }>(
              "/sessions/" + session.id + "/revision-examples", "POST",
              { cursor: session.cursor, version: session.version }, owner,
            );
            setEntries(result.entries);
          })}>
            {busy ? "Finding examples…" : "Find with " + provider}
          </Button>
          {error}
        </>
      ) : entries.length ? (
        <ul className="revision-extra">
          {entries.map((entry) => (
            <li key={entry.category}>
              <h3>{headings[entry.category]}</h3>
              <blockquote>{entry.quote}</blockquote>
              <a href={"/sources/" + entry.source_id + (entry.ordinal === null ? "" : "#passage-" + entry.ordinal)}
                target="_blank" rel="noreferrer">
                {entry.title}{entry.page ? " · Page " + entry.page : ""}
              </a>
            </li>
          ))}
        </ul>
      ) : <p role="status">No additional excerpts found for this question.</p>}
    </details>
  );
}
