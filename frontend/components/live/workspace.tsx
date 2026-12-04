"use client";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { BookOpen } from "lucide-react";
import { Action, Contours, Panel, Title } from "../common";
import { Button } from "../ui/button";
import {
  api,
  Attempt,
  date,
  Me,
  Plan,
  practiceLabels,
  useAction,
  useResource,
  Waiting,
} from "./client";
import { Login, Settings } from "./account";
import { Capture, Library, Source } from "./notes";
import { Studio } from "./studio";
import { ConnectionDetail, Connections, ProposeConnection } from "./connections";

function Today({ me, planner }: { me: Me; planner: boolean }) {
  const { value: p, ...state } = useResource<Plan>("/revision/plan", me.id);
  const { retry } = state;
  const { busy, run, error } = useAction();
  const key = useRef("");
  const open = p?.session && p.session.status !== "complete" ? p.session : null;
  const nextDue = open ? null : p?.next_due;
  useEffect(() => {
    if (!nextDue) return;
    const due = Date.parse(nextDue);
    const refresh = () => { if (Date.now() >= due) retry(); };
    const timer = window.setTimeout(refresh, Math.min(2_147_483_647, Math.max(5000, due - Date.now())));
    window.addEventListener("focus", refresh);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("focus", refresh);
    };
  }, [nextDue, retry]);
  if (!p) return <Waiting {...state} />;
  const size = open ? open.total - open.cursor : p.items.length;
  const sessionPath = "/revision/session/" + p.session?.id;
  return (
    <>
      <Title
        category="Learning workspace"
        title={planner ? "Revision plan" : "Today’s revision"}
      />
      <section className="hero">
        <Contours />
        <div className="herocopy">
          <span className="heroeyebrow">Daily practice</span>
          <h2>
            {open
              ? "Continue your session"
              : size
                ? "Your revision is ready"
                : p.next_due
                  ? "You’re caught up"
                  : "Begin with a note"}
          </h2>
          <p>
            {size
              ? size +
                " question" +
                (size === 1 ? "" : "s") +
                " · About " +
                size +
                " min"
              : p.next_due
                ? "Next review " +
                  date(p.next_due, me) +
                  " (" +
                  me.timezone +
                  ")"
                : "Approve a question from a source to start automatic revision."}
          </p>
          {open ? (
            <Action href={sessionPath} variant="light">
              Resume revision
            </Action>
          ) : size ? (
            <Button
              variant="light"
              disabled={busy}
              onClick={() =>
                void run(async () => {
                  key.current ||= crypto.randomUUID();
                  const result = await api<{ id: string }>(
                    "/sessions",
                    "POST",
                    { key: key.current },
                    me.id,
                  );
                  location.assign("/revision/session/" + result.id);
                })
              }
            >
              {busy ? "Starting…" : "Start revision"}
            </Button>
          ) : p.session ? (
            <Action href={sessionPath + "/results"} variant="light">
              View results
            </Action>
          ) : (
            <Action href="/knowledge/new" variant="light">
              Add a private note
            </Action>
          )}
        </div>
      </section>
      {error}
      <div className="split">
        {!open && <Panel
          title="Queued for revision"
          action={<Link href="/knowledge">Open library</Link>}
        >
          {p.items.map((i) => (
            <div key={i.id} className="row">
              <span className="tile">
                <BookOpen size={19} />
              </span>
              <div className="grow">
                <strong>{i.title}</strong>
                <small>
                  {practiceLabels[i.mode]} · {i.reason}
                </small>
              </div>
            </div>
          ))}
          {!p.items.length && <p>No questions are due right now.</p>}
          {p.due_count > p.items.length && (
            <p>{p.due_count - p.items.length} more due after this queue.</p>
          )}
        </Panel>}
        <Panel title="How revision is scheduled">
          <p>
            Each rating sets the next review toward {Math.round(p.retention.target * 100)}% predicted recall.
            Your session budget is {p.budget} minutes.
          </p>
          {p.retention.reviews ? <p>
            In the past 30 days you recalled {p.retention.recalled} of {p.retention.reviews} questions
            {" "}({Math.round(100 * p.retention.recalled / p.retention.reviews)}%) after at least a day.
            {p.retention.mean_prediction !== null && <> The model predicted {Math.round(100 * p.retention.mean_prediction)}% on average at review time.</>}
            {p.retention.points > 0 && <> You marked {p.retention.recalled_points} of {p.retention.points} answer points recalled
              {" "}({Math.round(100 * p.retention.recalled_points / p.retention.points)}%).</>}
          </p> : <p>Your measured recall will appear after a review at least 24 hours after the previous attempt.</p>}
          <div className="links">
            <Link href="/settings">Adjust budget</Link>
            <Link href="/graph">Open knowledge graph</Link>
          </div>
        </Panel>
      </div>
    </>
  );
}

