"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { ArrowRight, ArrowUpRight, BookOpen, ChevronRight, Columns3, GitCompareArrows, Network, ScanLine } from "lucide-react";
import { Action } from "../common";
import { Button } from "../ui/button";
import { api, Me, useResource, Waiting } from "./client";
import { SourceLabel, sourceKinds } from "./reading";

type Span = { quote: string; quote_start: number; quote_end: number };
type Evidence = Span & {
  ordinal: number;
  choice: string;
  context: string;
  page: number;
  start_offset: number;
  situation: string;
  statement: string;
  explanation: string;
  label: string | null;
  limit: Span | null;
};
type Point = { facet: string; differs: boolean; evidence: { focus: Evidence; related: Evidence } };
type Decision = { topic: string; points: Point[] };
type Connection = { source: SourceLabel; topic: string; comparisons: Decision[] };
type Graph = { source: SourceLabel & { passages: number }; indexing: boolean; connections: Connection[] };
type View = "compare" | "map";

const questions: Record<string, string> = {
  Role: "What job does it do in each system?",
  Workload: "What workload does it serve?",
  "Delivery method": "How do clients receive updates?",
  "Storage structure": "How does each system organize its data?",
  "Access pattern": "How does each system read its data?",
  TTL: "How long does each system keep its data?",
  Routing: "How does each system decide who receives a message?",
  "Topic layout": "How are events split across topics?",
  "Partition key": "Which records are grouped into a partition?",
  "Worker batching": "How do workers group the records they process?",
  "Replication factor": "How many replicas does each system configure?",
};

const prompts: Record<string, string> = {
  Role: "Which job does your system need the technology to perform? Check the workload and reason in each case.",
  "Delivery method": "Do clients need to send updates on the same connection, or only receive them?",
  "Storage structure": "What does your application read most often? Check the read pattern and retention alongside the structure.",
  "Access pattern": "Does your application look up a single record, or read a range of records together?",
  TTL: "How much stale data can your application tolerate? Check what each lifetime applies to.",
  Routing: "Who needs each message? Identify whether the audience is one client, a group, or everyone.",
  "Topic layout": "What should share a topic, and what needs to be isolated?",
  "Partition key": "Which events need to be processed in order, and how evenly will the key distribute traffic?",
  "Worker batching": "How long can a record wait while the worker accumulates a batch?",
};

function facetLabel(facet: string) {
  return facet === "TTL" ? "Time to live" : facet;
}

function readingTitle(source: SourceLabel) {
  return source.kind === "url" ? source.title.split(" | ")[0].trim() || source.title : source.title;
}

function mainPoint(decision: Decision) {
  return decision.points.find(point => point.differs) ?? decision.points[0];
}

function evidenceHref(source: SourceLabel, excerpt: Evidence, span: Span = excerpt) {
  const positions = [excerpt.ordinal, span.quote_start - excerpt.start_offset, span.quote_end - excerpt.start_offset];
  return "/sources/" + source.id + "?highlight=" + positions.join("-") + "#passage-" + excerpt.ordinal;
}

function Citation({ source, excerpt, span, children }: {
  source: SourceLabel; excerpt: Evidence; span?: Span; children?: React.ReactNode;
}) {
  const location = source.kind === "pdf" ? "Page " + excerpt.page : "Passage " + (excerpt.ordinal + 1);
  return <Link href={evidenceHref(source, excerpt, span)} target="_blank" rel="noreferrer" prefetch={false}
    className="evidence-link" aria-label={location + " · " + readingTitle(source)}>
    {children ?? location} <ArrowUpRight size={13} aria-hidden />
  </Link>;
}

function Passage({ source, excerpt }: { source: SourceLabel; excerpt: Evidence }) {
  const chars = Array.from(excerpt.context);
  return <details className="graph-source-context">
    <summary>Read surrounding passage</summary>
    <blockquote className="source-quote">{chars.slice(0, excerpt.quote_start - excerpt.start_offset).join("")}
      <mark>{excerpt.quote}</mark>{chars.slice(excerpt.quote_end - excerpt.start_offset).join("")}</blockquote>
    <Citation source={source} excerpt={excerpt} />
  </details>;
}

