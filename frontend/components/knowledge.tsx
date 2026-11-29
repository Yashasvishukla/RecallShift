"use client";
import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { BookOpen, GitFork, Search as SearchIcon } from "lucide-react";
import { concepts, comparisonPath, sourcePath } from "../lib/content";
import { change, useWorkspace } from "../lib/store";
import { Action, Panel, Title } from "./common";
import { Button } from "./ui/button";

export function Capture() {
  const [mode, setMode] = useState<"note" | "import">("note");
  const s = useWorkspace(),
    router = useRouter(),
    [title, setTitle] = useState(s.capture?.title || ""),
    [body, setBody] = useState(s.capture?.body || "");
  return (
    <>
      <Title category="Library" title="Add knowledge">
        Capture the passage you want to remember. Its wording stays available
        for later review.
      </Title>
      <div className="capturemodes" role="group" aria-label="Capture method">
        <Button
          variant={mode === "note" ? "default" : "secondary"}
          aria-pressed={mode === "note"}
          onClick={() => setMode("note")}
        >
          Paste a note
        </Button>
        <Button
          variant={mode === "import" ? "default" : "secondary"}
          aria-pressed={mode === "import"}
          onClick={() => setMode("import")}
        >
          Preview URL or PDF import
        </Button>
      </div>
      {mode === "import" ? (
        <ImportPreview />
      ) : (
        <Panel title="Source note">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (!title.trim() || !body.trim()) return;
              change((x) => ({
                ...x,
                capture: {
                  title: title.trim(),
                  body: body.trim(),
                  accepted: false,
                },
              }));
              router.push(sourcePath);
            }}
          >
            <label htmlFor="source-title">Source title</label>
            <input
              id="source-title"
              required
              maxLength={160}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
            <label htmlFor="passage">Passage or technical note</label>
            <textarea
              id="passage"
              required
              rows={6}
              maxLength={12000}
              value={body}
              onChange={(e) => setBody(e.target.value)}
            />
            <p className="hint">
              This local preview holds one personal note. Use sample text.
              Submitting replaces the previous note.
            </p>
            <Button type="submit" disabled={!title.trim() || !body.trim()}>
              Review source
            </Button>
          </form>
        </Panel>
      )}
    </>
  );
}
function ImportPreview() {
  const [stage, setStage] = useState<"choose" | "failed" | "ready">("choose");
  return (
    <Panel title="Import examples">
      <p>
        Explore two sample outcomes. Live URL fetching and PDF parsing require
        the ingestion service.
      </p>
      {stage === "choose" ? (
        <div className="links">
          <Button onClick={() => setStage("ready")}>
            Inspect article import
          </Button>
          <Button variant="secondary" onClick={() => setStage("failed")}>
            Inspect unreadable PDF
          </Button>
        </div>
      ) : stage === "failed" ? (
        <div role="status">
          <h3>No readable text in the PDF</h3>
          <p>
            Paste the passage from your notes, or retry with a searchable PDF.
          </p>
          <Button variant="secondary" onClick={() => setStage("choose")}>
            Choose another example
          </Button>
        </div>
      ) : (
        <div role="status">
          <h3>Passages ready for review</h3>
          <p>
            Index design notes · 3 excerpts. Inspect an extracted idea alongside
            its source before practising it.
          </p>
          <Action href="/knowledge/inverted-index">
            Review the first idea
          </Action>
        </div>
      )}
    </Panel>
  );
}
export function Source() {
  const s = useWorkspace(),
    router = useRouter();
  return (
    <>
      <Title
        category="Source review"
        title={s.capture?.title || "Index design notes"}
      >
        {s.capture
          ? "Check the wording before you add it to your library."
          : "Three authored excerpts connect each exercise to its reference."}
      </Title>
      <Panel title={s.capture ? "Original passage" : "Sample passages"}>
        {s.capture ? (
          <>
            <blockquote>{s.capture.body}</blockquote>
            <div className="links">
              <Button
                onClick={() => {
                  change((x) => ({
                    ...x,
                    capture: x.capture
                      ? { ...x.capture, accepted: true }
                      : null,
                  }));
                  router.push("/knowledge");
                }}
              >
                {s.capture.accepted ? "Return to library" : "Approve source"}
              </Button>
              <Action href="/knowledge/new" variant="secondary">
                Edit note
              </Action>
            </div>
          </>
        ) : (
          concepts.map((c, i) => (
            <div className="excerpt" key={c.id}>
              <small>
                §{i + 1} · {c.name}
              </small>
              <p>{c.summary}</p>
            </div>
          ))
        )}
      </Panel>
    </>
  );
}
export function Library({ search = false }: { search?: boolean }) {
  const s = useWorkspace(),
    [q, setQ] = useState(""),
    needle = q.toLowerCase().trim();
  const items = [
    ...concepts.map((c) => ({
      title: c.name,
      detail: c.field,
      body: c.summary,
      path: "/knowledge/" + c.id,
    })),
    ...(s.capture?.accepted
      ? [
          {
            title: s.capture.title,
            detail: "Personal source",
            body: s.capture.body,
            path: sourcePath,
          },
        ]
      : []),
    ...(search
      ? [
          {
            title: "B-tree and inverted indexes",
            detail: "Technical comparison",
            body: "range term postings",
            path: comparisonPath,
          },
        ]
      : []),
  ].filter((c) =>
    (c.title + " " + c.detail + " " + c.body).toLowerCase().includes(needle),
  );
  return (
    <>
      <Title
        category="Knowledge"
        title={search ? "Search your workspace" : "Knowledge library"}
      >
        {search
          ? "Find a concept, accepted source or comparison."
          : "Return to the concepts and sources behind your practice."}
      </Title>
      <label htmlFor="query">
        {search ? "Search knowledge" : "Filter library"}
      </label>
      <div className="searchbox">
        <SearchIcon size={18} />
        <input
          id="query"
          type="search"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Try “index”"
        />
      </div>
      <Panel
        title={items.length + (items.length === 1 ? " result" : " results")}
      >
        {items.map((c) => (
          <Link className="row" href={c.path} key={c.path}>
            <span className="tile">
              <BookOpen size={20} />
            </span>
            <div>
              <strong>{c.title}</strong>
              <small>{c.detail}</small>
            </div>
          </Link>
        ))}
        {!items.length && (
          <p>No matches. Try a concept name or a word from the passage.</p>
        )}
      </Panel>
    </>
  );
}
export function Concept({ id }: { id: string }) {
  const c = concepts.find((item) => item.id === id)!;
  return (
    <>
      <Title category={c.field} title={c.name}>
        {c.summary}
      </Title>
      <div className="split">
        <Panel title="Worked example">
          <p>{c.example}</p>
          <details>
            <summary>View source passage</summary>
            <small>Index design notes · §{concepts.indexOf(c) + 1}</small>
            <blockquote>{c.summary}</blockquote>
          </details>
        </Panel>
        <Panel title="Practice this idea">
          <p>
            Explain the mechanism, compare two choices, then apply them to a new
            workload.
          </p>
          <Action href="/revision">View practice plan</Action>
        </Panel>
      </div>
      <Action variant="secondary" href="/graph">
        Explore related concepts
      </Action>
    </>
  );
}
export function Graph() {
  const [selected, setSelected] = useState(0),
    c = concepts[selected];
  return (
    <>
      <Title category="Knowledge" title="Knowledge graph">
        Choose a concept to inspect its relationship and the evidence for it.
      </Title>
      <div className="split">
        <Panel title="Index design">
          <div className="graphmap">
            <div className="hub">
              <GitFork size={20} />
              Index design
            </div>
            <div className="branches">
              {concepts.map((item, i) => (
                <button
                  aria-pressed={selected === i}
                  key={item.id}
                  onClick={() => setSelected(i)}
                >
                  {item.name}
                </button>
              ))}
            </div>
          </div>
        </Panel>
        <Panel title={c.name}>
          <p className="eyebrow">
            {
              [
                "Uses posting lists",
                "Uses ordered keys",
                "Adds maintenance cost",
              ][selected]
            }
          </p>
          <p>{c.summary}</p>
          <Action variant="secondary" href={"/knowledge/" + c.id}>
            Inspect concept
          </Action>
        </Panel>
      </div>
    </>
  );
}
export function Connections() {
  const s = useWorkspace();
  return (
    <>
      <Title category="Knowledge" title="Connections">
        Inspect why two ideas belong together and decide which links to keep.
      </Title>
      <Panel title="Index selection">
        <p>
          Both structures support lookup. The predicate changes which structure
          is useful.
        </p>
        <Action href={comparisonPath}>Compare indexes</Action>
      </Panel>
      <Panel title="Suggested relationship">
        <p>
          Additional indexes can increase the physical work required for a
          single logical update.
        </p>
        <details>
          <summary>View supporting passage</summary>
          <blockquote>{concepts[2].example}</blockquote>
          <small>Index design notes · §3, worked example</small>
        </details>
        <div className="links">
          {s.edge === "suggested" ? (
            <>
              <Button onClick={() => change((x) => ({ ...x, edge: "saved" }))}>
                Keep connection
              </Button>
              <Button
                variant="quiet"
                onClick={() => change((x) => ({ ...x, edge: "dismissed" }))}
              >
                Dismiss
              </Button>
            </>
          ) : (
            <>
              <span role="status">
                {s.edge === "saved"
                  ? "Connection saved"
                  : "Suggestion dismissed"}
              </span>
              <Button
                variant="quiet"
                onClick={() => change((x) => ({ ...x, edge: "suggested" }))}
              >
                Undo
              </Button>
            </>
          )}
        </div>
      </Panel>
    </>
  );
}
export function Comparison() {
  return (
    <>
      <Title
        category="Technical comparison"
        title="B-tree and inverted indexes"
      >
        Which structure matches the question your user is asking?
      </Title>
      <Panel title="Decision matrix">
        <table>
          <caption className="sr-only">
            Index choice by query and maintenance cost
          </caption>
          <thead>
            <tr>
              <th>Decision</th>
              <th>B-tree</th>
              <th>Inverted index</th>
            </tr>
          </thead>
          <tbody>
            {[
              ["Lookup", "Seek an ordered key", "Find a term’s postings"],
              [
                "Best fit",
                "Price between two bounds",
                "Documents containing a word",
              ],
              [
                "Update cost",
                "Maintain ordered entries",
                "Update affected term lists",
              ],
            ].map((r) => (
              <tr key={r[0]}>
                <th scope="row">{r[0]}</th>
                <td>{r[1]}</td>
                <td>{r[2]}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <details>
          <summary>Inspect evidence</summary>
          {concepts.slice(0, 2).map((c) => (
            <p key={c.id}>
              <Link href={"/knowledge/" + c.id}>{c.name}</Link> · {c.summary}
            </p>
          ))}
        </details>
        <div className="links">
          <Action href="/revision">Practice this comparison</Action>
        </div>
      </Panel>
    </>
  );
}
