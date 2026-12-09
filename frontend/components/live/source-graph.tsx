"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState, type CSSProperties } from "react";
import { ArrowUpRight, ChevronRight, Network, Rows3 } from "lucide-react";
import { Action } from "../common";
import { Button } from "../ui/button";
import { Me, useResource, Waiting } from "./client";
import { PageHeading, SourceLabel, sourceKinds } from "./reading";

type Evidence = {
  quote: string;
  before: string;
  match: string;
  after: string;
  leading_cut: boolean;
  trailing_cut: boolean;
  aspect: string | null;
  context: string;
};
type Connection = {
  source: SourceLabel;
  topic: string;
  evidence: { focus: Evidence; related: Evidence };
};
type Graph = {
  source: SourceLabel & { passages: number };
  indexing: boolean;
  connections: Connection[];
};
type View = "compare" | "map";
const desktop = [[19, 19], [81, 19], [19, 50], [81, 50], [19, 81], [81, 81]];
const mobile = [[25, 35], [75, 35], [25, 59], [75, 59], [25, 83], [75, 83]];
const desktopCenter = [50, 50];
const mobileCenter = [50, 11];

function position([x, y]: number[], [smallX, smallY]: number[]) {
  return { "--node-x": x + "%", "--node-y": y + "%", "--node-small-x": smallX + "%", "--node-small-y": smallY + "%" } as CSSProperties;
}

function Edges({ positions, origin, edges, active, layout }: {
  positions: number[][]; origin: number[]; edges: Connection[]; active: string; layout: "wide" | "narrow";
}) {
  return <svg className={"graph-edges graph-edges-" + layout} viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
    {edges.map((edge, index) => <line key={edge.source.id} x1={origin[0]} y1={origin[1]}
      x2={positions[index][0]} y2={positions[index][1]} className={edge.source.id === active ? "selected" : undefined}
      vectorEffect="non-scaling-stroke" />)}
  </svg>;
}

function ConnectionMap({ data, selected, select }: { data: Graph; selected: string; select: (value: string) => void }) {
  const count = data.connections.length;
  const compact = count <= 2;
  const wideRoot = count === 1 ? [25, 45] : compact ? [50, 45] : desktopCenter;
  const wideNodes = count === 1 ? [[75, 45]] : compact ? [[17, 45], [83, 45]] : desktop;
  const narrowRoot = count === 1 ? [25, 45] : compact ? [50, 25] : mobileCenter;
  const narrowNodes = count === 1 ? [[75, 45]] : compact ? [[25, 65], [75, 65]] : mobile;
  return <figure className={`graph-map${compact ? " graph-compact" : ""}${count === 1 ? " graph-pair" : ""}`}
      aria-label={"Connections for " + data.source.title}>
    <Edges positions={wideNodes} origin={wideRoot} edges={data.connections} active={selected} layout="wide" />
    <Edges positions={narrowNodes} origin={narrowRoot} edges={data.connections} active={selected} layout="narrow" />
    <Link href={"/sources/" + data.source.id} className="graph-node graph-root" style={position(wideRoot, narrowRoot)}>
      <span>Focus source</span><strong title={data.source.title}>{data.source.title}</strong>
    </Link>
    {data.connections.map((edge, index) => <button type="button" className="graph-node" key={edge.source.id}
      style={position(wideNodes[index], narrowNodes[index])} aria-pressed={selected === edge.source.id}
      aria-label={edge.source.title + " · " + edge.topic} onClick={() => select(edge.source.id)}>
      <span>{edge.topic}</span><strong title={edge.source.title}>{edge.source.title}</strong>
    </button>)}
    <figcaption className="graph-legend">Edges show shared topics.</figcaption>
  </figure>;
}

