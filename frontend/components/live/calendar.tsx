"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type CSSProperties, type DragEvent } from "react";
import { ChevronLeft, ChevronRight, Clock, CalendarDays } from "lucide-react";
import { Action } from "../common";
import { Button } from "../ui/button";
import { api, date, localDateISO, Me, useResource, Waiting } from "./client";
import { PageHeading, SourceLabel } from "./reading";

type Slot = SourceLabel & { starts_at: string; starts_local: string; version: number; overdue: boolean };
type CalendarData = { items: Slot[]; earlier_overdue: Slot[]; timezone: string; duration_minutes: number };
const DAY_MINUTES = 24 * 60;
const STEP = 15;
const MINUTE_PX = 2;

function dayAt(value: string) {
  return new Date(value + "T12:00:00Z");
}

function shiftDay(value: string, count: number) {
  const result = dayAt(value);
  result.setUTCDate(result.getUTCDate() + count);
  return result.toISOString().slice(0, 10);
}

function weekOf(value: string) {
  return shiftDay(value, -((dayAt(value).getUTCDay() + 6) % 7));
}

function minuteOf(time: string) {
  const [hour, minute] = time.split(":").map(Number);
  return 60 * hour + minute;
}

function wallTime(minute: number) {
  return String(Math.floor(minute / 60)).padStart(2, "0") + ":" + String(minute % 60).padStart(2, "0");
}

const weekLabel = new Intl.DateTimeFormat(undefined, { month: "long", day: "numeric", year: "numeric", timeZone: "UTC" });
const weekdayLabel = new Intl.DateTimeFormat(undefined, { weekday: "short", timeZone: "UTC" });
const hourLabel = new Intl.DateTimeFormat(undefined, { hour: "numeric", timeZone: "UTC" });

function placeEvents(events: Slot[]) {
  const positions: { slot: Slot; minute: number; column: number; columns: number }[] = [];
  let group: typeof positions = [];
  let until = -1;
  for (const slot of events) {
    const minute = minuteOf(slot.starts_local.slice(11));
    if (minute >= until) group = [];
    const entry = { slot, minute, column: group.length, columns: 1 };
    group.push(entry);
    group.forEach((position) => { position.columns = group.length; });
    positions.push(entry);
    until = minute + STEP;
  }
  return positions;
}

function MoveDialog({ event, me, busy, error, close, save }: {
  event: Slot; me: Me; busy: boolean; error: string; close: () => void; save: (slot: Slot, starts: string) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => { dialog.current?.showModal(); }, []);
  return <dialog ref={dialog} className="calendar-dialog" aria-labelledby="move-review-heading" onCancel={close}>
    <h2 id="move-review-heading">Move review</h2>
    <p>{event.title}</p>
    <form onSubmit={(e) => {
      e.preventDefault();
      const input = new FormData(e.currentTarget);
      save(event, input.get("day") + "T" + input.get("time"));
    }}>
      <div className="calendar-move-fields">
        <div><label htmlFor="review-day">Date</label><input id="review-day" name="day" type="date" required defaultValue={event.starts_local.slice(0, 10)} /></div>
        <div><label htmlFor="review-clock">Time</label><input id="review-clock" name="time" type="time" required defaultValue={event.starts_local.slice(11)} /></div>
      </div>
      <small>{me.timezone}</small>
      {error && <p role="alert">{error}</p>}
      <div className="reading-actions">
        <Button disabled={busy}>{busy ? "Saving…" : "Save time"}</Button>
        <Button type="button" variant="secondary" onClick={close}>Cancel</Button>
        <Link href={"/revision/read/" + event.id}>Open revision notes</Link>
      </div>
    </form>
  </dialog>;
}

