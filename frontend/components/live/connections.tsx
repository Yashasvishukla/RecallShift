"use client";

import Link from "next/link";
import { useId, useState } from "react";
import { Action, Panel, Title } from "../common";
import { Button } from "../ui/button";
import { api, Evidence, Me, useAction, useResource, Waiting } from "./client";

const kinds = { depends_on: "depends on", contrasts_with: "contrasts with", uses: "uses" };
const relations = { ...kinds, related_to: "relates to", shared_technology: "shares a technology with" };
const decisions = { suggested: "Suggested", approved: "Kept", dismissed: "Dismissed" };
const dimensions = { mechanism: "Mechanism", workload: "Best-fit workload", maintenance: "Maintenance and trade-offs" };
const rubric = { mechanism: "Mechanism", rationale: "Workload rationale", reversal: "Reversal condition" };
type Kind = keyof typeof kinds;
type Status = keyof typeof decisions;
type Concept = Pick<Evidence, "id" | "title" | "prompt" | "source_id">;
type Row = { id: string; kind: keyof typeof relations; decision: Status; rationale: string;
  left_title: string; right_title: string; matched_terms: string[] };
type Page<T> = { items: T[]; more: boolean };
type Tradeoffs = Record<keyof typeof dimensions, string>;
type Connection = Omit<Row, "left_title" | "right_title"> & {
  left: Evidence;
  right: Evidence;
  version: number;
  boundary: string;
  comparison: { left: Tradeoffs; right: Tradeoffs } | null;
};
const pageSize = 20;

function Pages({ offset, setOffset, more }: {
  offset: number; setOffset: (value: number) => void; more: boolean;
}) {
  return (
    <div className="links">
      {offset > 0 && <Button type="button" variant="secondary" onClick={() => setOffset(offset - pageSize)}>Previous</Button>}
      {more && <Button type="button" variant="secondary" onClick={() => setOffset(offset + pageSize)}>More</Button>}
    </div>
  );
}

function ConceptPicker({ me, label, value, onSelect, exclude }: {
  me: Me; label: string; value: Concept | null;
  onSelect: (value: Concept | null) => void; exclude?: string;
}) {
  const id = useId();
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const { value: page, ...state } = useResource<Page<Concept>>(
    "/concepts?offset=" + offset + "&q=" + encodeURIComponent(query), me.id,
  );
  if (value) return (
    <fieldset className="conceptpicker">
      <legend>{label}</legend>
      <p><strong>{value.title}</strong> · {value.prompt}</p>
      <Button type="button" variant="secondary" onClick={() => onSelect(null)}>Change {label.toLowerCase()}</Button>
    </fieldset>
  );
  return (
    <fieldset className="conceptpicker">
      <legend>{label}</legend>
      <label htmlFor={id}>Filter by source or question</label>
      <div className="links">
        <input id={id} type="search" maxLength={200} value={q} onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => {
            if (e.key !== "Enter") return;
            e.preventDefault();
            setOffset(0);
            setQuery(q.trim());
          }} />
        <Button type="button" variant="secondary" onClick={() => { setOffset(0); setQuery(q.trim()); }}>Filter</Button>
      </div>
      {!page ? <Waiting {...state} /> : <>
        {page.items.filter((item) => item.source_id !== exclude).map((item) => (
          <div className="row" key={item.id}>
            <div className="grow"><strong>{item.title}</strong><small>{item.prompt}</small></div>
            <Button type="button" variant="secondary" aria-label={`Choose ${item.title}: ${item.prompt}`}
              onClick={() => onSelect(item)}>Choose</Button>
          </div>
        ))}
        {!page.items.some((item) => item.source_id !== exclude) && <p>No matching approved concepts on this page.</p>}
        <Pages offset={offset} setOffset={setOffset} more={page.more} />
      </>}
    </fieldset>
  );
}

