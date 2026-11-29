"use client";
import { useRef, useState } from "react";
import Link from "next/link";
import { BookOpen } from "lucide-react";
import { Action, Panel, Title } from "../common";
import { Button } from "../ui/button";
import { api, date, Me, Note, useAction, useResource, Waiting } from "./client";

export function Capture({ me }: { me: Me }) {
  const key = useRef("");
  const { busy, run, error } = useAction();
  return (
    <>
      <Title category="Library" title="Add a private note">
        Save a passage you want to remember. You can approve a practice question
        next.
      </Title>
      <Panel title="Source passage">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const data = Object.fromEntries(new FormData(e.currentTarget));
            void run(async () => {
              key.current ||= crypto.randomUUID();
              const note = await api<Note>(
                "/sources",
                "POST",
                { ...data, id: key.current },
                me.id,
              );
              location.assign("/sources/" + note.id);
            });
          }}
        >
          <label htmlFor="title">Title</label>
          <input id="title" name="title" required maxLength={180} />
          <label htmlFor="passage">Passage</label>
          <textarea
            id="passage"
            name="passage"
            required
            rows={8}
            maxLength={32000}
          />
          {error}
          <Button disabled={busy}>{busy ? "Saving…" : "Save note"}</Button>
        </form>
      </Panel>
    </>
  );
}

export function Source({ me, id }: { me: Me; id: string }) {
  const {
    value: note,
    setValue,
    ...state
  } = useResource<Note>("/sources/" + id, me.id);
  const { busy, run, error } = useAction();
  if (!note) return <Waiting {...state} />;
  async function decide(decision: string, fields = {}) {
    const saved = await api<Note>(
      "/sources/" + id + "/decisions",
      "POST",
      { version: note!.version, decision, ...fields },
      me.id,
    );
    setValue(saved);
  }
  return (
    <>
      <Title category="Private note" title={note.title} />
      <Panel title="Original passage">
        <blockquote>{note.passage}</blockquote>
      </Panel>
      {note.decision === "pending" ? (
        <Panel title="Approve a recall question">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const fields = Object.fromEntries(new FormData(e.currentTarget));
              void run(() => decide("approved", fields));
            }}
          >
            <label htmlFor="prompt">Question</label>
            <input id="prompt" name="prompt" required maxLength={2000} />
            <label htmlFor="reference">Reference answer</label>
            <small>Quote the supporting text from your passage.</small>
            <textarea
              id="reference"
              name="reference"
              rows={4}
              required
              defaultValue={note.passage}
              maxLength={32000}
            />
            {error}
            <div className="links">
              <Button disabled={busy}>Approve for practice</Button>
              <Button
                type="button"
                variant="secondary"
                disabled={busy}
                onClick={() => void run(() => decide("rejected"))}
              >
                Reject
              </Button>
            </div>
          </form>
        </Panel>
      ) : (
        <Panel
          title={
            note.decision === "approved"
              ? "Approved for practice"
              : "Question rejected"
          }
        >
          {note.prompt && (
            <>
              <h3>{note.prompt}</h3>
              <blockquote>{note.reference}</blockquote>
            </>
          )}
          {note.due_at && (
            <p>
              Due {date(note.due_at, me)} ({me.timezone})
            </p>
          )}
          <Action href={note.prompt ? "/revision" : "/knowledge"}>
            {note.prompt ? "Open revision plan" : "Return to library"}
          </Action>
        </Panel>
      )}
    </>
  );
}

export function Library({ me }: { me: Me }) {
  const [page, setPage] = useState(0);
  const { value: notes, ...state } = useResource<
    Pick<Note, "id" | "title" | "decision">[]
  >("/sources?offset=" + page * 50, me.id);
  return (
    <>
      <Title category="Private sources" title="Your library" />
      <Panel
        title="Saved notes"
        action={<Link href="/knowledge/new">Add a note</Link>}
      >
        {!notes ? (
          <Waiting {...state} />
        ) : (
          <>
            {!notes.length && (
              <p>
                {page
                  ? "End of your library."
                  : "Save your first passage to build a recall question."}
              </p>
            )}
            {notes.map((n) => (
              <Link className="row" key={n.id} href={"/sources/" + n.id}>
                <span className="tile">
                  <BookOpen size={18} />
                </span>
                <span className="grow">
                  <strong>{n.title}</strong>
                  <small>
                    {n.decision === "pending"
                      ? "Awaiting your approval"
                      : n.decision}
                  </small>
                </span>
              </Link>
            ))}
            <div className="links">
              {page > 0 && (
                <Button variant="secondary" onClick={() => setPage(page - 1)}>
                  Previous notes
                </Button>
              )}
              {notes.length === 50 && (
                <Button variant="secondary" onClick={() => setPage(page + 1)}>
                  More notes
                </Button>
              )}
            </div>
          </>
        )}
      </Panel>
    </>
  );
}
