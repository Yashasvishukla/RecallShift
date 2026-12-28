"use client";
import Link from "next/link";
import { useState } from "react";
import {
  ArrowLeftRight,
  ArrowUpRight,
  ChevronDown,
  Workflow,
  ChartNoAxesCombined,
  Scale,
  Play,
  FileText,
  BookOpen,
  Globe,
  Database,
  Network,
  Cable,
  Check,
  Layers,
  ChevronsUpDown,
  RotateCcw,
} from "lucide-react";
import type { SourceLabel } from "./reading";
import { Button } from "../ui/button";
import { useResource, Waiting, type Me } from "./client";
import { Landscape } from "./landscape";
import type { Pair } from "./paired-use";

type Citation = {
  ordinal: number;
  page: number | null;
  start_pos: number;
  end_pos: number;
  quote: string;
};
type Source = SourceLabel & { profile: Record<string, Citation> };
type Witness = Citation & {
  source_id: string;
  situation: string;
  statement: string;
  label: string | null;
  explanation: string;
  limit?: Citation;
};
type Point = {
  topic: string;
  facet: string;
  coverage: number;
  choices: { value: string; evidence: Witness[] }[];
  conflicts: string[];
};
export type PairData = { sources: [Source, Source]; points: Point[] };
type Systems = [SourceLabel, SourceLabel];
export function Mark({ name }: { name: string }) {
  const Icon =
    name === "kafka"
      ? Network
      : name === "cdn"
        ? Globe
        : name === "sockets"
          ? Cable
          : Database;
  return (
    <span aria-hidden className={"techmark " + name}>
      {name === "redis" ? (
        <svg viewBox="0 0 36 36" width="32">
          {[21, 15, 9].map((y) => (
            <g key={y} transform={"translate(0," + y + ")"}>
              <path fill="#b1281f" d="M2 0v4l16 7 16 -7v-4Z" />
              <path fill="#ee4435" d="M2 0l16 -7 16 7 -16 7Z" />
            </g>
          ))}
          <path
            fill="white"
            d="M8 9l5 -2 4 2 -4 2Zm10 2 8 -3 -2 4ZM17 5h4l-2 2Z"
          />
        </svg>
      ) : name === "kafka" ? (
        <svg
          width="31"
          viewBox="0 0 32 34"
          fill="none"
          stroke="currentColor"
          strokeWidth="2.7"
        >
          <path d="M11 9V25M11 17L23 10M11 17L23 24" />
          {[
            [11, 5, 3.5],
            [11, 29, 3.5],
            [24, 10, 3.6],
            [24, 24, 3.6],
            [11, 17, 5],
          ].map(([x, y, r]) => (
            <circle key={x + "-" + y} cx={x} cy={y} r={r} fill="white" />
          ))}
        </svg>
      ) : name === "elastic" ? (
        <svg viewBox="0 0 32 32" width="31">
          <path fill="#2db5a9" d="M3 10a14 14 0 0 1 26 0Z" />
          <path fill="#efb736" d="M3 22a14 14 0 0 0 26 0Z" />
          <rect x="2" y="12" width="21" height="8" rx="4" fill="#285378" />
        </svg>
      ) : (
        <Icon size={25} />
      )}
    </span>
  );
}
function Picker({
  index,
  systems,
  options,
  select,
}: {
  index: number;
  systems: Systems;
  options: SourceLabel[];
  select: (id: string) => void;
}) {
  const d = systems[index],
    Icon = d.kind === "url" ? Globe : d.kind === "pdf" ? BookOpen : FileText;
  return (
    <label className={"picker " + (index ? "violet" : "jade")}>
      <Landscape right={!!index} />
      <span className="appicon">
        <Icon size={24} aria-hidden />
      </span>
      <span className="picktitle">
        <strong title={d.title}>{d.title}</strong>
        <ChevronDown size={21} />
      </span>
      <span className="picksub">
        {index ? "Second" : "First"} design ·{" "}
        {d.kind === "pdf" ? "PDF" : d.kind === "url" ? "Article" : "Note"}
      </span>
      <select
        aria-label={index ? "Second design" : "First design"}
        value={d.id}
        onChange={(e) => select(e.target.value)}
      >
        {options
          .filter((s) => s.id !== systems[1 - index].id)
          .map((item) => (
            <option key={item.id} value={item.id}>
              {item.title}
            </option>
          ))}
      </select>
    </label>
  );
}
function Name({ i, source }: { i: number; source: SourceLabel }) {
  return (
    <span className="sysname">
      <i className={i ? "violet" : "jade"} />
      {source.title}
    </span>
  );
}
function Cite({ item, source }: { item: Citation; source: SourceLabel }) {
  const label =
    source.kind === "pdf"
      ? "Page " + item.page
      : "Passage " + (item.ordinal + 1);
  const ref = [item.ordinal, item.start_pos, item.end_pos].join("-");
  return (
    <Link
      target="_blank"
      rel="noreferrer"
      prefetch={false}
      className="citation"
      aria-label={label + " · " + source.title}
      href={
        "/sources/" +
        source.id +
        "?highlight=" +
        ref +
        "#passage-" +
        item.ordinal
      }
    >
      {label}
      <ArrowUpRight size={14} aria-hidden />
    </Link>
  );
}
function cell(p: Point, id: string) {
  for (const choice of p.choices) {
    const item = choice.evidence.find((row) => row.source_id === id);
    if (item) return { value: choice.value, item };
  }
}
function Header({ sources, label }: { sources: Systems; label: string }) {
  return (
    <div className="matrixline headings">
      <span>{label}</span>
      {sources.map((d, i) => (
        <Name source={d} i={i} key={d.id} />
      ))}
    </div>
  );
}
function Facet({
  point,
  sources,
  expanded,
  toggle,
  first,
  solo,
}: {
  point: Point;
  sources: Systems;
  expanded: boolean;
  toggle: () => void;
  first: boolean;
  solo: boolean;
}) {
  const { topic, facet } = point;
  const label = facet === "TTL" ? "Time to live" : facet;
  return (
    <article className={"techrow " + (expanded ? "expanded" : "")}>
      <div className="matrixline">
        <h3>
          {first && (
            <Mark
              name={
                topic.toLowerCase() === "websocket"
                  ? "sockets"
                  : topic.toLowerCase().replace("elasticsearch", "elastic")
              }
            />
          )}
          <span>
            {first ? topic : label}
            <small>
              {first ? label + " · " : ""}
              {point.coverage < 2
                ? "Partial"
                : point.choices.length === 1
                  ? "Same choice"
                  : "Different"}
            </small>
          </span>
        </h3>
        {sources.map((d, j) => {
          const entry = cell(point, d.id);
          return (
            <div className="cell" key={d.id}>
              <Name source={d} i={j} />
              {entry ? (
                <>
                  <strong>{entry.value}</strong>
                  {(first || solo) && <p>{entry.item.quote}</p>}
                </>
              ) : (
                <p>
                  {point.conflicts.includes(d.id)
                    ? "Conflicting values"
                    : "No supported detail"}
                </p>
              )}
            </div>
          );
        })}
        <button
          aria-label={
            (expanded ? "Hide " : "Show ") + topic + " " + label + " evidence"
          }
          aria-expanded={expanded}
          onClick={toggle}
          className="disclose"
        >
          <ChevronDown size={19} />
        </button>
      </div>
      {expanded && (
        <div className="matrixline costs">
          <h3>Evidence</h3>
          {sources.map((d, i) => {
            const entry = cell(point, d.id);
            if (!entry)
              return (
                <div key={d.id} className="cell">
                  <Name source={d} i={i} />
                  <p>Check the original reading.</p>
                  <Link href={"/sources/" + d.id}>Open source</Link>
                </div>
              );
            const { item } = entry;
            return (
              <div key={d.id} className="cell">
                <Name source={d} i={i} />
                {!first && !solo && <p>{item.quote}</p>}
                {item.explanation ? (
                  <p>
                    <b>{item.label}</b> · {item.explanation}
                  </p>
                ) : (
                  <p>No separate reason stated in this excerpt.</p>
                )}
                <Cite source={d} item={item} />
                {item.limit && (
                  <>
                    <p>
                      <b>Limit</b> · {item.limit.quote}
                    </p>
                    <Cite source={d} item={item.limit} />
                  </>
                )}
              </div>
            );
          })}
        </div>
      )}
    </article>
  );
}
const tabs = [
  ["Technologies", Layers],
  ["Workload", ChartNoAxesCombined],
  ["Trade-offs", Scale],
  ["Settings", Workflow],
] as const;
const primary = ["Role", "Workload", "Delivery method"];
const rank = (p: Point) => (p.coverage < 2 ? 10 : 0);
function Results({ data }: { data: PairData }) {
  const { sources, points } = data;
  const [view, setView] = useState(0),
    [opened, expand] = useState<Point[]>([]),
    [practice, study] = useState(false);
  const [step, next] = useState(0),
    [shown, reveal] = useState(false);
  const [queue, queueCards] = useState<Point[]>([]),
    [weak, revisit] = useState<Point[]>([]);
  const topics = Array.from(new Set(points.map((p) => p.topic)));
  const sorted = topics.map((t) =>
    points
      .filter((p) => p.topic === t)
      .sort(
        (a, b) =>
          rank(a) +
            (primary.includes(a.facet) ? primary.indexOf(a.facet) : 3) -
            (rank(b) +
              (primary.includes(b.facet) ? primary.indexOf(b.facet) : 3)) ||
          b.choices.length - a.choices.length,
      ),
  );
  const shared = sorted.filter((group) =>
    sources.every((s) => group.some((p) => cell(p, s.id))),
  );
  const remaining = sorted.filter((group) => !shared.includes(group));
  const cards = shared.flat().filter((p) => p.coverage === 2);
  const settings = sorted
    .map((g) => g.filter((p) => !primary.includes(p.facet)))
    .filter((g) => g.length);
  const card = queue[step];
  function begin(items: Point[]) {
    queueCards(items);
    revisit([]);
    next(0);
    reveal(false);
    study(true);
  }
  function groups(list: Point[][], heading: string) {
    const rows = list.flat(),
      all = rows.every((p) => opened.includes(p));
    return (
      !!list.length && (
        <section>
          <div className="sectionhead">
            <h2>
              {heading}
              <span className="count">{list.length}</span>
            </h2>
            <button
              onClick={() =>
                expand(
                  all
                    ? opened.filter((p) => !rows.includes(p))
                    : [...new Set([...opened, ...rows])],
                )
              }
            >
              <ChevronsUpDown size={16} />
              {all ? "Collapse all" : "Expand all"}
            </button>
          </div>
          <div className="matrix">
            <Header sources={sources} label="Technology" />
            {list.map((group) => (
              <section
                className="techgroup"
                aria-label={group[0].topic}
                key={group[0].topic}
              >
                {group.map(
                  (p, i) =>
                    (!i || opened.includes(group[0])) && (
                      <Facet
                        point={p}
                        sources={sources}
                        first={!i}
                        solo={false}
                        key={p.facet}
                        expanded={opened.includes(p)}
                        toggle={() =>
                          expand(
                            opened.includes(p)
                              ? opened.filter((t) =>
                                  i ? t !== p : !group.includes(t),
                                )
                              : [...opened, p],
                          )
                        }
                      />
                    ),
                )}
              </section>
            ))}
          </div>
        </section>
      )
    );
  }
  return (
    <>
      <div className="viewbar">
        <div className="views" role="group" aria-label="Comparison view">
          {tabs.map(([label, Icon], i) => (
            <button
              key={label}
              aria-pressed={!practice && view === i}
              onClick={() => {
                study(false);
                setView(i);
              }}
            >
              <Icon size={17} />
              {label}
            </button>
          ))}
        </div>
        {!!cards.length && (
          <Button
            variant={practice ? "secondary" : "default"}
            onClick={() => (practice ? study(false) : begin(cards))}
          >
            <Play size={14} fill="currentColor" />
            {practice ? "End practice" : "Practice"}
          </Button>
        )}
      </div>
      {practice ? (
        <section className="pair-practice reading-card" aria-live="polite">
          {card ? (
            <>
              <small>
                Recall · {step + 1} of {queue.length}
              </small>
              <h2>
                {card.topic} · {card.facet}
              </h2>
              <p>Explain each choice and why it fits the workload.</p>
              {shown ? (
                <div className="matrix">
                  <Header sources={sources} label="Compare" />
                  <Facet
                    first
                    solo
                    point={card}
                    sources={sources}
                    expanded={opened.includes(card)}
                    toggle={() => expand(opened.includes(card) ? [] : [card])}
                  />
                </div>
              ) : (
                <div className="reading-actions">
                  <Button onClick={() => reveal(true)}>
                    Reveal comparison
                  </Button>
                </div>
              )}
              {shown && (
                <div className="reading-actions">
                  <Button
                    variant="secondary"
                    onClick={() => {
                      revisit([...weak, card]);
                      reveal(false);
                      next(step + 1);
                    }}
                  >
                    Review again
                  </Button>
                  <Button
                    onClick={() => {
                      reveal(false);
                      next(step + 1);
                    }}
                  >
                    <Check size={16} />
                    Got it
                  </Button>
                </div>
              )}
            </>
          ) : (
            <>
              <h2>Round complete</h2>
              <p>
                {queue.length} reviewed · {weak.length} to revisit. Self-checks
                don’t change your schedule.
              </p>
              <div className="reading-actions">
                {!!weak.length && (
                  <Button onClick={() => begin(weak)}>
                    <RotateCcw size={16} />
                    Retry {weak.length}
                  </Button>
                )}
                <Button variant="secondary" onClick={() => study(false)}>
                  Back to comparison
                </Button>
              </div>
            </>
          )}
        </section>
      ) : view === 0 ? (
        <>
          {!shared.length && (
            <div className="reading-card">
              <h2>No shared choices to compare yet</h2>
              <p>
                Check workload excerpts or choose two readings that describe the
                same component.
              </p>
            </div>
          )}
          {groups(shared, "Shared technologies")}
          {groups(remaining, "One-sided or unresolved")}
        </>
      ) : view === 3 ? (
        <>
          {groups(settings, "Implementation settings")}
          {!settings.length && <p>No supported settings in these readings.</p>}
        </>
      ) : (
        <div className="matrix facts">
          <Header sources={sources} label={tabs[view][0]} />
          {(view === 1
            ? ["System purpose", "Workload", "When it fits"]
            : ["Consistency", "Scaling", "Failure & recovery", "Trade-offs"]
          ).map((field) => (
            <section className="matrixline" key={field}>
              <h3>{field}</h3>
              {sources.map((d, j) => {
                const item = d.profile[field];
                return (
                  <div className="cell" key={d.id}>
                    <Name source={d} i={j} />
                    {item ? (
                      <>
                        <p>{item.quote}</p>
                        <Cite source={d} item={item} />
                      </>
                    ) : (
                      <p>No matching excerpt</p>
                    )}
                  </div>
                );
              })}
            </section>
          ))}
        </div>
      )}
      {!practice && (
        <small className="pairnote">
          {view === 1 || view === 2
            ? "These are matching excerpts from the readings. Check their context before applying a design."
            : "Expand a row for reasons, limits and original passages. Missing evidence does not imply a technology is absent."}
        </small>
      )}
    </>
  );
}
function FetchPair({ me, systems }: { me: Me; systems: Systems }) {
  const { value, ...state } = useResource<PairData>(
    "/reading/comparison/designs?left=" +
      systems[0].id +
      "&right=" +
      systems[1].id,
    me.id,
  );
  return value ? <Results data={value} /> : <Waiting {...state} />;
}
export function PairChooser({
  options,
  initial,
  me,
  preview,
}: {
  options: SourceLabel[];
  initial: Systems;
  me: Me;
  preview?: (pair: Systems) => PairData;
}) {
  const [pair, update] = useState(initial);
  function set(items: Systems) {
    update(items);
    if (!preview)
      window.history.replaceState(
        null,
        "",
        "/revision/compare?source=" + items[0].id + "&peer=" + items[1].id,
      );
  }
  const [a, b] = pair;
  const key = a.id + ":" + b.id;
  return (
    <div className="systems">
      <div className="pickers">
        <Picker
          index={0}
          systems={pair}
          options={options}
          select={(id) => set([options.find((s) => s.id === id)!, b])}
        />
        <button
          className="swap"
          aria-label="Swap designs"
          onClick={() => set([b, a])}
        >
          <ArrowLeftRight size={19} />
        </button>
        <Picker
          index={1}
          systems={pair}
          options={options}
          select={(id) => set([a, options.find((s) => s.id === id)!])}
        />
      </div>
      {preview ? (
        <Results key={key} data={preview(pair)} />
      ) : (
        <FetchPair key={key} systems={pair} me={me} />
      )}
    </div>
  );
}
export function LivePair({
  me,
  focus,
  peer,
  options,
}: {
  me: Me;
  focus?: string;
  peer?: string;
  options: SourceLabel[];
}) {
  const { value, error, retry } = useResource<{
    pair: Pair | null;
    indexing: boolean;
  }>("/reading/comparison/pair" + (focus ? "?source=" + focus : ""), me.id);

  if (!value && !peer && !error) return <Waiting error={error} retry={retry} />;
  const left =
    options.find((s) => s.id === (focus || value?.pair?.sides[0].source.id)) ||
    options[0];
  const right =
    options.find(
      (s) => s.id === (peer || value?.pair?.sides[1].source.id) && s !== left,
    ) ?? options.find((s) => s !== left)!;
  if ((focus && left.id !== focus) || (peer && right.id !== peer))
    return (
      <p role="alert">
        One of these readings is unavailable.{" "}
        <Link href="/revision/compare">Choose another pair</Link>
      </p>
    );
  return (
    <>
      {error && !peer && (
        <small>Automatic pairing unavailable. Select two readings below.</small>
      )}
      <PairChooser options={options} initial={[left, right]} me={me} />
    </>
  );
}
