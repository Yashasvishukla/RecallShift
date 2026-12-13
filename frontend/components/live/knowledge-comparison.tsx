"use client";

import Link from "next/link";
import { useState } from "react";
import { ArrowLeft, ArrowUpRight, Columns2 } from "lucide-react";
import { Action } from "../common";
import { Button } from "../ui/button";
import { api, Me, useAction, useResource, Waiting } from "./client";
import { PageHeading, SourceLabel, sourceKinds } from "./reading";

type Reading = SourceLabel & { studied_today: boolean };
type Readings = { sources: Reading[]; max_sources: number };
type Citation = { ordinal: number; page: number | null; quote: string };
type Cell = {
  source: number;
  mechanism: string;
  rationale: string | null;
  tradeoff: string | null;
  scope: "proposed" | "reported" | "documented" | "unspecified";
  evidence: Citation[];
};
type Result = {
  sources: Reading[];
  rows: { question: string; cells: Cell[] }[];
};

const scopeLabels = {
  proposed: "Proposed design", reported: "Reported implementation",
  documented: "Documented behavior", unspecified: "Scope unclear",
};

function DesignComparison({ result }: { result: Result }) {
  const [practice, setPractice] = useState(false);
  const [shown, setShown] = useState<string[]>([]);
  if (!result.rows.length) return <section className="reading-card" aria-label="Comparison results">
    <h2>No supported design contrast found</h2>
    <p>Choose readings that describe how at least two designs solve the same problem.</p>
  </section>;
  return <section className="reading-card design-results" aria-labelledby="design-results-title">
    <h2 id="design-results-title">Side-by-side comparison</h2>
    <p className="design-comparison-note">Answers quote your saved readings. AI groups them by question and labels their scope. A gap means no answer was verified for that reading.</p>
    <div className="reading-actions comparison-practice">
      <Button variant="secondary" onClick={() => { setPractice(!practice); setShown([]); }}>
        {practice ? "Show all answers" : "Test yourself"}
      </Button>
      {practice && <p>Recall each approach, why it fits and what would change the choice.</p>}
    </div>
    <div className="design-table-scroll" role="region" aria-label="Design comparison table" tabIndex={0}>
      <table>
        <thead><tr>
          <th scope="col">Design question</th>
          {result.sources.map((source) => <th scope="col" key={source.id}>
            <Link className="evidence-link" href={"/sources/" + source.id} target="_blank" rel="noreferrer">
              {source.title} <ArrowUpRight size={14} aria-hidden />
            </Link>
          </th>)}
        </tr></thead>
        <tbody>{result.rows.map((row) =>
          <tr className="design-decision" key={row.question}>
            <th scope="row">{row.question}
              {practice && <button className="text-action" aria-expanded={shown.includes(row.question)}
                onClick={() => setShown(shown.includes(row.question)
                  ? shown.filter(q => q !== row.question) : [...shown, row.question])}>
                {shown.includes(row.question) ? "Hide answers" : "Check answers"}
              </button>}
            </th>
            {result.sources.map((source, sourceIndex) => {
              const cell = row.cells.find((entry) => entry.source === sourceIndex);
              return <td key={source.id}>
                <Link className="design-mobile-title" href={"/sources/" + source.id} target="_blank" rel="noreferrer">
                  {source.title} <ArrowUpRight size={14} aria-hidden />
                </Link>
                {practice && !shown.includes(row.question) ? <span className="design-gap">Answer hidden</span> : cell ? <>
                {scopeLabels[cell.scope] && <small>{scopeLabels[cell.scope]}</small>}
                <p className="design-mechanism source-quote">{cell.mechanism}</p>
                {cell.rationale && <p className="source-quote"><strong>Stated reason</strong> {cell.rationale}</p>}
                {cell.tradeoff && <p className="source-quote"><strong>Trade-off</strong> {cell.tradeoff}</p>}
                {cell.evidence.filter(({ quote }) => ![cell.mechanism, cell.rationale, cell.tradeoff].includes(quote))
                  .map(({ quote, ordinal }) => <p className="source-quote" key={ordinal + quote}><strong>Context</strong> {quote}</p>)}
                <details>
                  <summary>Source evidence</summary>
                  {cell.evidence.map((citation) => <blockquote key={citation.ordinal + citation.quote}>
                    <p>{citation.quote}</p>
                    <Link className="evidence-link" target="_blank" rel="noreferrer"
                      href={"/sources/" + source.id + "#passage-" + citation.ordinal}>
                      {source.kind === "pdf" ? "Page " + citation.page
                        : citation.page === null ? "Open note" : "Passage " + (citation.ordinal + 1)}
                      <ArrowUpRight size={14} aria-hidden />
                    </Link>
                  </blockquote>)}
                </details>
              </> : <span className="design-gap">No supported detail</span>}</td>;
            })}
          </tr>)}
        </tbody>
      </table>
    </div>
  </section>;
}