export function Calendar({ me, selectedDay }: { me: Me; selectedDay?: string }) {
  const today = localDateISO(me.timezone);
  const initialDay = selectedDay ?? today;
  const [week, setWeek] = useState(() => weekOf(initialDay));
  const [day, setDay] = useState(initialDay);
  const [mode, setMode] = useState<"week" | "day">("week");
  const [editing, setEditing] = useState<Slot | null>(null);
  const [dragged, setDragged] = useState<Slot | null>(null);
  const [drop, setDrop] = useState<{ day: string; minute: number } | null>(null);
  const [result, setResult] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  const scroll = useRef<HTMLDivElement>(null);
  const anchored = useRef("");
  const { value, setValue, ...state } = useResource<CalendarData>("/reading/calendar?start=" + week, me.id);
  const visible = mode === "week" ? Array.from({ length: 7 }, (_, i) => shiftDay(week, i)) : [day];
  useEffect(() => {
    if (!value || !scroll.current || anchored.current === week) return;
    const earliest = Math.min(...value.items.map((item) => minuteOf(item.starts_local.slice(11))),
      minuteOf(me.review_time.slice(0, 5)));
    scroll.current.scrollTop = Math.max(0, (earliest - 55) * MINUTE_PX);
    anchored.current = week;
  }, [me.review_time, value, week]);

  function jump(next: string) {
    setDay(next);
    setWeek(weekOf(next));
  }

  async function move(slot: Slot, startsLocal: string) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError("");
    setResult("");
    try {
      const updated = await api<{ starts_at: string; version: number }>("/reading/calendar/" + slot.id, "PATCH",
        { starts_local: startsLocal, version: slot.version }, me.id);
      setEditing(null);
      setResult(slot.title + " moved to " + date(updated.starts_at, me) + ".");
      const moved = { ...slot, ...updated, starts_local: startsLocal, overdue: Date.parse(updated.starts_at) < Date.now() };
      setValue((current) => {
        if (!current) return current;
        const items = current.items.filter((event) => event.id !== moved.id);
        const earlier = current.earlier_overdue.filter((event) => event.id !== moved.id);
        if (startsLocal >= week && startsLocal < shiftDay(week, 7)) items.push(moved);
        if (moved.overdue && startsLocal < week) earlier.unshift(moved);
        return { ...current, items, earlier_overdue: earlier };
      });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not move the review.");
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }

  function dropMinute(event: DragEvent<HTMLDivElement>) {
    const bounds = event.currentTarget.getBoundingClientRect();
    const minute = Math.floor((event.clientY - bounds.top) * DAY_MINUTES / bounds.height / STEP) * STEP;
    return Math.min(DAY_MINUTES - STEP, Math.max(0, minute));
  }

  function begin(event: DragEvent<HTMLButtonElement>, slot: Slot) {
    if (busy) { event.preventDefault(); return; }
    event.dataTransfer.setData("text/plain", slot.id);
    event.dataTransfer.effectAllowed = "move";
    setError("");
    setDragged(slot);
  }

  function endDrag() {
    setDragged(null);
    setDrop(null);
  }

  function select(slot: Slot) {
    setError("");
    setEditing(slot);
  }

  const range = mode === "day" ? weekLabel.format(dayAt(day)) :
    weekLabel.formatRange(dayAt(week), dayAt(shiftDay(week, 6)));

  return <>
    <div className="revision-heading">
      <PageHeading title="Calendar">Drag a review to a new time, or open it to edit the date and time.</PageHeading>
      <Action href="/revision" variant="secondary">Open revision</Action>
    </div>
    <section className="calendar reading-card" aria-label="Revision calendar">
      <div className="calendar-toolbar">
        <div className="calendar-navigation">
          <Button type="button" variant="secondary" onClick={() => jump(today)}>Today</Button>
          <Button type="button" variant="quiet" aria-label={"Previous " + mode} onClick={() => jump(shiftDay(mode === "day" ? day : week, mode === "day" ? -1 : -7))}><ChevronLeft size={18} /></Button>
          <Button type="button" variant="quiet" aria-label={"Next " + mode} onClick={() => jump(shiftDay(mode === "day" ? day : week, mode === "day" ? 1 : 7))}><ChevronRight size={18} /></Button>
          <h2>{range}</h2>
        </div>
        <div className="calendar-view" aria-label="Calendar view" role="group">
          <button type="button" aria-pressed={mode === "week"} onClick={() => setMode("week")}>Week</button>
          <button type="button" aria-pressed={mode === "day"} onClick={() => setMode("day")}>Day</button>
        </div>
      </div>
      <div className="calendar-timezone"><Clock size={15} aria-hidden /> {me.timezone}</div>
      {result && <p className="reading-status" role="status">{result}</p>}
      {error && !editing && <div className="reading-status" role="alert">{error} <button className="text-action" onClick={state.retry}>Reload calendar</button></div>}
      {!value ? <Waiting {...state} /> : <>
        {value.earlier_overdue.length > 0 && <details className="calendar-overdue">
          <summary>Earlier overdue reviews ({value.earlier_overdue.length})</summary>
          <ul>{value.earlier_overdue.map((slot) => <li key={slot.id}>
            <button type="button" draggable onDragStart={(e) => begin(e, slot)} onDragEnd={endDrag} onClick={() => select(slot)}>
              {slot.title} <small>{date(slot.starts_at, me)}</small>
            </button>
          </li>)}</ul>
        </details>}
        <div className="calendar-scroll" ref={scroll}>
          <div className={"calendar-grid " + (mode === "day" ? "calendar-day-view" : "")}>
            <div className="calendar-corner" aria-hidden />
            {visible.map((label) => <button className="calendar-day" type="button" key={label}
              aria-current={label === today ? "date" : undefined} onClick={() => { setDay(label); setMode("day"); }}>
              {weekdayLabel.format(dayAt(label))} <strong>{Number(label.slice(8))}</strong>
            </button>)}
            <div className="calendar-hours" aria-hidden>
              {Array.from({ length: 24 }, (_, h) => <span key={h} style={{ top: h * 60 * MINUTE_PX }}>
                {hourLabel.format(new Date(Date.UTC(2020, 0, 1, h)))}
              </span>)}
            </div>
            {visible.map((label) => <div className="calendar-track" key={label} aria-label={weekLabel.format(dayAt(label))}
              onDragOver={(event) => {
                if (!dragged) return;
                event.preventDefault();
                event.dataTransfer.dropEffect = "move";
                const minute = dropMinute(event);
                if (drop?.day !== label || drop.minute !== minute) setDrop({ day: label, minute });
              }}
              onDrop={(event) => {
                if (!dragged) return;
                event.preventDefault();
                void move(dragged, label + "T" + wallTime(dropMinute(event)));
                endDrag();
              }}>
              {drop?.day === label && <div className="calendar-drop" style={{ top: drop.minute * MINUTE_PX }}>{wallTime(drop.minute)}</div>}
              {placeEvents(value.items.filter((item) => item.starts_local.startsWith(label))
                .sort((a, b) => a.starts_local.localeCompare(b.starts_local))).map(({ slot, minute, column, columns }) =>
                <button className="calendar-event" type="button" key={slot.id} draggable
                  style={{ top: minute * MINUTE_PX, "--event-left": (100 * column / columns) + "%", "--event-width": (100 / columns) + "%" } as CSSProperties}
                  aria-label={slot.title + " at " + date(slot.starts_at, me)} title={slot.title}
                  onClick={() => select(slot)} onDragStart={(event) => begin(event, slot)} onDragEnd={endDrag}>
                  <strong>{slot.title}</strong><span>{slot.starts_local.slice(11)}{slot.overdue && " · Due"}</span>
                </button>)}
            </div>)}
          </div>
        </div>
        {!value.items.some((slot) => visible.includes(slot.starts_local.slice(0, 10))) &&
          <p className="reading-status"><CalendarDays size={17} aria-hidden />
            {mode === "day" ? "No reviews scheduled this day." : "No reviews scheduled this week."}
          </p>}
      </>}
    </section>
    {editing && <MoveDialog key={editing.id} event={editing} me={me} busy={busy} error={error}
      close={() => setEditing(null)} save={(slot, starts) => void move(slot, starts)} />}
  </>;
}
