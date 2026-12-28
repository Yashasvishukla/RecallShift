"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { ArrowLeft, ArrowRight, ArrowUpRight, BookOpen, ChevronRight, FileText, Link2, Network } from "lucide-react";
import { Action } from "../common";
import { Button } from "../ui/button";
import { api, calendarHref, date, ImportStatus, Me, Note, SourceKind, useAction, useResource, Waiting } from "./client";
import { Digest, ReadingBrief, ReadingReview, PageHeading, SourceLabel, sourceKinds } from "./reading";
import { LibrarySearch } from "./search";

type SavedSource = SourceLabel & { import_status: ImportStatus["status"] | null };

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

const formats = [
  { value: "url", label: "Article link", icon: Link2 },
  { value: "text", label: "Paste text", icon: FileText },
  { value: "pdf", label: "Upload PDF", icon: BookOpen },
] as const;

export function Capture({ me }: { me: Me }) {
  const key = useRef("");
  const [kind, setKind] = useState<SourceKind>("url");
  const { busy, run, error } = useAction();
  return <>
    <PageHeading title="Add a source">Save a reading now. Review it when you’re ready.</PageHeading>
    <div className="capture-card reading-card">
      <div className="capture-tabs" aria-label="Source type" role="group">
        {formats.map(({ value, label, icon: Icon }) => <button type="button" key={value} disabled={busy}
          aria-pressed={kind === value} onClick={() => { setKind(value); key.current = ""; }}>
          <Icon size={17} aria-hidden /> {label}
        </button>)}
      </div>
      <form className="capture-form" key={kind} onChange={() => { key.current = ""; }} onSubmit={(event) => {
        event.preventDefault();
        const fields = new FormData(event.currentTarget);
        void run(async () => {
          key.current ||= crypto.randomUUID();
          const file = fields.get("pdf");
          const title = String(fields.get("title") ?? "").trim() || (file instanceof File ? file.name.slice(0, 180) : undefined);
          const input = {
            id: key.current, kind, title,
            ...(kind === "url" && { url: String(fields.get("url") ?? "").trim() }),
            ...(kind === "text" && { passage: fields.get("passage") }),
            ...(file instanceof File && { filename: file.name, content: await readPdf(file) }),
          };
          const result = await api<{ id: string }>("/sources", "POST", input, me.id);
          location.assign("/sources/" + result.id);
        });
      }}>
        {kind === "url" ? <>
          <label htmlFor="source-url">Article URL</label>
          <input id="source-url" name="url" type="url" placeholder="https://example.com/article" required maxLength={2048} disabled={busy} />
        </> : kind === "pdf" ? <>
          <label htmlFor="source-pdf">PDF file</label>
          <input id="source-pdf" name="pdf" type="file" accept=".pdf,application/pdf" required disabled={busy} />
          <small>Text-based PDF, up to 5 MiB and 60 pages.</small>
        </> : <>
          <label htmlFor="title">Title</label>
          <input id="title" name="title" required maxLength={180} disabled={busy} />
          <label htmlFor="passage">Source text</label>
          <textarea id="passage" name="passage" required rows={7} maxLength={32000} disabled={busy} />
        </>}
        {error}
        <Button disabled={busy}>{busy ? "Saving…" : "Create digest"} <ArrowRight size={18} aria-hidden /></Button>
      </form>
    </div>
  </>;
}