function ConnectionRows({ me, status, concept }: { me: Me; status: Status; concept?: string }) {
  const [offset, setOffset] = useState(0);
  const { value: page, ...state } = useResource<Page<Row>>(
    `/connections?decision=${status}&offset=${offset}` + (concept ? "&concept=" + concept : ""), me.id,
  );
  if (!page) return <Waiting {...state} />;
  return (
    <>
      {!page.items.length && <p>No {decisions[status].toLowerCase()} connections on this page.</p>}
      {page.items.map((row) => (
        <div className="row" key={row.id}>
          <div className="grow">
            <Link href={"/connections/" + row.id}><strong>{row.left_title} {relations[row.kind]} {row.right_title}</strong></Link>
            <p>{row.rationale}</p>
          </div>
        </div>
      ))}
      <Pages offset={offset} setOffset={setOffset} more={page.more} />
    </>
  );
}

type TechnologyContext = {
  source_id: string; ordinal: number; quote_start: number; title: string; page: number;
  product: string | null; kind: string; quote: string; points: { label: string; text: string }[];
};

function ContextRows({ me, technology }: { me: Me; technology: string }) {
  const [offset, setOffset] = useState(0);
  const { value, ...state } = useResource<Page<TechnologyContext>>(
    "/graph/contexts?technology=" + encodeURIComponent(technology) + "&offset=" + offset, me.id);
  if (!value) return <Waiting {...state} />;
  return <>
    <div className="contextgrid">{value.items.map((row) =>
      <article key={[row.source_id, row.ordinal, row.quote_start].join("-")}>
        <h3>{row.product ?? row.title}</h3>
        <Link href={"/sources/" + row.source_id + (row.kind === "note" ? "" : "#passage-" + row.ordinal)}>
          {row.title} · {row.kind === "pdf" ? "Page " + row.page : "Passage " + (row.ordinal + 1)}
        </Link>
        <blockquote>{row.quote}</blockquote>
        <dl>{["Rationale", "Constraint"].map((label) => {
          const points = row.points.filter((p) => p.label === label);
          return <div key={label}><dt>{label}</dt><dd>{points.length
            ? points.map((p, i) => <p key={i}>{p.text}</p>)
            : "No explicit " + label.toLowerCase() + " identified."}</dd></div>;
        })}</dl>
      </article>
    )}</div>
    <Pages offset={offset} setOffset={setOffset} more={value.more} />
  </>;
}

function TechnologyBrowser({ me }: { me: Me }) {
  const { value, ...state } = useResource<{ technology: string; sources: number }[]>("/graph/technologies", me.id);
  const [selected, select] = useState("");
  const current = selected || value?.[0]?.technology || "";
  return <Panel title="Technology across sources">
    {!value ? <Waiting {...state} /> : !value.length ? <p>Save a passage that names a technology to see its source evidence here.</p> : <>
      <label htmlFor="graph-tech">Technology</label>
      <select id="graph-tech" value={current} onChange={(event) => select(event.target.value)}>
        {value.map((row) => <option key={row.technology} value={row.technology}>
          {row.technology} · {row.sources} {row.sources === 1 ? "source" : "sources"}
        </option>)}
      </select>
      <ContextRows key={current} me={me} technology={current} />
    </>}
  </Panel>;
}

