"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowLeft, ArrowUpRight, BookOpen, CalendarDays, Check, ChevronRight, RotateCcw, Sparkles } from "lucide-react";
import { Action } from "../common";
import { Button } from "../ui/button";
import { api, calendarHref, date, Me, SourceKind, useAction, useResource, Waiting } from "./client";
import { AutomaticComparison } from "./paired-use";

export const sourceKinds: Record<SourceKind, string> = {
  url: "Article", note: "Note", text: "Text", pdf: "PDF",
};

export type SourceLabel = { id: string; title: string; kind: SourceKind };
type Citation = { quote: string; ordinal: number | null };
type Brief = { full_text?: boolean; takeaway: string; evidence: Citation[]; sections: { heading: string; paragraphs: string[]; bullets: string[] }[] };
type ReviewState = { count: number; due_at: string | null; reviewed_at: string | null; version: number | null };
export type Digest = SourceLabel & {
  brief: Brief | null;
  revision: (Brief & { model: string }) | null;
  can_format: boolean;
  format_message: string | null;
  review: ReviewState;
  questions: { cue: string; question: string; answer: string }[];
  additional?: Citation[];
  details?: Citation[];
  context_passages?: number[];
  passage_count?: number;
};
type Queue = { items: SourceLabel[]; due_count: number; source_count: number; next_due: string | null };

export function PageHeading({ title, children, id }: { title: string; children?: React.ReactNode; id?: string }) {
  return <header className="reading-heading">
    <h1 id={id} tabIndex={id ? -1 : undefined}>{title}</h1>{children && <p>{children}</p>}
  </header>;
}

function Excerpt({ brief, id, text }: { brief: Pick<Brief, "evidence">; id: string; text: string }) {
  const citation = brief.evidence.find((entry) => entry.quote === text);
  const ordinal = citation?.ordinal;
  return <><span className="source-quote">{text}</span>{citation && <>{" "}
    <Link className="evidence-link" target="_blank" rel="noreferrer"
      href={"/sources/" + id + "#passage-" + (ordinal ?? 0)}>
      {ordinal == null ? "View source" : "View passage " + (ordinal + 1)} <ArrowUpRight size={13} aria-hidden />
    </Link>
  </>}</>;
}

function FurtherPoints({ items, id, limits = false }: { items: Citation[]; id: string; limits?: boolean }) {
  const [open, setOpen] = useState(false);
  const [count, setCount] = useState(8);
  if (!items.length) return null;
  return <details className="reading-section" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>{limits ? "Limits and exceptions" : "Further details in source order"} · {items.length} more {items.length === 1 ? "point" : "points"}</summary>
    {open && <>
      <ul>{items.slice(0, count).map(item => <li key={item.quote}>
        <Excerpt id={id} brief={{ evidence: [item] }} text={item.quote} />
      </li>)}</ul>
      {count < items.length && <button type="button" className="text-action" onClick={() => setCount(count + 8)}>
        Show {Math.min(8, items.length - count)} more ({items.length - count} remaining)
      </button>}
    </>}
  </details>;
}

