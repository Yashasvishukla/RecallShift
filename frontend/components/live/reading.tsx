"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowLeft, ArrowUpRight, BookOpen, CalendarDays, Check, ChevronRight, Sparkles } from "lucide-react";
import { Action } from "../common";
import { Button } from "../ui/button";
import { api, calendarHref, date, Me, SourceKind, useAction, useResource, Waiting } from "./client";

export const sourceKinds: Record<SourceKind, string> = {
  url: "Article", note: "Note", text: "Text", pdf: "PDF",
};

export type SourceLabel = { id: string; title: string; kind: SourceKind };
type Brief = { takeaway: string; sections: { heading: string; paragraphs: string[]; bullets: string[] }[] };
type ReviewState = { count: number; due_at: string | null; reviewed_at: string | null; version: number | null };
export type Digest = SourceLabel & {
  brief: Brief | null;
  revision: (Brief & { model: string }) | null;
  can_format: boolean;
  format_message: string | null;
  review: ReviewState;
};
type Queue = { items: SourceLabel[]; due_count: number; source_count: number; next_due: string | null };

export function PageHeading({ title, children, id }: { title: string; children?: React.ReactNode; id?: string }) {
  return <header className="reading-heading">
    <h1 id={id} tabIndex={id ? -1 : undefined}>{title}</h1>{children && <p>{children}</p>}
  </header>;
}

function Inline({ text }: { text: string }) {
  return text.split(/(\*\*[^*\n]+\*\*|`[^`\n]+`)/g).map((piece, i) => piece.startsWith("**") && piece.endsWith("**")
    ? <strong key={i}>{piece.slice(2, -2)}</strong>
    : piece.startsWith("`") && piece.endsWith("`") ? <code key={i}>{piece.slice(1, -1)}</code> : piece);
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
  const issue = revision || notes ? null : status.error || digest.format_message;
  return <>
    <div className="reading-document">
      <section className="reading-takeaway">
        <h2>In brief</h2><p><Inline text={brief.takeaway} /></p>
      </section>
      {brief.sections.map(({ heading, paragraphs, bullets }, i) => <section key={i} className="reading-section">
        <h2><Inline text={heading} /></h2>
        {paragraphs.map((text, index) => <p key={index}><Inline text={text} /></p>)}
        {bullets.length > 0 && <ul>{bullets.map((text, index) => <li key={index}><Inline text={text} /></li>)}</ul>}
      </section>)}
    </div>
    {status.loading && !revision && !notes && <p className="reading-status" role="status"><Sparkles size={16} aria-hidden /> Formatting with {me.formatter_provider === "groq" ? "Groq" : "xAI"}…</p>}
    {issue && <div className="reading-status" role="status">{issue}
      <Link href="/settings#formatter">Formatting settings</Link>
      {status.error && <button className="text-action" onClick={() => retry((value) => value + 1)}>Retry</button>}
    </div>}
  </>;
}

export function ReadSource({ me, id, inQueue = false, onRead }: {
  me: Me; id: string; inQueue?: boolean; onRead?: () => Promise<void>;
}) {
  const { value: digest, setValue, ...state } = useResource<Digest>("/sources/" + id + "/digest", me.id);
  const { busy, run, error } = useAction();
  if (!digest || digest.id !== id) return <Waiting {...state} />;
  const alreadyReviewed = digest.review.count > 0 && digest.review.due_at && Date.parse(digest.review.due_at) > Date.now();
  return <article className="reading-article">
    {!inQueue && <Link className="reading-back" href="/revision"><ArrowLeft size={16} aria-hidden /> Revision</Link>}
    {inQueue ? <header className="reading-article-head"><p>{sourceKinds[digest.kind]}</p><h2>{digest.title}</h2></header>
      : <PageHeading title={digest.title}>Revision notes</PageHeading>}
    {digest.brief ? <ReadingBrief key={id} me={me} digest={digest} />
      : <p>This source is still being processed.</p>}
    {digest.brief && <footer className="reading-review-footer">
      {alreadyReviewed ? <p role="status"><Check size={18} aria-hidden /> Next review {date(digest.review.due_at!, me)}</p>
        : <Button disabled={busy} onClick={() => void run(async () => {
          const review = await api<ReviewState>("/sources/" + id + "/reading-review", "POST", digest.review.version ? { version: digest.review.version } : undefined, me.id);
          setValue({ ...digest, review });
          await onRead?.();
        })}><Check size={17} aria-hidden />{busy ? "Saving…" : "Mark reviewed"}</Button>}
      <Link href={digest.review.due_at ? calendarHref(digest.review.due_at, me) : "/calendar"}>Calendar <CalendarDays size={15} aria-hidden /></Link>
      <Link href={"/sources/" + id}>Open digest <ArrowUpRight size={14} aria-hidden /></Link>
      {error}
    </footer>}
  </article>;
}

export function ReadingQueue({ me }: { me: Me }) {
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
      <PageHeading title="Revision" id="reading-queue-heading">
        {queue?.due_count ? queue.due_count + (queue.due_count === 1 ? " source to review" : " sources to review") : undefined}
      </PageHeading>
      <Action href="/calendar" variant="secondary"><CalendarDays size={17} aria-hidden /> Open calendar</Action>
    </div>
    <div className="sr-only" role="status">{announcement}</div>
    {!queue ? <Waiting {...state} /> : active ? <div className="reading-queue-layout">
      <div className="reading-queue-content">
        <ReadSource me={me} id={active.id} key={active.id} inQueue onRead={async () => {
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
      <p>{queue.next_due ? "Next review " + date(queue.next_due, me) : "Save an article to start your reading queue."}</p>
      <Action href={queue.next_due ? calendarHref(queue.next_due, me) : queue.source_count ? "/calendar" : "/knowledge/new"}>{queue.source_count ? "View calendar" : "Add source"}</Action>
    </section>}
  </>;
}
