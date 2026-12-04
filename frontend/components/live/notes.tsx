"use client";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { BookOpen } from "lucide-react";
import { Action, Panel, Title } from "../common";
import { Button } from "../ui/button";
import { api, date, ImportStatus, Me, Note, SourceKind, useAction, useResource, Waiting } from "./client";

import { ImportedSource } from "./imports";
import { LibrarySearch } from "./search";

function readPdf(file: File) {
  if (!file.size || file.size > 5 * 1024 * 1024) {
    throw new Error("Choose a PDF of 5 MiB or smaller.");
  }
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",", 2)[1]);
    reader.onerror = () => reject(new Error("The file could not be read. Choose it again."));
    reader.readAsDataURL(file);
  });
}

export function Capture({ me }: { me: Me }) {
  const key = useRef("");
  const [kind, setKind] = useState<SourceKind>("note");
  const { busy, run, error } = useAction();
  return (
    <>
      <Title category="Library" title={kind === "note" ? "Add a private note" : "Add a private source"} />
      <Panel title="Source material">
        <form
          onChange={() => { key.current = ""; }}
          onSubmit={(e) => {
            e.preventDefault();
            const data = new FormData(e.currentTarget);
            void run(async () => {
              key.current ||= crypto.randomUUID();
              const file = data.get("pdf");
              const source = await api<{ id: string }>(
                "/sources",
                "POST",
                {
                  id: key.current,
                  kind,
                  title: data.get("title"),
                  generate: data.has("generate"),
                  schedule_contexts: data.has("schedule_contexts"),
                  ...(kind === "url" && { url: data.get("url") }),
                  ...((kind === "note" || kind === "text") && { passage: data.get("passage") }),
                  ...(file instanceof File && { filename: file.name, content: await readPdf(file) }),
                },
                me.id,
              );
              location.assign("/sources/" + source.id);
            });
          }}
        >
          <label htmlFor="source-kind">Source type</label>
          <select id="source-kind" value={kind} disabled={busy}
            onChange={(event) => {
              setKind(event.target.value as SourceKind);
              key.current = "";
            }}>
            <option value="note">Write a note</option>
            <option value="text">Import pasted text</option>
            <option value="url">Import a public URL</option>
            <option value="pdf">Upload a PDF</option>
          </select>
          <label htmlFor="title">Title</label>
          <input id="title" name="title" required maxLength={180} disabled={busy} />
          {kind === "url" ? (
            <>
              <label htmlFor="source-url">Public URL</label>
              <input id="source-url" name="url" type="url" required maxLength={2048} disabled={busy} />
            </>
          ) : kind === "pdf" ? (
            <>
              <label htmlFor="source-pdf">PDF file</label>
              <small>Choose a text-based PDF up to 5 MiB and 60 pages.</small>
              <input id="source-pdf" name="pdf" type="file" accept=".pdf,application/pdf" required disabled={busy} />
            </>
          ) : (
            <>
              <label htmlFor="passage">Passage</label>
              <textarea id="passage" name="passage" required rows={8} maxLength={32000} disabled={busy} />
            </>
          )}
          <label className="check">
            <input type="checkbox" name="schedule_contexts" defaultChecked disabled={busy} />
            Schedule recall for technology explanations found in this source
          </label>
          {kind !== "note" && me.ai_processing && (
            <label className="check">
              <input name="generate" type="checkbox" disabled={busy} />
              Send selected passages to Grok to suggest practice questions
            </label>
          )}
          {error}
          <Button disabled={busy}>{busy ? "Saving…" : kind === "note" ? "Save note" : "Start import"}</Button>
        </form>
      </Panel>
    </>
  );
}