function Comparison({ focus, edge }: { focus: SourceLabel; edge: Connection }) {
  const quoteIsShared = edge.evidence.focus.quote === edge.evidence.related.quote &&
    !edge.evidence.focus.leading_cut && !edge.evidence.focus.trailing_cut &&
    !edge.evidence.related.leading_cut && !edge.evidence.related.trailing_cut;
  return <section className="reading-card graph-evidence" aria-label="Source comparison">
    <div className="graph-evidence-title">
      <div>
        <p className="graph-label">Shared topic</p>
        <h2 aria-live="polite">{edge.topic}</h2>
      </div>
      <Action href={"/graph?source=" + edge.source.id} variant="secondary">Focus this source <ArrowUpRight size={15} aria-hidden /></Action>
    </div>
    {quoteIsShared && <p className="graph-shared-wording">Both sources use the same wording in these excerpts.</p>}
    <div className="graph-evidence-grid">
      {([[focus, edge.evidence.focus, "Focus source"],
        [edge.source, edge.evidence.related, "Related source"]] as const).map(([source, excerpt, role]) =>
        <article key={source.id} className="graph-evidence-source">
          <div className="graph-source-heading">
            <span>{role}</span>
            <h3>{source.title}</h3>
          </div>
          {excerpt.aspect && <p className="graph-aspect">{excerpt.aspect}</p>}
          <blockquote>
            {excerpt.leading_cut && "…"}{excerpt.before}<mark>{excerpt.match}</mark>{excerpt.after}{excerpt.trailing_cut && "…"}
          </blockquote>
          <div className="graph-source-actions">
            <Link className="evidence-link" href={"/sources/" + source.id}>
              Read digest <ArrowUpRight size={14} aria-hidden />
            </Link>
            {excerpt.context?.trim() !== excerpt.quote && <details className="graph-source-context">
              <summary>Source context</summary>
              <blockquote>{excerpt.context}</blockquote>
            </details>}
          </div>
        </article>)}
    </div>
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
    <h2>{data.source.passages === 0 ? "No readable text yet" : "No strong matches found"}</h2>
    <p>{data.source.passages === 0 ? "Connections appear once the source has readable text." : data.indexing
      ? "Semantic indexing is still in progress. Check again once it finishes."
      : "Connections appear when the graph finds a shared topic supported by both sources."}</p>
    <div className="reading-actions">
      {data.indexing || data.source.passages === 0 ? <Button onClick={refresh}>Refresh graph</Button>
        : <Action href="/knowledge/new">Add source</Action>}
      <Action href={"/sources/" + data.source.id} variant="secondary">Open digest</Action>
    </div>
  </section>;
  return <>
    <div className="graph-controls">
      <p>{data.connections.length} {data.connections.length === 1 ? "connection" : "connections"} shown</p>
      {data.indexing && <Button variant="quiet" onClick={refresh}>Refresh graph</Button>}
      <div className="graph-view-toggle" role="group" aria-label="Graph view">
        <button type="button" onClick={() => setView("compare")} aria-pressed={view === "compare"}><Rows3 size={16} aria-hidden /> Compare</button>
        <button type="button" onClick={() => setView("map")} aria-pressed={view === "map"}><Network size={16} aria-hidden /> Map</button>
      </div>
    </div>
    <div className={"graph-result" + (view === "compare" ? " graph-compare-layout" : "")}>
      {view === "map" ? <ConnectionMap data={data} selected={active.source.id} select={chooseConnection} />
        : <section className="reading-card graph-related" aria-label="Related sources">
          <h2>Related sources</h2>
          <ul>{data.connections.map((edge) => <li key={edge.source.id}>
            <button type="button" aria-pressed={active.source.id === edge.source.id} onClick={() => chooseConnection(edge.source.id)}
              aria-label={edge.source.title + " · " + edge.topic}>
              <span><strong>{edge.source.title}</strong><small>{edge.topic}</small></span>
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

function FocusGraph({ me, id, view, setView }: { me: Me; id: string; view: View; setView: (value: View) => void }) {
  const { value, ...state } = useResource<Graph>("/sources/" + id + "/graph", me.id);
  if (!value || value.source.id !== id) return <Waiting {...state} />;
  return <Connections data={value} view={view} setView={setView} refresh={state.retry} />;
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
      <label htmlFor="graph-source">Focus source</label>
      <select id="graph-source" value={id ?? ""} onChange={(event) => router.push("/graph?source=" + event.target.value)}>
        {!sources.some((source) => source.id === id) && <option value={id}>Current focus</option>}
        {sources.map((source) => <option value={source.id} key={source.id}>{source.title} · {sourceKinds[source.kind]}</option>)}
      </select>
      {offset > 0 && <Button variant="quiet" onClick={() => page(offset - 50)}>Previous sources</Button>}
      {sources.length === 50 && <Button variant="quiet" onClick={() => page(offset + 50)}>More sources</Button>}
    </div>}
    {id ? <FocusGraph me={me} id={id} key={id} view={view} setView={setView} /> : sources && <section className="reading-empty">
      <span className="reading-icon"><Network size={26} aria-hidden /></span>
      <h2>Add sources to build your graph</h2>
      <Action href="/knowledge/new">Add source</Action>
    </section>}
  </>;
}