function History({ me, id }: { me: Me; id?: string }) {
  const [page, setPage] = useState(0);
  const { value: attempts, ...state } = useResource<Attempt[]>(
    "/history?offset=" + page * 100 + (id ? "&session_id=" + id : ""),
    me.id,
  );
  if (!attempts) return <Waiting {...state} />;
  return (
    <>
      <Title
        category="Daily practice"
        title={id ? "Session results" : "Review history"}
      >
        {id
          ? attempts.length + " completed · Self-rated " +
            (attempts.every((a) => a.practice_mode === "recall") ? "recall" : "practice")
          : "Your saved answers and their next review dates."}
      </Title>
      <Panel title="Recorded attempts">
        {!attempts.length && <p>No attempts on this page.</p>}
        {attempts.map((a) => (
          <details key={a.key}>
            <summary>
              {practiceLabels[a.practice_mode]} · {a.prompt} · {a.rating}
            </summary>
            <p>
              Reviewed {date(a.reviewed_at, me)} · Next due {date(a.due_at, me)}{" "}
              ({me.timezone})
            </p>
            <h3>Your answer</h3>
            <p className="answer">{a.missed ? "Couldn’t recall" : a.answer}</p>
            <h3>Reference answer</h3>
            <blockquote>{a.reference}</blockquote>
            {a.point_results && <>
              <p>{a.point_results.correct} of {a.point_results.total} answer points recalled.</p>
              {a.point_results.correct < a.point_results.total && <>
                <h3>Missed points</h3>
                <ul>{a.point_results.points.filter((point) => !point.recalled).map((point, i) =>
                  <li key={i}>{point.context && <strong>{point.context} · </strong>}{point.text}</li>)}</ul>
              </>}
            </>}
            <small>
              Self-rated · Reference revealed {date(a.revealed_at, me)} · Prompt
              v{a.prompt_version} · Rubric v{a.rubric_version}
              {!a.connection_id && " · Source v" + a.source_version} · {a.algorithm}
            </small>
            {a.connection_id ? <Link href={"/connections/" + a.connection_id}>Revisit connection and evidence</Link>
              : <Link href={"/sources/" + a.source_id + (a.chunk_ordinal === null ? "" : "#passage-" + a.chunk_ordinal)}>
                  Revisit source
                </Link>}
          </details>
        ))}
        <div className="links">
          {page > 0 && (
            <Button variant="secondary" onClick={() => setPage(page - 1)}>
              Previous attempts
            </Button>
          )}
          {attempts.length === 100 && (
            <Button variant="secondary" onClick={() => setPage(page + 1)}>
              More attempts
            </Button>
          )}
        </div>
      </Panel>
      <div className="links">
        <Action href="/dashboard" variant="secondary">
          Return to Today
        </Action>
      </div>
    </>
  );
}

function Private({ path }: { path: string }) {
  const { value: me, setValue: saveMe, ...state } = useResource<Me>("/me");
  useEffect(() => {
    const changed = (e: StorageEvent) => {
      if (e.key === "recallshift-account-change") location.replace("/login");
    };
    const restored = (e: PageTransitionEvent) => {
      if (e.persisted) location.reload();
    };
    window.addEventListener("storage", changed);
    window.addEventListener("pageshow", restored);
    return () => {
      window.removeEventListener("storage", changed);
      window.removeEventListener("pageshow", restored);
    };
  }, []);
  if (!me) return <Waiting {...state} />;
  if (path === "/knowledge/new") return <Capture me={me} />;
  if (path === "/knowledge") return <Library me={me} />;
  if (path === "/graph") return <Connections me={me} graph />;
  if (path === "/connections") return <Connections me={me} />;
  if (path === "/connections/new") return <ProposeConnection me={me} />;
  if (path.startsWith("/connections/")) return <ConnectionDetail id={path.split("/")[2]} me={me} />;
  if (path.startsWith("/sources/"))
    return <Source id={path.split("/")[2]} me={me} />;
  if (path === "/revision/history" || path.endsWith("/results"))
    return <History id={path.split("/")[3]} me={me} />;
  if (path.startsWith("/revision/session/"))
    return <Studio id={path.split("/")[3]} me={me} />;
  if (path === "/settings" || path === "/onboarding")
    return <Settings me={me} onboard={path === "/onboarding"} onSaved={saveMe} />;
  return <Today me={me} planner={path === "/revision"} />;
}

export function Workspace({ path }: { path: string }) {
  return path === "/login" ? <Login /> : <Private path={path} />;
}