export function Source({ me, id }: { me: Me; id: string }) {
  const {
    value: note,
    setValue,
    ...state
  } = useResource<Note>("/sources/" + id, me.id);
  const { busy, run, error } = useAction();
  const indexing = note?.kind === "note" && ["queued", "running"].includes(note.job?.status ?? "");
  useEffect(() => {
    if (!indexing) return;
    let mounted = true;
    const timer = window.setInterval(() => {
      void api<ImportStatus>("/sources/" + id + "/status", "GET", undefined, me.id)
        .then((job) => {
          if (mounted) setValue((current) => current?.id === id && job.version > (current.job?.version ?? 0)
            ? { ...current, job } : current);
        }).catch(() => {});
    }, 4000);
    return () => { mounted = false; window.clearInterval(timer); };
  }, [id, indexing, me.id, setValue]);
  if (!note) return <Waiting {...state} />;
  if (note.kind !== "note" && note.job)
    return <ImportedSource key={note.id} me={me} note={note} job={note.job} setNote={setValue} />;
  async function decide(decision: string, fields = {}) {
    const saved = await api<Note>(
      "/sources/" + id + "/decisions",
      "POST",
      { version: note!.version, decision, ...fields },
      me.id,
    );
    setValue(saved);
  }
  return (
    <>
      <Title category="Private note" title={note.title} />
      <Panel title="Original passage">
        <blockquote>{note.passage}</blockquote>
        {note.passage_cards > 0 && <p><Link href="/revision">{note.passage_cards} passage {note.passage_cards === 1 ? "question" : "questions"} in revision</Link></p>}
        {note.job && <p role="status">Search index · {note.job.status}{note.job.message && " · " + note.job.message}</p>}
        {!!note.job?.passages && <p>{note.job.indexed_passages} of {note.job.passages} passages have a current embedding.</p>}
        {note.job && ["cancelled", "failed"].includes(note.job.status) && <Button disabled={busy} onClick={() => void run(async () => {
          await api("/sources/" + id + "/status?action=retry", "POST", undefined, me.id);
          setValue(await api<Note>("/sources/" + id, "GET", undefined, me.id));
        })}>Retry indexing</Button>}
      </Panel>
      {note.decision === "pending" ? (
        <Panel title="Approve a recall question">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const fields = Object.fromEntries(new FormData(e.currentTarget));
              void run(() => decide("approved", fields));
            }}
          >
            <label htmlFor="prompt">Question</label>
            <input id="prompt" name="prompt" required maxLength={2000} />
            <label htmlFor="reference">Reference answer</label>
            <small>Quote the supporting text from your passage.</small>
            <textarea
              id="reference"
              name="reference"
              rows={4}
              required
              defaultValue={note.passage}
              maxLength={32000}
            />
            {error}
            <div className="links">
              <Button disabled={busy}>Approve for practice</Button>
              <Button
                type="button"
                variant="secondary"
                disabled={busy}
                onClick={() => void run(() => decide("rejected"))}
              >
                Reject
              </Button>
            </div>
          </form>
        </Panel>
      ) : (
        <Panel
          title={
            note.decision === "approved"
              ? "Approved for practice"
              : "Question rejected"
          }
        >
          {note.prompt && (
            <>
              <h3>{note.prompt}</h3>
              <blockquote>{note.reference}</blockquote>
            </>
          )}
          {note.due_at && (
            <p>
              Due {date(note.due_at, me)} ({me.timezone})
            </p>
          )}
          <Action href={note.prompt ? "/revision" : "/knowledge"}>
            {note.prompt ? "Open revision plan" : "Return to library"}
          </Action>
        </Panel>
      )}
    </>
  );
}

export function Library({ me }: { me: Me }) {
  const [page, setPage] = useState(0);
  const [searching, setSearching] = useState(false);
  const { value: notes, ...state } = useResource<
    (Pick<Note, "id" | "title" | "decision" | "kind"> & { import_status: ImportStatus["status"] | null })[]
  >("/sources?offset=" + page * 50, me.id);
  return (
    <>
      <Title category="Private sources" title="Your library" />
      <LibrarySearch me={me} onQuery={setSearching} />
      {!searching && <Panel
        title="Saved sources"
        action={<Link href="/knowledge/new">Add a source</Link>}
      >
        {!notes ? (
          <Waiting {...state} />
        ) : (
          <>
            {!notes.length && (
              <p>
                {page
                  ? "End of your library."
                  : "Save your first passage to build a recall question."}
              </p>
            )}
            {notes.map((n) => (
              <Link className="row" key={n.id} href={"/sources/" + n.id}>
                <span className="tile">
                  <BookOpen size={18} />
                </span>
                <span className="grow">
                  <strong>{n.title}</strong>
                  <small>
                    {n.kind !== "note" && n.import_status
                      ? n.import_status === "ready" ? "Ready to review" : n.import_status
                      : n.decision === "pending" ? "Awaiting your approval" : n.decision}
                  </small>
                </span>
              </Link>
            ))}
            <div className="links">
              {page > 0 && (
                <Button variant="secondary" onClick={() => setPage(page - 1)}>
                  Previous notes
                </Button>
              )}
              {notes.length === 50 && (
                <Button variant="secondary" onClick={() => setPage(page + 1)}>
                  More notes
                </Button>
              )}
            </div>
          </>
        )}
      </Panel>}
    </>
  );
}
