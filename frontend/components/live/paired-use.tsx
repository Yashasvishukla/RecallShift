"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowUpRight, Columns2 } from "lucide-react";
import { Button } from "../ui/button";
import { Me, useResource, Waiting } from "./client";
import type { SourceLabel } from "./reading";

type Evidence = {
  value: string;
  quote: string;
  ordinal: number;
  page: number;
  start_pos: number;
  end_pos: number;
};
type Side = Evidence & {
  source: SourceLabel;
  situation: string;
  statement: string;
  explanation: string;
  label: "Purpose" | "Result" | "Stated reason" | null;
};
export type Pair = { topic: string; facet: string; sides: [Side, Side]; details: { facet: string; sides: [Evidence, Evidence] }[] };
type Response = { pair: Pair | null; indexing: boolean };

function passageHref(source: SourceLabel, evidence: Evidence) {
  return "/sources/" + source.id + "?highlight=" + [evidence.ordinal, evidence.start_pos, evidence.end_pos].join("-") + "#passage-" + evidence.ordinal;
}

function Usage({ side, index, hidden }: { side: Side; index: number; hidden: boolean }) {
  const { source, situation, statement, explanation, label, ordinal } = side;
  const location = source.kind === "pdf" ? "Page " + side.page : "Passage " + (ordinal + 1);
  const inlinePurpose = label === "Purpose" && /^(to|for)\b/i.test(explanation);
  return <section className="pair-side">
    <h3><span>{index === 0 ? "A" : "B"}</span>{source.title}</h3>
    {!hidden && <>
      <strong className="pair-value">{side.value}</strong>
      <p className="source-quote">{situation && <><b>{situation}</b>{" "}</>}{statement}
        {inlinePurpose && <>{" "}{explanation}</>}
      </p>
      {label && !inlinePurpose &&
        <p className="pair-reason"><small>{label}</small>{" "}<span className="source-quote">{explanation}</span></p>}
      <Link className="evidence-link" target="_blank" rel="noreferrer" prefetch={false}
        href={passageHref(source, side)} aria-label={location + " · " + source.title}>
        {location} <ArrowUpRight size={14} aria-hidden />
      </Link>
    </>}
  </section>;
}

export function PairedUse({ pair, inInbox = false }: { pair: Pair; inInbox?: boolean }) {
  const [hidden, setHidden] = useState(false);
  const facet = pair.facet === "TTL" ? "Time to live" : pair.facet;
  return <section className="paired-use" aria-label={"Two readings on " + pair.topic}>
    <header>
      <div>
        <small><Columns2 size={15} aria-hidden /> {inInbox ? facet : "Across your readings"}</small>
        {!inInbox && <h2>{pair.topic} <span>· {facet}</span></h2>}
      </div>
      <Button variant="secondary" onClick={() => setHidden(!hidden)}>
        {hidden ? "Check answers" : "Test yourself"}
      </Button>
    </header>
    {hidden && <p role="status">What does each reading say about {pair.topic}? Recall what changes and why.</p>}
    <div className="pair-grid">{pair.sides.map((side, index) =>
      <Usage key={side.source.id} side={side} index={index} hidden={hidden} />)}</div>
    {!hidden && pair.details.map(detail => <details className="pair-detail" key={detail.facet}>
      <summary>{detail.facet === "TTL" ? "Time to live" : detail.facet}
        <span>A · {detail.sides[0].value}</span><span>B · {detail.sides[1].value}</span>
      </summary>
      <div className="pair-grid">{detail.sides.map((side, index) => {
        const source = pair.sides[index].source;
        return <div key={source.id}>
          <Link href={passageHref(source, side)} className="evidence-link" prefetch={false}
            target="_blank" rel="noreferrer">{source.title} <ArrowUpRight size={14} aria-hidden /></Link>
          <p className="source-quote">{side.quote}</p>
        </div>;
      })}</div>
    </details>)}
  </section>;
}

export function AutomaticComparison({ me, focus, inline = false }: { me: Me; focus?: string; inline?: boolean }) {
  const { value, error, retry } = useResource<Response>(
    "/reading/comparison/pair" + (focus ? "?source=" + encodeURIComponent(focus) : ""), me.id);
  useEffect(() => {
    if (!value?.indexing || value.pair) return;
    const timer = window.setTimeout(retry, 5000);
    return () => window.clearTimeout(timer);
  }, [value, retry]);
  if (!value && !error && inline) return null;
  if (!value) return <Waiting error={error} retry={retry} />;
  if (!value.pair && inline && !value.indexing) return null;
  return <aside className={inline ? "reading-contrast" : "reading-card"}>
    {value.pair ? <PairedUse pair={value.pair} />
      : value.indexing ? <p role="status">Checking earlier readings for a supported difference…</p>
      : <>
        <h2>No clear contrast yet</h2>
        <p>Two readings need to state different uses or settings for the same technology. A shared mention alone isn’t enough.</p>
        <Link className="evidence-link" href="/knowledge/new">Add a reading <ArrowUpRight size={14} aria-hidden /></Link>
      </>}
  </aside>;
}