function EvidenceStatement({ excerpt }: { excerpt: Evidence }) {
  const inlinePurpose = excerpt.label === "Purpose" && /^(to|for)\b/i.test(excerpt.explanation);
  return <>
    <p className="source-quote">{excerpt.situation && <><strong>{excerpt.situation}</strong>{" "}</>}{excerpt.statement}
      {inlinePurpose && <>{" "}{excerpt.explanation}</>}</p>
    {excerpt.label && !inlinePurpose && <p className="graph-attributed">
      <span>{excerpt.label}</span><span className="source-quote">{excerpt.explanation}</span>
    </p>}
  </>;
}

function DesignCase({ source, excerpt }: { source: SourceLabel; excerpt: Evidence }) {
  return <article className="graph-case">
    <h3><Link href={"/sources/" + source.id}>{readingTitle(source)} <ArrowUpRight size={15} aria-hidden /></Link></h3>
    <strong className="graph-choice">{excerpt.choice}</strong>
    <EvidenceStatement excerpt={excerpt} />
    {excerpt.limit && <div className="graph-attributed graph-limit">
      <span>Stated trade-off or limit</span>
      <p className="source-quote">{excerpt.limit.quote}</p>
      <Citation source={source} excerpt={excerpt} span={excerpt.limit}>Open limit</Citation>
    </div>}
    <div className="graph-case-actions"><Citation source={source} excerpt={excerpt} /><Passage source={source} excerpt={excerpt} /></div>
  </article>;
}

function DecisionTable({ title, sides, points }: { title: string; sides: [SourceLabel, SourceLabel]; points: Point[] }) {
  if (!points.length) return null;
  return <section className="graph-settings" aria-label={title}>
    <h3>{title}</h3>
    <div className="graph-table-header" aria-hidden><span>Decision</span>
      {sides.map(source => <strong key={source.id}>{readingTitle(source)}</strong>)}
    </div>
    {points.map(({ facet, evidence }) => <details className="graph-setting" key={facet}>
      <summary>
        <strong>{facetLabel(facet)}</strong>
        <span><small>{readingTitle(sides[0])}</small>{evidence.focus.choice}</span>
        <span><small>{readingTitle(sides[1])}</small>{evidence.related.choice}</span>
        <ChevronRight size={17} aria-hidden />
      </summary>
      <div className="graph-setting-evidence">
        {([evidence.focus, evidence.related]).map((excerpt, index) => <article key={sides[index].id}>
          <h4>{readingTitle(sides[index])}</h4>
          <EvidenceStatement excerpt={excerpt} />
          {excerpt.limit && <div className="graph-attributed graph-limit">
            <span>Stated trade-off or limit</span>
            <p className="source-quote">{excerpt.limit.quote}</p>
            <Citation source={sides[index]} excerpt={excerpt} span={excerpt.limit}>Open limit</Citation>
          </div>}
          <Citation source={sides[index]} excerpt={excerpt} />
        </article>)}
      </div>
    </details>)}
  </section>;
}

function Comparison({ focus, edge }: { focus: SourceLabel; edge: Connection }) {
  const [topic, setTopic] = useState(edge.topic);
  const decision = edge.comparisons.find(item => item.topic === topic) ?? edge.comparisons[0];
  const lead = mainPoint(decision);
  const sides: [SourceLabel, SourceLabel] = [focus, edge.source];
  return <section className="graph-reference" aria-label="Source comparison">
    {edge.comparisons.length > 1 && <div className="graph-decisions" role="group" aria-label="Comparison topics">
      {edge.comparisons.map(item => <button type="button" key={item.topic} aria-pressed={decision.topic === item.topic}
        onClick={() => setTopic(item.topic)}>{item.topic}</button>)}
    </div>}
    <header className="graph-reference-heading">
      <div><h2>{decision.topic}</h2>
        <p>{questions[lead.facet] ?? "How does each system configure this choice?"}</p></div>
      <span>{facetLabel(lead.facet)}</span>
    </header>
    <div className="graph-case-grid">
      <DesignCase source={focus} excerpt={lead.evidence.focus} />
      <DesignCase source={edge.source} excerpt={lead.evidence.related} />
    </div>
    <DecisionTable title="Other differences" sides={sides} points={decision.points.filter(p => p.differs && p !== lead)} />
    <DecisionTable title="Shared choices" sides={sides} points={decision.points.filter(p => !p.differs)} />
    {prompts[lead.facet] && <aside className="graph-design-question">
      <ScanLine size={21} aria-hidden /><div><h3>For your design</h3><p>{prompts[lead.facet]}</p></div>
    </aside>}
    <Link className="evidence-link graph-recenter" href={"/graph?source=" + edge.source.id}>
      Explore connections from {readingTitle(edge.source)} <ArrowRight size={14} aria-hidden />
    </Link>
  </section>;
}

