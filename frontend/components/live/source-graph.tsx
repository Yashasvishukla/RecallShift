"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { ArrowUpRight, ChevronRight, Network, Rows3 } from "lucide-react";
import { Action } from "../common";
import { Button } from "../ui/button";
import { api, Me, useResource, Waiting } from "./client";
import { PageHeading, SourceLabel, sourceKinds } from "./reading";

type Evidence = {
  ordinal: number;
  quote: string;
  context: string;
  detail: string;
  page: number;
  start_offset: number;
  quote_start: number;
  quote_end: number;
};
type Point = { facet: string; differs: boolean; evidence: { focus: Evidence; related: Evidence } };
type Decision = { topic: string; points: Point[] };
type Connection = {
  source: SourceLabel;
  topic: string;
  comparisons: Decision[];
};
type Graph = {

  source: SourceLabel & { passages: number };
  indexing: boolean;
  connections: Connection[];
};
type View = "compare" | "map";
function readingTitle(source: SourceLabel) {
  return source.kind === "url" ? source.title.split(" | ")[0].trim() || source.title : source.title;
}

function ConnectionMap({ data, selected, select }: { data: Graph; selected: string; select: (value: string) => void }) {
  return <figure className="graph-map" aria-label={"Connections for " + data.source.title}>
    <Link href={"/sources/" + data.source.id} className="graph-node graph-root">
      <span>Starting reading</span><strong>{readingTitle(data.source)}</strong>
    </Link>
    <ul>{data.connections.map((edge) => <li key={edge.source.id}>
      <button type="button" className="graph-node" aria-pressed={selected === edge.source.id}
        onClick={() => select(edge.source.id)}>
        <span>{edge.topic} · {edge.comparisons[0].points[0].facet}</span><strong>{readingTitle(edge.source)}</strong>
      </button>
    </li>)}</ul>
  </figure>;
}

function Passage({ excerpt, pdf }: { excerpt: Evidence; pdf: boolean }) {
  // PostgreSQL offsets count Unicode code points, including supplementary characters.
  const characters = Array.from(excerpt.context);
  return <details className="graph-source-context">
    <summary>Passage {excerpt.ordinal + 1}{pdf && " · Page " + excerpt.page}</summary>
    <blockquote>{characters.slice(0, excerpt.quote_start - excerpt.start_offset).join("")}
      <mark>{excerpt.quote}</mark>{characters.slice(excerpt.quote_end - excerpt.start_offset).join("")}</blockquote>
  </details>;
}

function Comparison({ focus, edge }: { focus: SourceLabel; edge: Connection }) {
  const [topic, setTopic] = useState(edge.topic);
  const decisions = edge.comparisons;
  const decision = decisions.find((item) => item.topic === topic) ?? decisions[0];
  return <section className="reading-card graph-evidence" aria-label="Source comparison">
    <h2 aria-live="polite">{decision.topic}</h2>
    <p className="graph-shared-wording">Compare the choices in these two readings. Check the workload and conditions before applying either choice.</p>
    {decisions.length > 1 && <div className="graph-decisions" role="group" aria-label="Comparison topics">
      {decisions.map((item) => <button type="button" key={item.topic} aria-pressed={decision.topic === item.topic}
        onClick={() => setTopic(item.topic)}>{item.topic}</button>)}
    </div>}
    <ul className="graph-points">{decision.points.map((point) => <li key={point.facet}>
      <h3>{point.facet}</h3>
      <p className="graph-aspect">{point.differs ? "Different choices" : "Same choice"}{point.facet === "TTL" && " · Time to live"}</p>
      <div className="graph-evidence-grid">
        {([[focus, point.evidence.focus], [edge.source, point.evidence.related]] as const).map(([source, excerpt]) =>
          <article key={source.id} className="graph-evidence-source">
            <Link className="evidence-link" href={"/sources/" + source.id + "#passage-" + excerpt.ordinal} title={source.title} aria-label={source.title}>
              {readingTitle(source)} <ArrowUpRight size={14} aria-hidden />
            </Link>
            <p className="graph-decision-point source-quote">{excerpt.quote}</p>
            <Passage excerpt={excerpt} pdf={source.kind === "pdf"} />
          </article>)}
      </div>
    </li>)}</ul>
    <Link className="evidence-link" href={"/graph?source=" + edge.source.id}>Explore this connected reading <ArrowUpRight size={14} aria-hidden /></Link>
  </section>;
}