export function Connections({ me, graph = false }: { me: Me; graph?: boolean }) {
  const [status, setStatus] = useState<Status>("suggested");
  const [concept, setConcept] = useState<Concept | null>(null);
  return (
    <>
      <Title category="Knowledge" title={graph ? "Knowledge graph" : "Connections"}>
        {graph ? "Compare how your sources describe the same technology. Open a passage to check its wording and context."
          : "Review related concepts found in your sources or propose a connection of your own."}
      </Title>
      {graph && <TechnologyBrowser me={me} />}
      {graph ? (
        <Panel title="Direct relationships" action={<Link href="/connections">Review suggestions</Link>}>
          <details>
            <summary>{concept ? "Filtered by " + concept.title : "Filter by concept"}</summary>
            <ConceptPicker me={me} label="Concept" value={concept} onSelect={setConcept} />
          </details>
          <ConnectionRows key={concept?.id ?? "all"} me={me} status="approved" concept={concept?.id} />
        </Panel>
      ) : (
        <Panel title="Connection review" action={<Link href="/connections/new">Propose a connection</Link>}>
          <div className="links">
            <label htmlFor="connection-status">Show</label>
            <select id="connection-status" value={status} onChange={(event) => setStatus(event.target.value as Status)}>
              {Object.entries(decisions).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </div>
          <ConnectionRows key={status} me={me} status={status} />
        </Panel>
      )}
    </>
  );
}

function Related({ me, left, kind, onSelect }: {
  me: Me; left: Concept; kind: Kind; onSelect: (item: Concept) => void;
}) {
  const { value: items, ...state } = useResource<(Concept & { terms: string[] })[]>(
    `/concepts/${left.id}/related?kind=${kind}`, me.id,
  );
  if (!items) return <Waiting {...state} />;
  if (!items.length) return null;
  return (
    <fieldset className="conceptpicker">
      <legend>Suggested second concepts</legend>
      <p>These sources share terms with the first concept. Check both passages before keeping a relationship.</p>
      {items.map((item) => <div className="row" key={item.id}>
        <div className="grow"><strong>{item.title}</strong><small>Shared search terms · {item.terms.join(", ")}</small></div>
        <Button type="button" variant="secondary" aria-label={"Choose " + item.title} onClick={() => onSelect(item)}>Choose</Button>
      </div>)}
    </fieldset>
  );
}

function TextField({ name, label }: { name: string; label: string }) {
  return <><label htmlFor={name}>{label}</label><textarea id={name} name={name} rows={2} required maxLength={2000} /></>;
}

export function ProposeConnection({ me }: { me: Me }) {
  const [left, setLeft] = useState<Concept | null>(null);
  const [right, setRight] = useState<Concept | null>(null);
  const [kind, setKind] = useState<Kind>("depends_on");
  const { busy, run, error } = useAction();
  function selectLeft(item: Concept | null) {
    setLeft(item);
    if (!item || item.source_id === right?.source_id) setRight(null);
  }
  return (
    <>
      <Title category="Connections" title="Propose a connection" />
      <Panel title="Relationship and practice">
        <form onSubmit={(event) => {
          event.preventDefault();
          if (!left || !right) return;
          const data = new FormData(event.currentTarget);
          const fields = (prefix: string, keys: string[]) =>
            Object.fromEntries(keys.map((key) => [key, data.get(prefix + key)]));
          const comparison = kind === "contrasts_with" ? {
            left: fields("left-", Object.keys(dimensions)),
            right: fields("right-", Object.keys(dimensions)),
            scenarios: [0, 1].map((i) => fields(`scenario-${i}-`, ["prompt", ...Object.keys(rubric)])),
          } : null;
          void run(async () => {
            const result = await api<Connection>("/connections", "POST", {
              left_id: left.id, right_id: right.id, kind, rationale: data.get("rationale"),
              boundary: data.get("boundary"), comparison,
            }, me.id);
            location.assign("/connections/" + result.id);
          });
        }}>
          <fieldset disabled={busy} className="connectionform">
            <ConceptPicker me={me} label="First concept" value={left} onSelect={selectLeft} />
            <label htmlFor="connection-kind">The first concept…</label>
            <select id="connection-kind" value={kind} onChange={(event) => setKind(event.target.value as Kind)}>
              {Object.entries(kinds).map(([value, label]) => <option value={value} key={value}>{label}</option>)}
            </select>
            {left && !right && <Related key={left.id + kind} me={me} left={left} kind={kind} onSelect={setRight} />}
            <ConceptPicker me={me} label="Second concept" value={right} onSelect={setRight} exclude={left?.source_id} />
            <TextField name="rationale" label="Why do these concepts relate?" />
            <TextField name="boundary" label="When does this relationship stop being useful?" />
            {kind === "contrasts_with" && (
              <>
                <div className="split">
                  {(["left", "right"] as const).map((side, i) => <fieldset key={side}>
                    <legend>{(i ? right : left)?.title ?? (i ? "Second concept" : "First concept")}</legend>
                    {Object.entries(dimensions).map(([key, label]) => <TextField key={key} name={side + "-" + key} label={label} />)}
                  </fieldset>)}
                </div>
                {[0, 1].map((i) => <fieldset key={i}>
                  <legend>Apply scenario {i + 1}</legend>
                  <TextField name={`scenario-${i}-prompt`} label="New workload and decision to make" />
                  {Object.entries(rubric).map(([key, label]) => <TextField key={key} name={`scenario-${i}-${key}`} label={label} />)}
                </fieldset>)}
              </>
            )}
            {error}
            <Button type="submit" disabled={busy || !left || !right}>{busy ? "Saving…" : "Review proposal"}</Button>
          </fieldset>
        </form>
      </Panel>
    </>
  );
}

export function EvidencePassages({ evidence, newTab = false }: { evidence: Evidence[]; newTab?: boolean }) {
  return evidence.map((source) => (
    <details key={source.id}>
      <summary>{source.title}{source.page ? " · Page " + source.page : ""} · Source v{source.source_version}</summary>
      <blockquote>{source.quote}</blockquote>
      <a href={"/sources/" + source.source_id + (source.ordinal === null ? "" : "#passage-" + source.ordinal)}
        target={newTab ? "_blank" : undefined} rel={newTab ? "noreferrer" : undefined}>
        {newTab ? "Open source in a new tab" : "Open source"}
      </a>
    </details>
  ));
}

export function ConnectionDetail({ me, id }: { me: Me; id: string }) {
  const { value: data, setValue, ...state } = useResource<Connection>("/connections/" + id, me.id);
  const { busy, run, error } = useAction();
  if (!data) return <Waiting {...state} />;
  function decide(decision: Status) {
    if (!data) return;
    void run(async () => setValue(await api<Connection>("/connections/" + id + "/decision", "POST", {
      decision, version: data.version,
    }, me.id)));
  }
  return (
    <>
      <Title category="Connections" title={`${data.left.title} ${relations[data.kind]} ${data.right.title}`} />
      <Panel title="Relationship">
        <p>{data.rationale}</p>
        <h3>{data.matched_terms.length ? "How to use this connection" : "Boundary condition"}</h3>
        <p>{data.boundary}</p>
        <p role="status">{decisions[data.decision]}</p>
        <div className="links">
          {data.decision === "suggested" && <Button disabled={busy} onClick={() => decide("approved")}>Keep connection</Button>}
          {data.decision === "suggested" && <Button variant="secondary" disabled={busy} onClick={() => decide("dismissed")}>Dismiss</Button>}
          {data.decision === "approved" && <Button variant="secondary" disabled={busy} onClick={() => decide("dismissed")}>Remove from revision</Button>}
          {data.decision === "dismissed" && <Button variant="quiet" disabled={busy} onClick={() => decide("suggested")}>Restore as suggestion</Button>}
          {data.decision === "approved" && <Action href="/revision" variant="secondary">Open revision plan</Action>}
        </div>
        {error}
      </Panel>
      <Panel title="Source evidence"><EvidencePassages evidence={[data.left, data.right]} /></Panel>
      {data.comparison && (
        <Panel title="Decision matrix">
          <table className="connectionmatrix">
            <thead><tr><th scope="col">Criterion</th><th scope="col">{data.left.title}</th><th scope="col">{data.right.title}</th></tr></thead>
            <tbody>{(Object.keys(dimensions) as (keyof Tradeoffs)[]).map((key) => <tr key={key}>
              <th scope="row">{dimensions[key]}</th>
              <td>{data.comparison?.left[key]}</td><td>{data.comparison?.right[key]}</td>
            </tr>)}</tbody>
          </table>
        </Panel>
      )}
    </>
  );
}