export function ReadingBrief({ me, digest }: { me: Me; digest: Digest }) {
  const [notes, setNotes] = useState(digest.revision);
  const [status, setStatus] = useState({ loading: false, error: "" });
  const [request, retry] = useState(0);
  const { id, can_format: canFormat, revision } = digest;
  useEffect(() => {
    if (!canFormat || revision) return;
    let current = true;
    setStatus({ loading: true, error: "" });
    const timer = window.setTimeout(() => {
      void api<NonNullable<Digest["revision"]>>("/sources/" + id + "/digest/format", "POST", undefined, me.id)
        .then((value) => { if (current) { setNotes(value); setStatus({ loading: false, error: "" }); } })
        .catch((error: Error) => { if (current) setStatus({ loading: false, error: error.message }); });
    }, 0);
    return () => { current = false; window.clearTimeout(timer); };
  }, [canFormat, id, me.id, request, revision]);

  const brief = revision ?? notes ?? digest.brief;
  if (!brief) return null;
  if (brief.full_text) return <section className="reading-card">
    <h2>Saved text</h2>
    <p>This reading needs the full context. Review it in order below.</p>
    <div className="original-copy">{brief.evidence.map((item) => <span key={item.ordinal}>{item.quote}</span>)}</div>
  </section>;
  const issue = revision || notes ? null : status.error || digest.format_message;
  const selected = new Set(brief.evidence.map(e => e.quote));
  const additional = digest.additional?.filter(item => !selected.has(item.quote)) ?? [];
  const details = digest.details?.filter(item => !selected.has(item.quote)) ?? [];
  const passages = new Set([...brief.evidence, ...additional, ...details].map(e => e.ordinal));
  return <>
    <div className="reading-document">
      <section className="reading-takeaway">
        <h2>In brief</h2><p><Excerpt id={id} brief={brief} text={brief.takeaway} /></p>
      </section>
      <AutomaticComparison key={id} me={me} focus={id} inline />
      {brief.sections.map(({ heading, paragraphs, bullets: list }, i) => {
        const bullets = [...paragraphs, ...list];
        return <section key={i} className="reading-section">
        <h2>{heading}</h2>
        {bullets.length > 0 && <ul>{bullets.slice(0, 3).map((text, index) => <li key={index}>
          <Excerpt id={id} brief={brief} text={text} />
        </li>)}</ul>}
        {bullets.length > 3 && <details className="reading-more">
          <summary>{bullets.length - 3} more {bullets.length === 4 ? "point" : "points"} in this section</summary>
          <ul>{bullets.slice(3).map((text, index) => <li key={index}>
            <Excerpt id={id} brief={brief} text={text} />
          </li>)}</ul>
        </details>}
      </section>})}
      <FurtherPoints id={id} items={additional} limits />
      <FurtherPoints id={id} items={details} />
      {!!digest.context_passages?.length && <section className="reading-section">
        <h2>Read in context</h2>
        <p>These passages include long statements, fragments or other text that needs its surrounding context.</p>
        <div className="reading-actions">{digest.context_passages.map(n =>
          <Link className="evidence-link" key={n} href={"/sources/" + id + "#passage-" + n} target="_blank" rel="noreferrer">
            View passage {n + 1} <ArrowUpRight size={13} aria-hidden />
          </Link>)}</div>
      </section>}
      {!!digest.passage_count && digest.passage_count > 1 && <p className="reading-section reading-coverage">
        These notes quote {passages.size} of {digest.passage_count} saved passages, including expandable points.{" "}
        <Link className="evidence-link" href={"/sources/" + id + "#passage-0"} target="_blank" rel="noreferrer">
          Read the full text <ArrowUpRight size={13} aria-hidden />
        </Link>
      </p>}
    </div>
    {status.loading && !revision && !notes && <p className="reading-status" role="status"><Sparkles size={16} aria-hidden /> Formatting with {me.formatter_name}…</p>}
    {issue && <div className="reading-status" role="status">{issue}
      <Link href="/settings#formatter">Formatting settings</Link>
      {status.error && <button className="text-action" onClick={() => retry((value) => value + 1)}>Retry</button>}
    </div>}
  </>;
}

function QueuedReading({ me, id, onRead }: {
  me: Me; id: string; onRead: () => Promise<void>;
}) {
  const { value: digest, setValue, ...state } = useResource<Digest>("/sources/" + id + "/digest", me.id);
  if (!digest || digest.id !== id) return <Waiting {...state} />;
  return <ReadingReview key={id} digest={digest} me={me} inQueue onSave={async (review) => {
    setValue({ ...digest, review });
    await onRead();
  }} />;
}

