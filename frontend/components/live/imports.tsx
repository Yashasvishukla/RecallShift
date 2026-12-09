"use client";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Panel, Title } from "../common";
import { Button } from "../ui/button";
import { api, Candidate, ImportStatus, Me, Note, SourceChunk, useAction } from "./client";

const stageText = {
  parse: "Reading source and extracting passages",
  embed: "Indexing passages for search",
  extract: "Preparing Grok suggestions",
  done: "Source ready",
};

function active(job: ImportStatus) {
  return job.status === "queued" || job.status === "running";
}

export function ImportedSource({
  me, note, job: initialJob, setNote,
}: {
  me: Me;
  note: Note;
  job: ImportStatus;
  setNote: (note: Note) => void;
}) {
  const [job, setJob] = useState(initialJob);
  const [progressError, setProgressError] = useState("");
  const { busy, error, run } = useAction();
  const path = "/sources/" + note.id;
  const isActive = active(job);

  useEffect(() => {
    if (!isActive) return;
    let stopped = false;
    let polling = false;
    let refreshing = false;
    const stream = new EventSource("/api" + path + "/events?expected_owner=" + encodeURIComponent(me.id));
    function update(next: ImportStatus) {
      if (!stopped) setJob((previous) => next.version >= previous.version ? { ...previous, ...next } : previous);
    }
    async function refresh() {
      if (stopped || refreshing) return;
      refreshing = true;
      try {
        const latest = await api<Note>(path, "GET", undefined, me.id);
        if (!stopped && latest.job) {
          setNote(latest);
          update(latest.job);
          setProgressError("");
        }
      } catch {
        if (!stopped) setProgressError("Could not refresh this import. Retrying…");
      } finally {
        refreshing = false;
      }
    }
    function apply(next: ImportStatus) {
      if (next.version <= initialJob.version) return;
      if (!active(next) || (initialJob.stage === "parse" && next.stage !== "parse")) void refresh();
      else update(next);
    }
    stream.onmessage = (event) => apply(JSON.parse(event.data) as ImportStatus);
    const timer = window.setInterval(async () => {
      if (polling) return;
      polling = true;
      try {
        const next = await api<ImportStatus>(path + "/status", "GET", undefined, me.id);
        if (!stopped) {
          setProgressError("");
          apply(next);
        }
      } catch {
        if (!stopped) setProgressError("Could not check import progress. Retrying…");
      } finally {
        polling = false;
      }
    }, 4000);
    return () => {
      stopped = true;
      stream.close();
      window.clearInterval(timer);
    };
  }, [initialJob.version, isActive, me.id, path, setNote]);

  async function change(action: "retry" | "cancel") {
    const next = await api<ImportStatus>(path + "/status?action=" + action, "POST", undefined, me.id);
    setJob((previous) => next.version >= previous.version ? next : previous);
    const latest = await api<Note>(path, "GET", undefined, me.id);
    setNote(latest);
    if (latest.job) {
      const current = latest.job;
      setJob((previous) => current.version >= previous.version ? current : previous);
    }
  }

  async function saveCandidate() {
    const latest = await api<Note>(path, "GET", undefined, me.id);
    setNote(latest);
    if (latest.job) {
      const current = latest.job;
      setJob((previous) => current.version >= previous.version ? current : previous);
    }
  }

  return (
    <>
      <Title category="Private import" title={note.title} />
      <Panel title="Import progress">
        <p role="status">
          {job.status === "queued" ? "Queued · " : ""}
          {job.status === "failed" ? "Processing stopped · " : ""}
          {job.status === "cancelled" ? "Cancelled · " : ""}
          {stageText[job.stage]}
        </p>
        {job.message && <p>{job.message}</p>}
        <PassageProgress job={job} />
        {progressError && <p role="status">{progressError}</p>}
        {error}
        <div className="links">
          {isActive && <Button variant="secondary" disabled={busy} onClick={() => void run(() => change("cancel"))}>Cancel import</Button>}
          {["failed", "cancelled"].includes(job.status) && (
            <>
              <Button disabled={busy} onClick={() => void run(() => change("retry"))}>
                {job.stage === "extract" ? "Retry Grok suggestions" : job.stage === "embed" ? "Retry indexing" : "Retry import"}
              </Button>
              {job.stage === "parse" && <Link href="/knowledge/new">Paste the source as a note</Link>}
            </>
          )}
        </div>
      </Panel>
      {!!note.chunks?.length && (
        <>
          <Panel title="Revision">
            <PracticeSummary note={note} />
            {note.candidates?.map((candidate) => (
              <CandidateReview key={candidate.id + ":" + candidate.version} me={me} path={path}
                candidate={candidate} chunk={note.chunks?.find((chunk) => chunk.ordinal === candidate.ordinal)}
                pdf={note.kind === "pdf"} onSaved={saveCandidate} />
            ))}
            <WriteQuestion me={me} path={path} chunks={note.chunks} onSaved={saveCandidate} />
          </Panel>
          <Panel title="Source material">
            <Passages note={note} chunks={note.chunks} />
          </Panel>
        </>
      )}
    </>
  );
}

export function PracticeSummary({ note }: { note: Note }) {
  if (note.passage_cards > 0) return <p><Link href="/revision">
    {note.passage_cards} {note.passage_cards === 1 ? "question" : "questions"} added to revision
  </Link></p>;
  if (note.decision === "approved") return null;
  return <p>{note.schedule_contexts
    ? "Saved to your library. No questions have been added to revision."
    : "Saved to your library."}</p>;
}