function Connections({ data, view, setView, refresh }: {
  data: Graph; view: View; setView: (value: View) => void; refresh: () => void;
}) {
  const [selected, select] = useState(data.connections[0]?.source.id ?? "");
  const comparison = useRef<HTMLDivElement>(null);
  const active = data.connections.find((edge) => edge.source.id === selected) ?? data.connections[0];
  function chooseConnection(id: string) {
    select(id);
    if (view === "map" || window.matchMedia("(max-width: 56rem)").matches) {
      window.requestAnimationFrame(() => comparison.current?.scrollIntoView({ block: "start" }));
    }
  }
  if (!active) return <section className="reading-empty graph-empty">
    <span className="reading-icon"><Network size={27} aria-hidden /></span>
    <h2>{data.source.passages === 0 ? "No readable text yet" : data.indexing ? "Checking saved passages" : "No supported comparison yet"}</h2>
    <p>{data.source.passages === 0 ? "Connections appear once the source has readable text." : data.indexing
      ? "Your earlier readings are being checked for design choices."
      : "A comparison appears when two readings describe different choices for the same design question."}</p>
    <div className="reading-actions">
      {data.indexing || data.source.passages === 0 ? <Button onClick={refresh}>Refresh graph</Button>
        : <Action href="/knowledge/new">Add source</Action>}
      <Action href={"/sources/" + data.source.id} variant="secondary">Open digest</Action>
    </div>
  </section>;
  return <>
    <div className="graph-controls">
      <strong>{data.connections.length} {data.connections.length === 1 ? "connection" : "connections"}</strong>
      {data.indexing && <Button variant="quiet" onClick={refresh}>Refresh graph</Button>}
      <div className="graph-view-toggle" role="group" aria-label="Graph view">
        <button type="button" onClick={() => setView("compare")} aria-pressed={view === "compare"}><Rows3 size={16} aria-hidden /> Compare</button>
        <button type="button" onClick={() => setView("map")} aria-pressed={view === "map"}><Network size={16} aria-hidden /> Map</button>
      </div>
    </div>
    <div className={"graph-result" + (view === "compare" && data.connections.length > 1 ? " graph-compare-layout" : "")}>
      {view === "map" ? <ConnectionMap data={data} selected={active.source.id} select={chooseConnection} />
        : data.connections.length > 1 && <section className="reading-card graph-related" aria-label="Related sources">
          <h2>Related sources</h2>
          <ul>{data.connections.map((edge) => <li key={edge.source.id}>
            <button type="button" aria-pressed={active.source.id === edge.source.id} onClick={() => chooseConnection(edge.source.id)}
              aria-label={edge.source.title + " · " + edge.topic}>
              <span><small>{edge.topic} · {edge.comparisons[0].points[0].facet}</small><strong>{readingTitle(edge.source)}</strong></span>
              <ChevronRight size={16} aria-hidden />
            </button>
          </li>)}</ul>
        </section>}
      <div className="graph-comparison" ref={comparison}>
        <Comparison focus={data.source} edge={active} key={active.source.id} />
      </div>
    </div>
  </>;
}

type TopicExcerpt = { ordinal: number; before: string; match: string; after: string };
type TopicResults = {
  source: SourceLabel;
  connections: { source: SourceLabel; topic: string; evidence: { focus: TopicExcerpt; related: TopicExcerpt } }[];
};