function ActiveRecall({ digest, onNotes }: { digest: Digest; onNotes: () => void }) {
  const [round, setRound] = useState(digest.questions);
  const [index, setIndex] = useState(0);
  const [draft, setDraft] = useState("");
  const [revealed, reveal] = useState(false);
  const [missed, setMissed] = useState<number[]>([]);
  const question = round[index];
  const last = index + 1 === round.length;
  const repeat = missed.includes(index);

  function advance() {
    if (last) {
      setRound(missed.map(i => round[i]));
      setMissed([]);
      setIndex(0);
    } else {
      setIndex(index + 1);
    }
    setDraft("");
    reveal(false);
  }

  return <section className="reading-card reading-recall" aria-label="Active Recall">
    <div className="recall-header">
      <strong>Active Recall</strong>
      <small>{index + 1} of {round.length}</small>
    </div>
    <progress value={index + 1} max={round.length} aria-label="Current question" />
    <div aria-live="polite" aria-atomic="true">
      {question.cue && <p className="recall-cue">{question.cue}</p>}
      <h2>{question.question}</h2>
      {revealed && digest.brief && <>
        {draft.trim() && <div className="recall-response"><small>Your answer</small><p>{draft}</p></div>}
        <div className="recall-evidence">
          <small>From the source</small>
          <p><Excerpt id={digest.id} brief={digest.brief} text={question.answer} /></p>
        </div>
      </>}
    </div>
    {!revealed ? <label className="recall-draft">Answer from memory
      <textarea rows={2} maxLength={2000} autoComplete="off" value={draft}
        onChange={e => setDraft(e.target.value)} placeholder="Say it in your own words or jot it down here." />
      <small>Optional. Your answer stays on this screen.</small>
    </label> : <label className="check recall-repeat">
      <input type="checkbox" checked={repeat} onChange={() =>
        setMissed(repeat ? missed.filter(i => i !== index) : [...missed, index])} />
      Ask me again at the end
    </label>}
    <div className="reading-actions">
      {!revealed ? <Button onClick={() => reveal(true)}>Show answer</Button>
        : !last ? <Button onClick={advance}>Next question <ChevronRight size={16} aria-hidden /></Button>
        : missed.length > 0 && <Button onClick={advance}><RotateCcw size={16} aria-hidden /> Retry selected ({missed.length})</Button>}
      <Button variant={revealed && last && !missed.length ? "default" : "secondary"} onClick={onNotes}>
        Read notes
      </Button>
    </div>
  </section>;
}

export function ReadingReview({ digest, me, inQueue = false, onSave }: {
  digest: Digest; me: Me; inQueue?: boolean; onSave: (review: ReviewState) => Promise<void>;
}) {
  const { busy, run, error } = useAction();
  const { id } = digest;
  const [showNotes, setShowNotes] = useState(!digest.questions.length);
  const alreadyReviewed = digest.review.count > 0 && digest.review.due_at && Date.parse(digest.review.due_at) > Date.now();
  function finish(tomorrow: boolean) {
    void run(async () => {
      const review = await api<ReviewState>("/sources/" + id + "/reading-review", "POST",
        { version: digest.review.version, revisit_tomorrow: tomorrow }, me.id);
      await onSave(review);
    });
  }
  return <article className="reading-article">
    {!inQueue && <Link className="reading-back" href="/revision"><ArrowLeft size={16} aria-hidden /> Revision</Link>}
    {inQueue ? <header className="reading-article-head"><p>{sourceKinds[digest.kind]}</p><h2>{digest.title}</h2></header>
      : <PageHeading title={digest.title} />}
    {!digest.brief ? <p>This source is still being processed.</p>
      : showNotes ? <ReadingBrief me={me} digest={digest} />
      : <ActiveRecall digest={digest} onNotes={() => setShowNotes(true)} />}
    {showNotes && digest.brief && <footer className="reading-review-footer">
      {alreadyReviewed ? <p role="status"><Check size={18} aria-hidden /> Next review {date(digest.review.due_at!, me)}</p>
        : <>
          <Button disabled={busy} onClick={() => finish(false)}>Mark reviewed</Button>
          <Button variant="secondary" disabled={busy} onClick={() => finish(true)}>Review again tomorrow</Button>
        </>}
      <Link href={digest.review.due_at ? calendarHref(digest.review.due_at, me) : "/calendar"}>Calendar <CalendarDays size={15} aria-hidden /></Link>
      <Link href={"/sources/" + id}>Open digest <ArrowUpRight size={14} aria-hidden /></Link>
      <Link href={"/graph?source=" + id}>Explore connections <ArrowUpRight size={14} aria-hidden /></Link>
      {error}
    </footer>}
  </article>;
}