function ComparisonForm({ me, readings, focus }: { me: Me; readings: Readings; focus?: string }) {
  const { sources, max_sources: limit } = readings;
  const today = sources.filter((source) => source.studied_today);
  const [selected, setSelected] = useState(() => {
    const focal = sources.find((source) => source.id === focus);
    return [...new Set([...(focal ? [focal.id] : []), ...today.map((source) => source.id)])].slice(0, limit);
  });
  const [filter, setFilter] = useState("");
  const [result, setResult] = useState<Result | null>(null);
  const { busy, run, error } = useAction();
  const enabled = me.ai_processing && me.brief_provider === me.formatter_provider;
  const provider = me.formatter_name;
  const visible = sources.filter((source) => source.title.toLowerCase().includes(filter.trim().toLowerCase()));

  if (sources.length < 2) return <section className="reading-empty">
    <h2>Add two readings to compare</h2>
    <p>Choose readings that describe the same design problem or component.</p>
    <Action href="/knowledge/new">Add source</Action>
  </section>;

  return <>
    <form className="reading-card design-picker" onSubmit={(event) => {
      event.preventDefault();
      if (!enabled || selected.length < 2) return;
      void run(async () => {
        setResult(null);
        setResult(await api<Result>("/reading/comparison", "POST", { source_ids: selected }, me.id));
      });
    }}>
      <div className="design-picker-heading">
        <h2>Readings to compare</h2>
        <p>{selected.length} of {limit} selected</p>
      </div>
      {today.length > limit && <p>There are {today.length} readings from today. Compare up to {limit} at a time.</p>}
      <label htmlFor="design-reading-filter">Find a reading</label>
      <input id="design-reading-filter" type="search" value={filter} onChange={(event) => setFilter(event.target.value)} />
      <fieldset className="design-reading-list" disabled={busy}>
        <legend className="sr-only">Select at least two readings</legend>
        {visible.length ? visible.map((source) => {
          const checked = selected.includes(source.id);
          return <label className="check" key={source.id}>
            <input type="checkbox" checked={checked} disabled={!checked && selected.length >= limit}
              onChange={() => {
                setSelected(checked ? selected.filter((id) => id !== source.id) : [...selected, source.id]);
                setResult(null);
              }} />
            <span>{source.title}
              <small>{sourceKinds[source.kind]}{source.studied_today && " · Added or reviewed today"}</small>
            </span>
          </label>;
        }) : <p>No matching readings.</p>}
      </fieldset>
      <div className="reading-actions">
        <Button type="submit" disabled={busy || !enabled || selected.length < 2}>
          <Columns2 size={17} aria-hidden /> Compare selected readings
        </Button>
        {enabled ? <p className="design-comparison-note">Sends the selected readings’ text to {provider}.</p>
          : <Link className="evidence-link" href="/settings#formatter">Enable {provider} in Settings</Link>}
      </div>
      {busy && <p role="status">Reading the selected sources and checking the evidence. Long readings may take a few minutes.</p>}
      {error}
    </form>
    {enabled && result && <DesignComparison result={result} />}
  </>;
}

export function KnowledgeComparison({ me, focus }: { me: Me; focus?: string }) {
  const { value, ...state } = useResource<Readings>("/reading/comparison/sources", me.id);
  return <>
    <Link className="reading-back" href="/revision"><ArrowLeft size={16} aria-hidden /> Revision</Link>
    <PageHeading title="Compare designs">
      See how your readings solve the same design problems and when each approach fits.
    </PageHeading>
    {value ? <ComparisonForm key={focus ?? "today"} me={me} readings={value} focus={focus} /> : <Waiting {...state} />}
  </>;
}
