"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { Action, Panel, Title } from "../common";
import { Button } from "../ui/button";
import {
  Attempt,
  date,
  Me,
  practiceLabels,
  useResource,
  Waiting,
} from "./client";
import { Login, Settings } from "./account";
import { Capture, Library, Source } from "./notes";
import { ReadingQueue } from "./reading";
import { Calendar } from "./calendar";
import { KnowledgeComparison } from "./knowledge-comparison";
import { ComparisonInbox } from "./insights";
import { SourceGraph } from "./source-graph";
import { ConnectionDetail, Connections, ProposeConnection } from "./connections";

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
          Return to Revision
        </Action>
      </div>
    </>
  );
}

type WorkspaceLocation = { path: string; focus?: string; peer?: string; day?: string; topic?: string };

function Private({ path, focus, peer, day, topic }: WorkspaceLocation) {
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
  if (path === "/calendar") return <Calendar me={me} selectedDay={day} key={day} />;
  if (path === "/graph") return <SourceGraph key={focus ?? "topic:" + (topic ?? "")} me={me} focus={focus} topic={topic} />;
  if (path === "/insights") return <ComparisonInbox me={me} />;
  if (path === "/connections") return <Connections me={me} />;
  if (path === "/connections/new") return <ProposeConnection me={me} />;
  if (path.startsWith("/connections/")) return <ConnectionDetail id={path.split("/")[2]} me={me} />;
  if (path.startsWith("/sources/"))
    return <Source id={path.split("/")[2]} me={me} />;
  if (path === "/revision/compare") return <KnowledgeComparison me={me} focus={focus} peer={peer} />;
  if (path.startsWith("/revision/read/")) return <Source id={path.split("/")[3]} me={me} revision />;
  if (path === "/revision/history" || path.endsWith("/results"))
    return <History id={path.split("/")[3]} me={me} />;
  if (path === "/settings" || path === "/onboarding")
    return <Settings me={me} onboard={path === "/onboarding"} onSaved={saveMe} />;
  return <ReadingQueue me={me} dashboard={path === "/dashboard"} />;
}

export function Workspace(location: WorkspaceLocation) {
  return location.path === "/login" ? <Login /> : <Private {...location} />;
}