export function ReadingQueue({ me, dashboard = false }: { me: Me; dashboard?: boolean }) {
  const { value: queue, setValue, ...state } = useResource<Queue>("/reading/queue", me.id);
  const [selection, select] = useState<string | null>(null);
  const [announcement, announce] = useState("");
  const { retry } = state;
  const nextDue = queue?.next_due;
  useEffect(() => {
    const refresh = () => retry();
    const due = nextDue && Date.parse(nextDue) - Date.now();
    const timer = due ? window.setTimeout(refresh, Math.min(2_147_483_647, Math.max(1000, due))) : null;
    if (!nextDue) return;
    window.addEventListener("focus", refresh);
    return () => {
      if (timer !== null) window.clearTimeout(timer);
      window.removeEventListener("focus", refresh);
    };
  }, [nextDue, retry]);
  const active = queue?.items.find((item) => item.id === selection) ?? queue?.items[0];
  function returnToHeading() {
    document.getElementById("reading-queue-heading")?.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }
  return <>
    <div className="revision-heading">
      <PageHeading title={dashboard ? "Today" : "Revision"} id="reading-queue-heading">
        {queue?.due_count ? queue.due_count + (queue.due_count === 1 ? " source to review" : " sources to review") : undefined}
      </PageHeading>
      <div className="reading-actions">
        <Action href="/calendar" variant="secondary"><CalendarDays size={17} aria-hidden /> Open calendar</Action>
      </div>
    </div>
    {dashboard && queue && <section className="today-overview" aria-label="Today’s review">
      <div className="today-hero">
        <p>{active ? "Ready to review" : queue.source_count ? "All caught up" : "Your reading workspace"}</p>
        <h2>{active ? active.title : queue.source_count ? "Make time for what matters." : "Make knowledge stay."}</h2>
        <div className="today-actions">
          {active ? <a className="button primary" href="#today-reading">Continue revision <ChevronRight size={16} aria-hidden /></a>
            : <Action href={queue.source_count ? "/knowledge" : "/knowledge/new"}>{queue.source_count ? "Browse library" : "Add your first source"}</Action>}
          <Action href="/calendar" variant="secondary">View schedule</Action>
        </div>
      </div>
      <dl className="today-stats reading-card">
        <div><dt>Due for review</dt><dd>{queue.due_count}</dd></div>
        <div><dt>Saved sources</dt><dd>{queue.source_count}</dd></div>
        <div><dt>Next review</dt><dd>{queue.next_due ? date(queue.next_due, me) : "Not scheduled"}</dd></div>
      </dl>
    </section>}
    <div className="sr-only" role="status">{announcement}</div>
    {!queue ? <Waiting {...state} /> : active ? <div className="reading-queue-layout">
      <div className="reading-queue-content" id="today-reading">
        <QueuedReading me={me} id={active.id} key={active.id} onRead={async () => {
          announce(active.title + " marked reviewed.");
          try {
            setValue(await api<Queue>("/reading/queue", "GET", undefined, me.id));
          } catch {
            setValue({ ...queue, due_count: queue.due_count - 1, items: queue.items.filter((item) => item.id !== active.id) });
          }
          select(null);
          returnToHeading();
        }} />
      </div>
      <aside className="reading-card reading-queue-list">
        <h2>Up next</h2>
        <ul>{queue.items.map((item) => <li key={item.id}>
          <button aria-current={item.id === active.id ? "true" : undefined} onClick={() => {
            select(item.id);
            returnToHeading();
          }}>
            <BookOpen size={17} aria-hidden /><span>{item.title}</span><ChevronRight size={15} aria-hidden />
          </button>
        </li>)}</ul>
        {queue.due_count > queue.items.length && <small>{queue.due_count - queue.items.length} more due</small>}
      </aside>
    </div> : <section className="reading-empty">
      <span className="reading-icon"><BookOpen size={26} aria-hidden /></span>
      <h2>{queue.source_count ? "You’re caught up" : "Add your first source"}</h2>
      <p>{queue.next_due ? "Next review " + date(queue.next_due, me) : "Save an article to start Active Recall."}</p>
      {queue.source_count > 0 && <Link href="/knowledge">Practice a reading from your library</Link>}
      <Action href={queue.next_due ? calendarHref(queue.next_due, me) : queue.source_count ? "/calendar" : "/knowledge/new"}>{queue.source_count ? "View calendar" : "Add source"}</Action>
    </section>}
  </>;
}