function SharedTopics({ me, id }: { me: Me; id: string }) {
  const { value, ...state } = useResource<TopicResults>("/sources/" + id + "/graph/topics", me.id);
  if (!value) return <Waiting {...state} />;
  if (!value.connections.length) return <p role="status">No shared topic with supporting passages found.</p>;
  return <div className="graph-topics">
    <p>These readings discuss a common subject. The passages may describe different settings or disagree.</p>
    {value.connections.map(({ source, topic, evidence }) => <section key={source.id}>
      <h3>{topic}</h3>
      <div className="graph-evidence-grid">
        {([[value.source, evidence.focus], [source, evidence.related]] as const).map(([reading, quote]) =>
          <article className="graph-evidence-source" key={reading.id}>
            <Link className="evidence-link" href={"/sources/" + reading.id + "#passage-" + quote.ordinal}>
              {reading.title} · Passage {quote.ordinal + 1} <ArrowUpRight size={14} aria-hidden />
            </Link>
            <blockquote className="source-quote">{quote.before}<mark>{quote.match}</mark>{quote.after}</blockquote>
          </article>)}
      </div>
    </section>)}
  </div>;
}

function FocusGraph({ me, id, view, setView }: { me: Me; id: string; view: View; setView: (value: View) => void }) {
  const [value, setValue] = useState<Graph | null>(null);
  const [topics, setTopics] = useState(false);
  const [error, setError] = useState("");
  const [request, setRequest] = useState(0);
  const retry = () => setRequest((n) => n + 1);
  useEffect(() => {
    let active = true;
    let timer: number;
    setError("");
    async function load() {
      try {
        const graph = await api<Graph>("/sources/" + id + "/graph", "GET", undefined, me.id);
        if (!active) return;
        setValue(graph);
        if (graph.indexing) {
          timer = window.setTimeout(load, 5000);
        }
      } catch (e) {
        if (active) setError(e instanceof Error ? e.message : "Could not load the comparison.");
      }
    }
    void load();
    return () => { active = false; window.clearTimeout(timer); };
  }, [id, me.id, request]);
  if (error) return <Waiting error={error} retry={retry} />;
  if (!value || value.source.id !== id) {
    return <p role="status">Checking saved passages…</p>;
  }
  return <>
    <Connections data={value} view={view} setView={setView} refresh={retry} />
    {value.source.passages > 0 && <section className="reading-card graph-discovery">
      <Button variant="secondary" aria-expanded={topics} onClick={() => setTopics(!topics)}>
        {topics ? "Hide shared topics" : "Find shared topics"}
      </Button>
      {topics && <SharedTopics me={me} id={id} />}
    </section>}
  </>;
}

export function SourceGraph({ me, focus }: { me: Me; focus?: string }) {
  const router = useRouter();
  const [offset, page] = useState(0);
  const [view, setView] = useState<View>("compare");
  const { value: sources, ...state } = useResource<SourceLabel[]>("/sources?offset=" + offset, me.id);
  const id = focus ?? sources?.[0]?.id;
  return <>
    <PageHeading title="Knowledge graph" />
    {!sources ? <Waiting {...state} /> : (sources.length > 0 || offset > 0) && <div className="graph-toolbar">
      <label htmlFor="graph-source">Starting reading</label>
      <select id="graph-source" value={id ?? ""} onChange={(event) => router.push("/graph?source=" + event.target.value)}>
        {!sources.some((source) => source.id === id) && <option value={id}>Current focus</option>}
        {sources.map((source) => <option value={source.id} key={source.id}>{source.title} · {sourceKinds[source.kind]}</option>)}
      </select>
      {offset > 0 && <Button variant="quiet" onClick={() => page(offset - 50)}>Previous sources</Button>}
      {sources.length === 50 && <Button variant="quiet" onClick={() => page(offset + 50)}>More sources</Button>}
      {id && <Action href={"/revision/compare?source=" + id} variant="secondary">Compare designs</Action>}
    </div>}
    {id ? <FocusGraph me={me} id={id} key={id} view={view} setView={setView} /> : sources && <section className="reading-empty">
      <span className="reading-icon"><Network size={26} aria-hidden /></span>
      <h2>Add sources to build your graph</h2>
      <Action href="/knowledge/new">Add source</Action>
    </section>}
  </>;
}
