"use client";
import { useEffect, useRef, useState } from "react";
import { Action, Panel, Title } from "../common";
import { Button } from "../ui/button";
import {
  api,
  date,
  Me,
  practiceLabels,
  Session,
  useAction,
  useResource,
  Waiting,
} from "./client";
import { EvidencePassages } from "./connections";

type Rating = "Again" | "Hard" | "Good" | "Easy";
type Change = "save" | "pause" | "resume" | "reveal" | "miss";

export function Studio({ id, me }: { id: string; me: Me }) {
  const resource = useResource<Session>("/sessions/" + id, me.id);
  const s = resource.value;
  if (!s) return <Waiting {...resource} />;
  if (s.status === "complete")
    return (
      <>
        <Title category="Daily practice" title="Session complete" />
        <Action href={"/revision/session/" + id + "/results"}>
          View results
        </Action>
      </>
    );
  return (
    <Question
      key={[s.id, s.cursor, s.version].join("/")}
      s={s}
      me={me}
      update={resource.setValue}
      reload={resource.retry}
    />
  );
}

function Question({
  me,
  s,
  update,
  reload,
}: {
  me: Me;
  s: Session;
  update: (s: Session) => void;
  reload: () => void;
}) {
  const q = s.question!;
  const endpoint = "/sessions/" + s.id;
  const storage = ["recallshift", me.id, s.id, s.cursor, s.version].join(":");
  const [answer, setAnswer] = useState(
    () => localStorage.getItem(storage) ?? s.answer,
  );
  const [pending, setPending] = useState<{
    key: string;
    rating: Rating;
    recalled_points?: number[];
  } | null>(() => {
    try {
      return JSON.parse(localStorage.getItem(storage + ":rating") || "null");
    } catch {
      return null;
    }
  });
  const { busy, run, error } = useAction();
  const [checked, setChecked] = useState<number[]>(pending?.recalled_points ?? []);
  const [localSaved, setLocalSaved] = useState(answer !== s.answer);
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    heading.current?.focus({ preventScroll: true });
  }, []);
  useEffect(() => {
    const prefix = ["recallshift", me.id, s.id].join(":") + ":";
    for (const key of Object.keys(localStorage)) {
      if (
        key.startsWith(prefix) &&
        key !== storage &&
        key !== storage + ":rating"
      ) {
        localStorage.removeItem(key);
      }
    }
  }, [me.id, s.id, storage]);
  async function change(action: Change) {
    const saved = await api<Session>(
      endpoint + "/draft",
      "PATCH",
      { action, answer, cursor: s.cursor, version: s.version },
      me.id,
    );
    localStorage.removeItem(storage);
    if (action === "pause") location.assign("/dashboard");
    else update(saved);
  }
  async function rate(rating: Rating) {
    const intent = pending ?? { key: crypto.randomUUID(), rating, recalled_points: checked };
    setPending(intent);
    localStorage.setItem(storage + ":rating", JSON.stringify(intent));
    await api(
      endpoint + "/attempts",
      "POST",
      {
        ...intent,
        cursor: s.cursor,
        version: s.version,
        item_id: q.id,
        revision: q.revision,
        prompt_version: q.prompt_version,
      },
      me.id,
    );
    const next = await api<Session>(endpoint, "GET", undefined, me.id);
    localStorage.removeItem(storage);
    localStorage.removeItem(storage + ":rating");
    if (next.status === "complete")
      location.replace("/revision/session/" + s.id + "/results");
    else update(next);
  }
  const action = (value: Change) => void run(() => change(value));
  const recovery = error && (
    <>
      {error}
      <Button variant="quiet" onClick={reload}>
        Reload saved session
      </Button>
    </>
  );
  if (s.status === "paused")
    return (
      <>
        <Title category="Daily practice" title="Session paused" />
        <Panel title={q.title}>
          <p>Your answer was saved at {date(s.saved_at, me)}.</p>
          <Button disabled={busy} onClick={() => action("resume")}>
            Resume session
          </Button>
          {recovery}
        </Panel>
      </>
    );
  return (
    <>
      <div className="studiotop">
        <span>
          {practiceLabels[q.mode]} · {s.cursor + 1} of {s.total}
        </span>
        <Button
          variant="secondary"
          disabled={busy || !!pending}
          onClick={() => action("pause")}
        >
          Pause and save
        </Button>
      </div>
      <progress aria-label="Session progress" value={s.cursor} max={s.total} />
      <section className="studio" aria-busy={busy}>
        <p className="eyebrow">Unaided practice</p>
        <h1 ref={heading} tabIndex={-1}>
          {q.prompt}
        </h1>
        {!!q.contexts?.length && (
          <ol className="practice-contexts" aria-label="Practice contexts">
            {q.contexts.map((context, index) => <li key={index}>
              <strong>{context.title}</strong>
              <p>{context.prompt}</p>
            </li>)}
          </ol>
        )}
        {s.revealed ? (
          <>
            <h2>Your answer</h2>
            <p className="answer">{s.missed ? "Couldn’t recall" : s.answer}</p>
            <fieldset disabled={busy || !!pending || s.missed}>
              <legend>Which points did your answer include?</legend>
              {q.points.map((point, index) => <label className="check" key={index}>
                <input type="checkbox" checked={checked.includes(index)} onChange={(event) =>
                  setChecked(event.target.checked ? [...checked, index] : checked.filter((i) => i !== index))} />
                <span>{point.context && <strong>{point.context} · </strong>}{point.text}</span>
              </label>)}
            </fieldset>
            {q.evidence.length ? <EvidencePassages evidence={q.evidence} newTab /> : <details>
              <summary>Source · {q.title}{q.page && " · Page " + q.page}</summary>
              <p className="answer">{q.passage}</p>
              {q.source_id && q.ordinal !== null && (
                <a href={"/sources/" + q.source_id + "#passage-" + q.ordinal} target="_blank" rel="noreferrer">
                  Open source passage in a new tab
                </a>
              )}
            </details>}
            <fieldset disabled={busy}>
              <legend>{q.mode === "recall" ? "Self-rate your recall" : "Self-rate your answer"}</legend>
              <p>Choose Again if you missed a point. For a complete answer, choose Hard for effortful recall,
                Good for solid recall, or Easy for immediate recall.</p>
              <div className="links">
                {(["Again", "Hard", "Good", "Easy"] as const).map((r) => (
                  <Button
                    key={r}
                    variant="secondary"
                    disabled={
                      ((s.missed || checked.length < q.points.length) && r !== "Again" && !pending) ||
                      (!!pending && r !== pending.rating)
                    }
                    onClick={() => void run(() => rate(r))}
                  >
                    {pending?.rating === r ? "Retry " + r : r}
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
              maxLength={12000}
              rows={6}
              value={answer}
              disabled={busy}
              onChange={(e) => {
                const value = e.target.value;
                setAnswer(value);
                localStorage.setItem(storage, value);
                setLocalSaved(true);
              }}
            />
            <small role="status">
              {localSaved
                ? "Draft saved on this device."
                : "Server copy saved at " + date(s.saved_at, me) + "."}
            </small>
            <div className="links">
              <Button
                disabled={busy || !answer.trim()}
                onClick={() => action("reveal")}
              >
                Reveal reference
              </Button>
              <Button
                variant="secondary"
                disabled={busy}
                onClick={() => action("miss")}
              >
                Couldn’t recall
              </Button>
              <Button
                variant="quiet"
                disabled={busy || !localSaved}
                onClick={() => action("save")}
              >
                Save draft
              </Button>
            </div>
          </>
        )}
        {recovery}
      </section>
    </>
  );
}
