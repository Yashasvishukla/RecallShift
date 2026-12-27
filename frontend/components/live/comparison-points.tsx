import Link from "next/link";
import { useState } from "react";
import { ArrowUpRight } from "lucide-react";
import type { SourceLabel } from "./reading";

type Witness = { source_id: string; ordinal: number; page: number; quote: string; situation?: string };
export type Point = {
  topic: string;
  facet: string;
  choices: { value: string; evidence: Witness[] }[];
  conflicts: string[];
};

function Finding({ point, sources, showTopic }: {
  point: Point; sources: Map<string, SourceLabel>; showTopic: boolean;
}) {
  const { facet, choices, conflicts } = point;
  const [open, setOpen] = useState(false);
  const covered = new Set(choices.flatMap(choice => choice.evidence.map(entry => entry.source_id)));
  const unresolved = new Set(conflicts);
  const missing = Array.from(sources.keys()).filter(id => !covered.has(id) && !unresolved.has(id));
  const titles = (ids: string[]) => ids.map(id => sources.get(id)?.title).join(", ");
  return <li>
    <details onToggle={event => setOpen(event.currentTarget.open)}>
      <summary>
        <span className="finding-label">{showTopic && <small>{point.topic}</small>}
          {facet === "TTL" ? "Time to live" : facet}
        </span>
        <span className="finding-options">
          {choices.map(({ value, evidence }) => <span className="finding-option" key={value}>
            <strong>{value}</strong>
            <span className="finding-count">{evidence.length} of {sources.size}</span>
            {evidence.length <= 2 ? <span>{evidence.map(row => [sources.get(row.source_id)?.title, row.situation]
              .filter(Boolean).join(" · ")).join(", ")}</span>
              : evidence.some(row => row.situation) && <span>See conditions in the evidence</span>}
          </span>)}
          {conflicts.length > 0 && <small>{conflicts.length} with conflicting values</small>}
          {missing.length > 0 && <small>{missing.length} with no clear detail</small>}
        </span>
        <span className="finding-link">Evidence</span>
      </summary>
      {open && <div className="finding-evidence">
        {choices.map(({ value, evidence }) => <div key={value}>
          <strong>{value}</strong>
          {evidence.map(({ source_id, ordinal, page, quote }) => {
            const source = sources.get(source_id)!;
            return <blockquote key={source_id}>
              <Link className="evidence-link" href={"/sources/" + source_id + "#passage-" + ordinal}
                target="_blank" rel="noreferrer" prefetch={false}>
                {source.title} · {source.kind === "pdf" ? "Page " + page : "Passage " + (ordinal + 1)}
                <ArrowUpRight size={14} aria-hidden />
              </Link>
              <p className="source-quote">{quote}</p>
            </blockquote>;
          })}
        </div>)}
        {conflicts.length > 0 && <p><strong>Multiple values, excluded from counts</strong> · {titles(conflicts)}</p>}
        {missing.length > 0 && <p><strong>No clear detail found</strong> · {titles(missing)}</p>}
      </div>}
    </details>
  </li>;
}

export function ComparisonPoints({ points, sources, showTopic = false }: {
  points: Point[]; sources: SourceLabel[]; showTopic?: boolean;
}) {
  const readings = new Map(sources.map(source => [source.id, source]));
  const sections = [
    { heading: "Key differences", points: points.filter(p => p.choices.length > 1) },
    { heading: "Shared choices", points: points.filter(p => p.choices.length === 1) },
  ];
  return <div className="comparison-points">
    {sections.map(section => section.points.length > 0 && <section key={section.heading}>
      <h3>{section.heading}</h3>
      <ul>{section.points.map(point => <Finding key={JSON.stringify([point.topic, point.facet])}
        point={point} sources={readings} showTopic={showTopic} />)}</ul>
    </section>)}
    <p className="design-comparison-note">Counts show how many readings state each choice. A missing detail leaves the question open.</p>
  </div>;
}
