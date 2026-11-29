"use client";
import { useEffect, useRef } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import {
  Activity,
  BookOpen,
  Clock3,
  GitFork,
  Layers3,
  Play,
  CalendarDays,
} from "lucide-react";
import {
  prompts,
  concepts,
  sessionPath,
  resultPath,
  comparisonPath,
} from "../lib/content";
import { useWorkspace, change, type Rating } from "../lib/store";
import { Title, Panel, Action, Contours } from "./common";
import { Button } from "./ui/button";

const icons = [BookOpen, GitFork, Layers3];
function Queue() {
  const { answers } = useWorkspace();
  return (
    <div className="rows">
      {prompts.map((p, i) => {
        const Icon = icons[i];
        return (
          <div className="row" key={p.mode}>
            <span className={"tile tint" + i}>
              <Icon size={21} />
            </span>
            <div className="grow">
              <strong>{p.title}</strong>
              <small>{p.reason}</small>
            </div>
            <span className="chip">
              {answers[i] ? answers[i].rating : p.mode}
            </span>
          </div>
        );
      })}
    </div>
  );
}
function Start() {
  const s = useWorkspace();
  return (
    <Action
      variant="light"
      href={s.answers.length === 3 ? resultPath : sessionPath}
    >
      <Play size={15} fill="currentColor" />
      {s.answers.length === 3
        ? "View results"
        : s.draft || s.answers.length || s.revealed
          ? "Resume revision"
          : "Start revision"}
    </Action>
  );
}
export function Today({ planner = false }: { planner?: boolean }) {
  const s = useWorkspace(),
    left = prompts.slice(s.answers.length);
  return (
    <>
      <Title
        category={planner ? "Practice" : "Learning workspace"}
        title={planner ? "Revision plan" : "Today’s revision"}
      >
        {planner
          ? "Your practice budget and the reasons behind today’s queue."
          : "Practice what you remember, then test it in a new context."}
      </Title>
      <section className="hero">
        <Contours />
        <div className="herocopy">
          <span className="heroeyebrow">
            <span /> {left.length ? "Guided session" : "Session complete"}
          </span>
          <h2>Indexing trade-offs</h2>
          <p>
            <span>
              <Layers3 size={16} /> {left.length} prompts left
            </span>
            <span>
              <Clock3 size={16} /> {left.reduce((n, p) => n + p.minutes, 0)} min
              estimated
            </span>
          </p>
          <Start />
        </div>
      </section>
      <div className="split">
        <Panel
          title="Session queue"
          action={!planner && <Link href="/revision">View plan</Link>}
        >
          <Queue />
        </Panel>
        <Panel title={planner ? "Planning preferences" : "Practice mix"}>
          {planner ? (
            <>
              <p>
                Your daily budget is {s.budget} minutes. This sample uses one
                8-minute session.
              </p>
              <Action href="/settings" variant="secondary">
                Adjust budget
              </Action>
            </>
          ) : (
            <>
              <div className="mixbar" aria-hidden>
                <i />
                <i />
                <i />
              </div>
              <dl className="mix">
                {prompts.map((p, i) => (
                  <div key={p.mode}>
                    <dt>
                      <i className={"key k" + i} />
                      {p.mode}
                    </dt>
                    <dd>{p.minutes} min</dd>
                  </div>
                ))}
              </dl>
            </>
          )}
        </Panel>
      </div>
      {planner ? (
        <div className="links">
          <Action href="/revision/calendar" variant="secondary">
            <CalendarDays size={18} />
            Calendar
          </Action>
          <Action href="/revision/history" variant="secondary">
            Review history
          </Action>
        </div>
      ) : (
        <section className="connectionstrip">
          <span className="tile">
            <GitFork size={22} />
          </span>
          <div className="grow">
            <p className="eyebrow">Related comparison</p>
            <h2>One query, two index strategies</h2>
          </div>
          <Action variant="secondary" href={comparisonPath}>
            Compare indexes
          </Action>
        </section>
      )}
    </>
  );
}
export function Studio() {
  const s = useWorkspace(),
    router = useRouter(),
    i = s.answers.length,
    p = prompts[i],
    heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    heading.current?.focus();
  }, [i, s.revealed]);
  if (!p) return <Results />;
  function rate(r: Rating) {
    if (!s.revealed || (s.failed && r !== "Again")) return;
    change((x) =>
      x.answers.length !== i
        ? x
        : {
            ...x,
            answers: [
              ...x.answers,
              { answer: x.draft, rating: r, at: new Date().toISOString() },
            ],
            draft: "",
            revealed: false,
            failed: false,
          },
    );
    if (i === prompts.length - 1) router.push(resultPath);
  }
  return (
    <>
      <div className="studiotop">
        <span>
          {p.mode} · {i + 1} of {prompts.length}
        </span>
        <Action variant="quiet" href="/revision">
          Pause session
        </Action>
      </div>
      <progress value={i} max={prompts.length} aria-label="Completed prompts" />
      <article className="studio">
        <p className="eyebrow">{p.title}</p>
        <h1 tabIndex={-1} ref={heading}>
          {s.revealed ? "Compare your answer" : p.prompt}
        </h1>
        {s.revealed ? (
          <>
            <h2>Your answer</h2>
            <p className="answer">{s.draft || "Couldn’t recall this time."}</p>
            <h2>Reference answer</h2>
            <p>{p.rubric}</p>
            <div className="evidence">
              <BookOpen size={18} />
              <span>
                Index design notes · §{p.source + 1}
                <br />
                {concepts[p.source].summary}
              </span>
            </div>
            <fieldset>
              <legend>How well did you recall it?</legend>
              <div className="links">
                {(["Again", "Hard", "Good", "Easy"] as Rating[]).map((r) => (
                  <Button
                    key={r}
                    variant="secondary"
                    disabled={s.failed && r !== "Again"}
                    onClick={() => rate(r)}
                  >
                    {r}
                  </Button>
                ))}
              </div>
            </fieldset>
          </>
        ) : (
          <>
            <label htmlFor="answer">Your answer</label>
            <textarea
              id="answer"
              rows={5}
              value={s.draft}
              onChange={(e) => change((x) => ({ ...x, draft: e.target.value }))}
              placeholder="Explain it in your own words…"
            />
            <div className="links">
              <Button
                disabled={!s.draft.trim()}
                onClick={() => change((x) => ({ ...x, revealed: true }))}
              >
                Reveal reference
              </Button>
              <Button
                variant="quiet"
                onClick={() =>
                  change((x) => ({ ...x, failed: true, revealed: true }))
                }
              >
                Couldn’t recall
              </Button>
            </div>
            <small>Pausing keeps this draft in this browser.</small>
          </>
        )}
      </article>
    </>
  );
}
export function Results() {
  const { answers } = useWorkspace(),
    finished = answers.length === 3;
  const weak = answers.findIndex(
    (a) => a.rating === "Again" || a.rating === "Hard",
  );
  const followUp = [
    {
      title: "Rebuild the posting list",
      detail:
        "Start with how a term points to documents. Write out one posting list from memory before attempting the comparison again.",
      href: "/knowledge/inverted-index",
      action: "Inspect the mechanism",
    },
    {
      title: "Revisit the lookup trade-off",
      detail:
        "Your comparison needs another attempt. Explain which predicate fits each index, then check your reasoning against the source passages.",
      href: comparisonPath,
      action: "Review the comparison",
    },
    {
      title: "Reconsider the cost of another index",
      detail:
        "Your application attempt needs practice. Use the worked example to identify which writes each extra index creates.",
      href: "/knowledge/write-amplification",
      action: "Inspect the worked example",
    },
  ][weak];
  return (
    <>
      <Title
        category="Practice"
        title={finished ? "Session complete" : "Session results"}
      >
        {finished
          ? "Your self-ratings and the evidence behind your next review."
          : "Results appear as you finish prompts."}
      </Title>
      {followUp && (
        <Panel title={followUp.title}>
          <p>
            {prompts[weak].mode} was self-rated {answers[weak].rating}.{" "}
            {followUp.detail}
          </p>
          <Action href={followUp.href}>{followUp.action}</Action>
        </Panel>
      )}
      <Panel title={answers.length + " of 3 prompts completed"}>
        {answers.map((a, i) => (
          <details key={i}>
            <summary>
              {prompts[i].mode} · {prompts[i].title} <b>{a.rating}</b>
            </summary>
            <p>{a.answer || "Couldn’t recall."}</p>
            <p>{prompts[i].rubric}</p>
          </details>
        ))}
        <div className="links">
          <Action href={finished ? "/revision/history" : sessionPath}>
            {finished ? "Review history" : "Continue revision"}
          </Action>
          <Action variant="secondary" href="/dashboard">
            Today
          </Action>
        </div>
      </Panel>
    </>
  );
}
export function ProgressView({ history = false }: { history?: boolean }) {
  const s = useWorkspace();
  return (
    <>
      <Title
        category="Practice evidence"
        title={history ? "Review history" : "Learning progress"}
      >
        {history
          ? "Open an attempt to see the prompt, answer and self-rating."
          : "A single attempt is early evidence. Recall, connection and application are tracked separately."}
      </Title>
      {history ? (
        <Panel title="Recorded attempts">
          {s.answers.length === 0 ? (
            <p>Your first completed prompt will appear here.</p>
          ) : (
            s.answers.map((a, i) => (
              <details key={a.at}>
                <summary>
                  {prompts[i].title} <b>{a.rating}</b>
                </summary>
                <small>{new Date(a.at).toLocaleString()}</small>
                <p>{prompts[i].prompt}</p>
                <p>{a.answer || "Couldn’t recall."}</p>
              </details>
            ))
          )}
        </Panel>
      ) : (
        <div className="stats">
          {prompts.map((p, i) => (
            <section className="panel" key={p.mode}>
              <Activity size={20} />
              <h2>{p.mode}</h2>
              <strong className="number">{s.answers[i]?.rating || "—"}</strong>
              <p>{s.answers[i] ? "1 self-rated attempt" : "No attempts yet"}</p>
            </section>
          ))}
        </div>
      )}
      <div className="links">
        <Action href="/revision">Open revision plan</Action>
      </div>
    </>
  );
}
export function Calendar() {
  return (
    <>
      <Title category="Practice" title="Revision calendar">
        See the workload before choosing a session.
      </Title>
      <Panel title="Seven-day outlook">
        <div className="week">
          {["Today", "Day 2", "Day 3", "Day 4", "Day 5", "Day 6", "Day 7"].map(
            (v, i) => (
              <div key={v}>
                <strong>{v}</strong>
                <span>{i === 0 ? "3 planned" : "—"}</span>
              </div>
            ),
          )}
        </div>
        <p>
          Future dates depend on your reviews. This sample includes today’s
          plan.
        </p>
        <Action href="/revision">Open today’s plan</Action>
      </Panel>
    </>
  );
}
