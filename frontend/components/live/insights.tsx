"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowUpRight, Bell, Check, Columns2, RefreshCw } from "lucide-react";
import { Action } from "../common";
import { Button } from "../ui/button";
import { api, date, Me, useAction, useResource, Waiting } from "./client";
import { ComparisonPoints, type Point } from "./comparison-points";
import { PageHeading, SourceLabel } from "./reading";
import { PairedUse, type Pair } from "./paired-use";

type Context = {
  source_id: string;
  title: string;
  kind: SourceLabel["kind"];
  ordinal: number;
  page: number;
  situation: string;
  statement: string;
  label: string | null;
  explanation: string;
};
type Insight = {
  id: string;
  topic: string;
  read_at: string | null;
  updated_at: string;
  contexts: Context[];
  sources: SourceLabel[];
  points: Point[];
  pair: Pair | null;
};
type Inbox = { items: Insight[]; has_more: boolean; page_size: number };

const path = "/reading/insights";
const changed = "recallshift-comparisons-changed";

export function ComparisonBell({ current }: { current: boolean }) {
  const [count, setCount] = useState(0);
  useEffect(() => {
    let request = 0;
    const refresh = () => {
      if (document.hidden) return;
      const sequence = ++request;
      void api<{ unread: number }>(path + "/unread").then(data => {
        if (sequence === request) setCount(data.unread);
      }).catch(() => { /* Retry on focus or the next poll. */ });
    };
    refresh();
    const timer = window.setInterval(refresh, 60_000);
    window.addEventListener(changed, refresh);
    window.addEventListener("focus", refresh);
    return () => {
      ++request;
      window.clearInterval(timer);
      window.removeEventListener(changed, refresh);
      window.removeEventListener("focus", refresh);
    };
  }, [current]);

  return <Link className="live-settings comparison-bell" href="/insights" title="Comparison inbox"
    aria-current={current ? "page" : undefined} aria-label={"Comparison inbox, " + count + " unread"}>
    <Bell size={20} aria-hidden />
    <span className="sr-only" role="status">{count ? count + " unread comparisons" : ""}</span>
    {count > 0 && <span className="comparison-count" aria-hidden>{count > 99 ? "99+" : count}</span>}
  </Link>;
}

function Case({ item, hidden }: { item: Context; hidden: boolean }) {
  const passage = item.kind === "pdf" ? "Page " + item.page : "Passage " + (item.ordinal + 1);
  return <section className="insight-case">
    <h3>{item.title}</h3>
    {!hidden && <>
      {item.situation && <small className="insight-situation">{item.situation}</small>}
      <p className="source-quote">{item.statement}</p>
      {item.label ? <div className="insight-why">
        <strong>{item.label}</strong>
        <p className="source-quote">{item.explanation}</p>
      </div> : <small>No separate reason identified in this excerpt.</small>}
      <Link href={"/sources/" + item.source_id + "#passage-" + item.ordinal}
        target="_blank" rel="noreferrer" className="evidence-link" aria-label={passage + " · " + item.title}>
        {passage} <ArrowUpRight size={14} aria-hidden />
      </Link>
    </>}
  </section>;
}

function Comparison({ item, me, onRead }: { item: Insight; me: Me; onRead: (at: string) => void }) {
  const { busy, run, error } = useAction();
  const [hidden, setHidden] = useState(false);
  const [all, setAll] = useState(false);
  const count = item.sources.length;
  const compared = item.points.length > 0;
  const excerpts = <div className="insight-grid">
    {item.contexts.map(context => <Case key={context.source_id} item={context} hidden={hidden} />)}
  </div>;
  return <article className="reading-card insight" aria-label={item.topic}>
    <header>
      <div>
        <small>{!item.read_at && <strong>New · </strong>}{count} readings · {date(item.updated_at, me)}</small>
        <h2>{item.topic}</h2>
      </div>
      {item.read_at ? <small className="insight-read"><Check size={16} aria-hidden /> Read</small>
        : <button className="text-action" disabled={busy} onClick={() => void run(async () => {
          const result = await api<{ read_at: string }>(path + "/" + item.id + "/read", "POST", undefined, me.id);
          onRead(result.read_at);
          window.dispatchEvent(new Event(changed));
        })}>Mark as read</button>}
    </header>
    {error}
    {item.pair ? <>
      <PairedUse pair={item.pair} inInbox />
      {(item.sources.length > 2 || item.points.length > 1) && <details className="insight-contexts">
        <summary>See all choices across {count} readings</summary>
        <ComparisonPoints points={item.points} sources={item.sources} />
      </details>}
    </> : hidden ? <>
      <p className="insight-prompt">How does each reading use {item.topic}? Which choices do they share?</p>
      {excerpts}
    </> : <>
      {compared ? <ComparisonPoints points={item.points} sources={item.sources} />
        : <p className="insight-prompt">These readings discuss {item.topic}. There’s no clear setting to compare yet.</p>}
      {compared ? <details className="insight-contexts">
        <summary>Uses and reasons in the original wording</summary>
        {excerpts}
      </details> : <div className="insight-grid">
        {(all ? item.contexts : item.contexts.slice(0, 2)).map(context =>
          <Case key={context.source_id} item={context} hidden={false} />)}
      </div>}
    </>}
    {!item.pair && <div className="reading-actions">
      <Button variant="secondary" onClick={() => setHidden(!hidden)}>
        {hidden ? "Check answers" : "Test yourself"}
      </Button>
      {!compared && !hidden && item.contexts.length > 2 && <button className="text-action" aria-expanded={all} onClick={() => setAll(!all)}>
        {all ? "Show fewer" : "Show all " + item.contexts.length + " excerpts"}
      </button>}
    </div>}
  </article>;
}

export function ComparisonInbox({ me }: { me: Me }) {
  const [offset, setOffset] = useState(0);
  const { value, setValue, ...state } = useResource<Inbox>(path + "?offset=" + offset, me.id);
  return <>
    <div className="revision-heading">
      <PageHeading title="Comparison inbox">
        See where your readings differ and what they share. Open any point to check the saved passages. New readings are checked hourly.
      </PageHeading>
      <div className="reading-actions">
        <Button variant="secondary" onClick={() => {
          setOffset(0);
          state.retry();
          window.dispatchEvent(new Event(changed));
        }}><RefreshCw size={16} aria-hidden /> Refresh</Button>
        <Action href="/revision/compare" variant="secondary"><Columns2 size={17} aria-hidden /> Compare designs</Action>
      </div>
    </div>
    {!value ? <Waiting {...state} /> : <>
      {!value.items.length && <section className="reading-empty">
        <span className="reading-icon"><Bell size={24} aria-hidden /></span>
        <h2>No comparisons yet</h2>
        <p>When two readings describe the same concept in different contexts, you’ll see them here.</p>
        <Action href="/knowledge/new">Add source</Action>
      </section>}
      {value.items.map(item => <Comparison key={item.id} me={me} item={item}
        onRead={at => setValue(current => current && ({ ...current, items: current.items.map(row =>
          row.id === item.id ? { ...row, read_at: at } : row) }))} />)}
      {(offset > 0 || value.has_more) && <div className="reading-actions comparison-practice">
        {offset > 0 && <Button variant="secondary" onClick={() => setOffset(offset - value.page_size)}>Newer comparisons</Button>}
        {value.has_more && <Button variant="secondary" onClick={() => setOffset(offset + value.page_size)}>Older comparisons</Button>}
      </div>}
    </>}
  </>;
}