export function PassageProgress({ job }: { job: ImportStatus }) {
  if (!job.passages) return null;
  return <p>
    {job.passages} {job.passages === 1 ? "passage" : "passages"} extracted
    {job.stage === "embed" && job.indexed_passages !== undefined
      ? ` · ${job.indexed_passages} of ${job.passages} indexed for semantic search`
      : (job.indexed_passages ?? 0) > 0 && ` · ${job.indexed_passages} indexed for semantic search`}
  </p>;
}

function passageName(chunk: SourceChunk, pdf: boolean) {
  return (pdf ? "Page " + chunk.page + " · " : "") + "Passage " + (chunk.ordinal + 1);
}

export function Passages({ note, chunks }: { note: Note; chunks: SourceChunk[] }) {
  useEffect(() => {
    function openAnchor() {
      const id = location.hash.slice(1);
      if (!/^passage-\d+$/.test(id)) return;
      const passage = document.getElementById(id);
      if (passage instanceof HTMLDetailsElement) {
        const list = passage.parentElement;
        if (list instanceof HTMLDetailsElement) list.open = true;
        passage.open = true;
        passage.scrollIntoView();
      }
    }
    openAnchor();
    window.addEventListener("hashchange", openAnchor);
    return () => window.removeEventListener("hashchange", openAnchor);
  }, [chunks]);

  return (
    <>
      {note.final_url && <p><a href={note.final_url} target="_blank" rel="noreferrer">Open original page</a></p>}
      {note.kind === "pdf" && <p><a href={"/api/sources/" + note.id + "/file"} download>Download {note.location}</a></p>}
      <details>
        <summary>Inspect {chunks.length} {chunks.length === 1 ? "passage" : "passages"}</summary>
        {chunks.map((chunk) => (
          <details key={chunk.ordinal} id={"passage-" + chunk.ordinal}>
            <summary>{passageName(chunk, note.kind === "pdf")}</summary>
            <blockquote className="answer">{chunk.passage}</blockquote>
          </details>
        ))}
      </details>
    </>
  );
}

function CandidateReview({ me, path, candidate, chunk, pdf, onSaved }: {
  me: Me;
  path: string;
  candidate: Candidate;
  chunk?: SourceChunk;
  pdf: boolean;
  onSaved: () => Promise<void>;
}) {
  const { busy, error, run } = useAction();
  async function decide(decision: "approved" | "rejected", fields = {}) {
    await api(path + "/decisions", "POST",
      { candidate_id: candidate.id, version: candidate.version, decision, ...fields }, me.id);
    await onSaved();
  }
  return (
    <details>
      <summary>{candidate.prompt}</summary>
      <p>
        {candidate.decision === "pending" ? "Awaiting approval" : candidate.decision === "approved" ? "Approved" : "Rejected"}
        {" · "}{candidate.origin === "grok" ? "Grok suggestion" : "Manually written"}
        {chunk && <> · <a href={"#passage-" + chunk.ordinal}>{passageName(chunk, pdf)}</a></>}
      </p>
      {candidate.decision === "pending" ? (
        <form onSubmit={(event) => {
          event.preventDefault();
          const fields = Object.fromEntries(new FormData(event.currentTarget));
          void run(() => decide("approved", fields));
        }}>
          <label htmlFor={"question-" + candidate.id}>Question</label>
          <input id={"question-" + candidate.id} name="prompt" defaultValue={candidate.prompt}
            required maxLength={2000} />
          <label htmlFor={"quote-" + candidate.id}>Supporting quote</label>
          <textarea id={"quote-" + candidate.id} name="reference" defaultValue={candidate.reference}
            required maxLength={1800} rows={3} />
          {error}
          <div className="links">
            <Button disabled={busy}>Approve for practice</Button>
            <Button variant="secondary" type="button" disabled={busy}
              onClick={() => void run(() => decide("rejected"))}>Reject</Button>
          </div>
        </form>
      ) : (
        <blockquote>{candidate.reference}</blockquote>
      )}
    </details>
  );
}

function WriteQuestion({ me, path, chunks, onSaved }: {
  me: Me;
  path: string;
  chunks: SourceChunk[];
  onSaved: () => Promise<void>;
}) {
  const { busy, error, run } = useAction();
  const [ordinal, setOrdinal] = useState(chunks[0].ordinal);
  const key = useRef("");
  const selected = chunks.find((chunk) => chunk.ordinal === ordinal) ?? chunks[0];
  return (
    <details>
      <summary>Write your own question</summary>
      <form onChange={() => { key.current = ""; }} onSubmit={(event) => {
        event.preventDefault();
        const form = event.currentTarget;
        const fields = Object.fromEntries(new FormData(form));
        void run(async () => {
          key.current ||= crypto.randomUUID();
          await api(path + "/candidates", "POST",
            { ...fields, ordinal: selected.ordinal, id: key.current }, me.id);
          await onSaved();
          form.reset();
          setOrdinal(chunks[0].ordinal);
          key.current = "";
        });
      }}>
        <label htmlFor="question-passage">Supporting passage</label>
        <select id="question-passage" value={selected.ordinal}
          onChange={(event) => setOrdinal(Number(event.target.value))}>
          {chunks.map((chunk) => (
            <option key={chunk.ordinal} value={chunk.ordinal}>Passage {chunk.ordinal + 1}</option>
          ))}
        </select>
        <blockquote className="answer">{selected.passage}</blockquote>
        <label htmlFor="manual-question">Question</label>
        <input id="manual-question" name="prompt" required maxLength={2000} />
        <label htmlFor="manual-quote">Quote the answer exactly from the passage</label>
        <textarea id="manual-quote" name="quote" required maxLength={1800} rows={3} />
        {error}
        <Button disabled={busy}>Save question for review</Button>
      </form>
    </details>
  );
}