function edgePoint(edge: Connection) {
  return mainPoint(edge.comparisons[0]);
}

function EdgeLabel({ edge }: { edge: Connection }) {
  const point = edgePoint(edge);
  return <>
    <small>{edge.topic} · {facetLabel(point.facet)}</small>
    <strong>{readingTitle(edge.source)}</strong>
    <span className="graph-edge-values">{point.evidence.focus.choice}<ArrowRight size={13} aria-hidden />{point.evidence.related.choice}</span>
  </>;
}

function ConnectionMap({ data, selected, select }: { data: Graph; selected: string; select: (value: string) => void }) {
  return <figure className="graph-map" aria-label={"Connections for " + data.source.title}>
    <Link href={"/sources/" + data.source.id} className="graph-node graph-root">
      <span>Starting reading</span><strong>{readingTitle(data.source)}</strong>
    </Link>
    <ul>{data.connections.map(edge => <li key={edge.source.id}>
      <button type="button" className="graph-node" aria-pressed={selected === edge.source.id} onClick={() => select(edge.source.id)}>
        <EdgeLabel edge={edge} />
      </button>
    </li>)}</ul>
  </figure>;
}

function Connections({ data, refresh }: { data: Graph; refresh: () => void }) {
  const [view, setView] = useState<View>("compare");
  const [selected, select] = useState("");
  const comparison = useRef<HTMLDivElement>(null);
  const active = data.connections.find(edge => edge.source.id === selected) ?? data.connections[0];
  function chooseConnection(id: string) {
    select(id);
    if (view === "map" || window.matchMedia("(max-width: 60rem)").matches) {
      window.requestAnimationFrame(() => comparison.current?.scrollIntoView({ block: "start" }));
    }
  }
  if (!active) return <section className="reading-empty">
    <span className="reading-icon"><Network size={26} aria-hidden /></span>
    <h2>{!data.source.passages ? "Waiting for readable text" : data.indexing ? "Checking saved passages" : "No supported design contrast"}</h2>
    <p>{data.indexing ? "RecallShift is reviewing your readings for design choices."
      : "Choose a reading with another implementation of the same technology or design task."}</p>
    <div className="reading-actions">
      {data.indexing && <Button variant="secondary" onClick={refresh}>Refresh graph</Button>}
      <Action href={"/sources/" + data.source.id} variant="secondary">Read source</Action>
    </div>
  </section>;
  const showPeers = data.connections.length > 1;
  return <>
    <div className="graph-controls">
      <div className="graph-view-toggle" role="group" aria-label="Graph view">
        <button type="button" onClick={() => setView("compare")} aria-pressed={view === "compare"}><Columns3 size={17} aria-hidden /> Compare</button>
        <button type="button" onClick={() => setView("map")} aria-pressed={view === "map"}><Network size={17} aria-hidden /> Map</button>
      </div>
      <Link className="evidence-link" href={"/revision/compare?source="+data.source.id+"&peer="+active.source.id}>Compare this pair <ArrowRight size={15}/></Link>
      {data.indexing && <span role="status">Checking more readings…</span>}
    </div>
    <div className={"graph-result" + (view === "compare" && showPeers ? " graph-compare-layout" : "")}>
      {view === "map" ? <ConnectionMap data={data} selected={active.source.id} select={chooseConnection} />
        : showPeers && <section className="graph-related" aria-label="Related sources">
          <h2>Related designs</h2>
          <ul>{data.connections.map(edge => <li key={edge.source.id}>
            <button type="button" aria-pressed={active.source.id === edge.source.id} onClick={() => chooseConnection(edge.source.id)}>
              <span><EdgeLabel edge={edge} /></span><ChevronRight size={16} aria-hidden />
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
    <p>Read passages on the same subject from different sources.</p>
    {value.connections.map(({ source, topic, evidence }) => <section key={source.id}>
      <h3>{topic}</h3>
      <div className="graph-evidence-grid">
        {([[value.source, evidence.focus], [source, evidence.related]] as const).map(([reading, quote]) =>
          <article className="graph-evidence-source" key={reading.id}>
            <Link className="evidence-link" href={"/sources/" + reading.id + "#passage-" + quote.ordinal}>
              {readingTitle(reading)} · Passage {quote.ordinal + 1} <ArrowUpRight size={14} aria-hidden />
            </Link>
            <blockquote className="source-quote">{quote.before}<mark>{quote.match}</mark>{quote.after}</blockquote>
          </article>)}
      </div>
    </section>)}
  </div>;
}

function GraphPicker({ me, source, focus, topic }: { me: Me; source?: SourceLabel; focus?: string; topic?: string }) {
  const router = useRouter();
  const [offset, page] = useState(0);
  const { value: sources, error, retry } = useResource<SourceLabel[]>("/sources?offset=" + offset, me.id);
  const topicList = useResource<string[]>("/graph/reference/topics", me.id);
  const choices = topicList.value ?? [];
  const selected = focus ? "source=" + focus : topic ? "topic=" + encodeURIComponent(topic) : "";
  return <div className="graph-picker">
    <label htmlFor="graph-source">Find a technology or reading</label>
    <select id="graph-source" value={selected} onChange={event => {
      router.push(event.target.value ? "/graph?" + event.target.value : "/graph", { scroll: false });
    }}>
      <option value="">Automatic comparison</option>
      {topic && !choices.includes(topic) && <option value={selected}>{topic}</option>}
      {focus && !sources?.some(item => item.id === focus) &&
        <option value={selected}>{source ? readingTitle(source) : "Current reading"}</option>}
      {choices.length > 0 && <optgroup label="Design topics">
        {choices.map(name => <option value={"topic=" + encodeURIComponent(name)} key={name}>{name}</option>)}
      </optgroup>}
      {!!sources?.length && <optgroup label="Readings">
        {sources.map(item => <option value={"source=" + item.id} key={item.id}>{readingTitle(item)} · {sourceKinds[item.kind]}</option>)}
      </optgroup>}
    </select>
    {(offset > 0 || sources?.length === 50 || error || topicList.error) && <div className="graph-picker-pages">
      {offset > 0 && <button className="text-action" onClick={() => page(offset - 50)}>Previous</button>}
      {sources?.length === 50 && <button className="text-action" onClick={() => page(offset + 50)}>More readings</button>}
      {error && <button className="text-action" onClick={retry}>Reload readings</button>}
      {topicList.error && <button className="text-action" onClick={topicList.retry}>Reload topics</button>}
    </div>}
  </div>;
}

export function SourceGraph({ me, focus, topic }: { me: Me; focus?: string; topic?: string }) {
  const [data, setData] = useState<Graph | null>();
  const [topics, setTopics] = useState(false);
  const [error, setError] = useState("");
  const [request, setRequest] = useState(0);
  const retry = () => setRequest(n => n + 1);
  useEffect(() => {
    let current = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const path = focus ? "/sources/" + focus + "/graph"
      : "/graph/reference" + (topic ? "?topic=" + encodeURIComponent(topic) : "");
    async function load() {
      setError("");
      try {
        const value = await api<Graph | null>(path, "GET", undefined, me.id);
        if (!current) return;
        setData(value);
        if (value?.indexing || value?.source.passages === 0) timer = setTimeout(load, 5000);
      } catch (err) {
        if (current) setError(err instanceof Error ? err.message : "Could not load the graph.");
      }
    }
    void load();
    return () => { current = false; clearTimeout(timer); };
  }, [focus, me.id, request, topic]);
  return <div className="design-graph">
    <header className="graph-hero">
      <div>
        <span><GitCompareArrows size={17} aria-hidden /> Design reference</span>
        <h1>Knowledge graph</h1>
        <p>Explore the decisions that connect your readings.</p>
      </div>
      <GraphPicker me={me} focus={focus} topic={topic} source={data?.source} />
    </header>
    {error || data === undefined ? <Waiting error={error} retry={retry} /> : data ? <>
      <Connections data={data} refresh={retry} key={data.source.id} />
      {data.source.passages > 0 && <section className="graph-discovery reading-card">
        <Button variant="secondary" aria-expanded={topics} onClick={() => setTopics(!topics)}>
          <BookOpen size={16} aria-hidden /> {topics ? "Hide shared topics" : "Find shared topics"}
        </Button>
        {topics && <SharedTopics me={me} id={data.source.id} />}
      </section>}
    </> : <section className="reading-empty">
      <h2>{topic ? "No supported contrast for " + topic : "Add sources to build your graph"}</h2>
      <Action href={topic ? "/graph" : "/knowledge/new"}>{topic ? "Automatic comparison" : "Add source"}</Action>
    </section>}
  </div>;
}