export function Source({ me, id, revision = false }: { me: Me; id: string; revision?: boolean }) {
  const path = "/sources/" + id;
  const { value: source, setValue, ...state } = useResource<Note & { digest: Digest }>(path, me.id);
  const { busy, run, error } = useAction();
  const [highlight, setHighlight] = useState<{ ordinal: number; start: number; end: number } | null>(null);
  const quotation = useRef<HTMLElement>(null);
  useEffect(() => {
    if (highlight) quotation.current?.scrollIntoView({ block: "center" });
  }, [highlight]);
  const processing = !(revision && source?.digest.brief) &&
    (source?.job?.status === "queued" || source?.job?.status === "running");
  useEffect(() => {
    if (!processing) return;
    let current = true;
    let timer = 0;
    const update = async () => {
      try {
        const latest = await api<Note & { digest: Digest }>(path, "GET", undefined, me.id);
        if (!current) return;
        setValue(latest);
        if (latest.job?.status !== "queued" && latest.job?.status !== "running") return;
      } catch {
        if (!current) return;
      }
      timer = window.setTimeout(update, 2000);
    };
    timer = window.setTimeout(update, 1500);
    return () => { current = false; window.clearTimeout(timer); };
  }, [me.id, path, processing, setValue]);
  const passageCount = source?.chunks?.length || (source?.passage ? 1 : 0);
  useEffect(() => {
    if (revision || !passageCount) return;
    function openPassage() {
      const hash = window.location.hash.slice(1);
      if (!/^passage-\d+$/.test(hash)) return;
      const passage = document.getElementById(hash);
      const original = passage?.closest("details");
      if (passage && original) {
        original.open = true;
        const range = new URLSearchParams(window.location.search).get("highlight")?.match(/^(\d+)-(\d+)-(\d+)$/);
        setHighlight(range && hash === "passage-" + range[1] ?
          { ordinal: Number(range[1]), start: Number(range[2]), end: Number(range[3]) } : null);
        passage.scrollIntoView();
      }
    }
    openPassage();
    window.addEventListener("hashchange", openPassage);
    return () => window.removeEventListener("hashchange", openPassage);
  }, [id, passageCount, revision]);
  if (!source || source.id !== id) return <Waiting {...state} />;
  const hasDigest = Boolean(source.digest.brief);
  if (revision && hasDigest) return <ReadingReview key={id} digest={source.digest} me={me}
    onSave={async review => setValue({ ...source, digest: { ...source.digest, review } })} />;
  const failed = source.job?.status === "failed" || source.job?.status === "cancelled";
  const original = source.final_url ?? (source.kind === "url" ? source.location : null);
  return <article className="reading-article source-digest">
    <Link className="reading-back" href="/knowledge"><ArrowLeft size={16} aria-hidden /> Library</Link>
    <header className="reading-heading">
      <p className="source-meta">{sourceKinds[source.kind]}{original && <> <span aria-hidden>·</span> <a href={original} target="_blank" rel="noreferrer">
        {new URL(original).hostname} <ArrowUpRight size={14} aria-hidden />
      </a></>}{source.kind === "pdf" && <> <span aria-hidden>·</span> <a href={"/api" + path + "/file"} download>Download original</a></>}</p>
      <h1>{source.title}</h1>
    </header>
    {hasDigest && <div className="reading-actions digest-actions">
      <Action href={"/revision/read/" + id}><BookOpen size={17} aria-hidden /> {source.digest.questions.length ? "Start Active Recall" : "Open revision notes"}</Action>
      <Action variant="secondary" href={"/revision/compare?source=" + id}>Compare designs</Action>
      <Action variant="secondary" href={"/graph?source=" + id}><Network size={17} aria-hidden /> Explore connections</Action>
      {source.digest.review.due_at && <Link className="scheduled-source" href={calendarHref(source.digest.review.due_at, me)}>
        Review scheduled for {date(source.digest.review.due_at, me)}
      </Link>}
    </div>}
    {processing && <p className="reading-status" role="status">
      {hasDigest ? "Indexing for related sources…" : "Reading your source and preparing the digest…"}
    </p>}
    {failed && <div className="reading-card">
      <p role="status">{source.job?.message ?? "Source processing stopped."}</p>
      <div className="reading-actions">
        <Button disabled={busy} onClick={() => void run(async () => {
          const job = await api<ImportStatus>(path + "/status?action=retry", "POST", undefined, me.id);
          setValue({ ...source, job });
        })}>Retry import</Button>
        <Action href="/knowledge/new" variant="secondary">Add another source</Action>
      </div>
      {error}
    </div>}
    <ReadingBrief key={id} digest={source.digest} me={me} />
    {(!!source.chunks?.length || !!source.passage) &&
      <details className="reading-original" id="original-text">
        <summary>{source.kind === "url" ? "Saved article text" : "Original text"}</summary>
        <div className="original-copy">{source.chunks?.length ? source.chunks.map((chunk) => {
          // Stored offsets count Unicode code points, including non-BMP characters.
          const chars = highlight?.ordinal === chunk.ordinal ? Array.from(chunk.passage) : null;
          return <p id={"passage-" + chunk.ordinal} key={chunk.ordinal}>
            {highlight && chars && highlight.start < highlight.end && highlight.end <= chars.length ? <>
              {chars.slice(0, highlight.start).join("")}
              <mark ref={quotation}>{chars.slice(highlight.start, highlight.end).join("")}</mark>
              {chars.slice(highlight.end).join("")}
            </> : chunk.passage}
          </p>;
        }) : <p id="passage-0">{source.passage}</p>}</div>
      </details>}
  </article>;
}

export function Library({ me }: { me: Me }) {
  const [page, setPage] = useState(0);
  const [searching, setSearching] = useState(false);
  const { value: notes, ...state } = useResource<SavedSource[]>("/sources?offset=" + page * 50, me.id);
  return <>
    <PageHeading title="Library" />
    <LibrarySearch me={me} onQuery={setSearching} />
    {!searching && (!notes ? <Waiting {...state} /> : !notes.length && !page ? <section className="reading-empty">
      <span className="reading-icon"><BookOpen size={26} aria-hidden /></span>
      <h2>Your library is empty</h2>
      <p>Start with an article, text, or PDF.</p>
      <Action href="/knowledge/new">Add source</Action>
    </section> : <section className="reading-card library-list" aria-label="Saved sources">
      {notes.map((note) => <Link className="library-row" key={note.id} href={"/sources/" + note.id}>
        <span className="reading-icon"><FileText size={20} aria-hidden /></span>
        <span><strong>{note.title}</strong><small>{sourceKinds[note.kind]}
          {note.import_status && note.import_status !== "ready" && (" · " + ({
            queued: "Processing", running: "Processing", failed: "Import failed", cancelled: "Import cancelled",
          })[note.import_status])}
        </small></span>
        <ChevronRight size={18} aria-hidden />
      </Link>)}
      {!notes.length && <p>End of your library.</p>}
      {(page > 0 || notes.length === 50) && <div className="reading-actions">
        {page > 0 && <Button variant="secondary" onClick={() => setPage(page - 1)}>Previous sources</Button>}
        {notes.length === 50 && <Button variant="secondary" onClick={() => setPage(page + 1)}>More sources</Button>}
      </div>}
    </section>)}
  </>;
}
