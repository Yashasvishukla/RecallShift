"use client";
import { useState } from "react";
import Link from "next/link";
import { Panel, Title } from "../common";
import { Button } from "../ui/button";
import { Me, SourceKind, useResource, Waiting } from "./client";

type SearchResult = {
  id: string;
  title: string;
  kind: SourceKind;
  ordinal: number | null;
  page: number | null;
  passage: string;
};
type Response = {
  items: SearchResult[];
  mode: "hybrid" | "keyword";
  next_cursor: number | null;
};
type Query = { q: string; kind: string };

export function Search({ me }: { me: Me }) {
  return (
    <>
      <Title category="Library" title="Search workspace" />
      <LibrarySearch me={me} focus />
    </>
  );
}

export function LibrarySearch({ me, onQuery, focus = false }: {
  me: Me;
  onQuery?: (active: boolean) => void;
  focus?: boolean;
}) {
  const [query, setQuery] = useState<Query | null>(null);
  return (
    <Panel title="Search your sources">
      <form role="search" aria-label="Search your sources" onSubmit={(event) => {
        event.preventDefault();
        const data = new FormData(event.currentTarget);
        const q = String(data.get("q") ?? "").trim();
        setQuery(q ? { q, kind: String(data.get("kind")) } : null);
        onQuery?.(Boolean(q));
      }}>
        <label htmlFor="library-query">Search terms or question</label>
        <input id="library-query" name="q" type="search" maxLength={300} autoFocus={focus} />
        <label htmlFor="library-kind">Source type</label>
        <select id="library-kind" name="kind">
          <option value="">All sources</option>
          <option value="note">Notes</option>
          <option value="text">Pasted text</option>
          <option value="url">Web pages</option>
          <option value="pdf">PDFs</option>
        </select>
        <Button>Search library</Button>
      </form>
      {query && <SearchMatches key={JSON.stringify(query)} me={me} query={query} />}
    </Panel>
  );
}

function SearchMatches({ me, query }: { me: Me; query: Query }) {
  const [cursor, setCursor] = useState(0);
  const params = new URLSearchParams({ q: query.q, cursor: String(cursor) });
  if (query.kind) params.set("kind", query.kind);
  const { value, ...state } = useResource<Response>("/search?" + params, me.id);
  if (!value) return <Waiting {...state} />;
  return (
    <>
      <p role="status">
        {value.items.length === 0 ? "No sources matched your search." :
          `${value.items.length} shown · ${value.mode === "hybrid" ? "Keyword and semantic search" : "Keyword search"}`}
      </p>
      {value.items.map((item) => (
        <Link key={item.id} className="row"
          href={"/sources/" + item.id + (item.ordinal === null ? "" : "#passage-" + item.ordinal)}>
          <span className="grow">
            <strong>{item.title}</strong>
            {item.kind === "pdf" && item.page && <small>Page {item.page}</small>}
            {item.passage && <small>{item.passage}</small>}
          </span>
        </Link>
      ))}
      <div className="links">
        {cursor > 0 && <Button variant="secondary" onClick={() => setCursor(Math.max(0, cursor - 10))}>Previous results</Button>}
        {value.next_cursor !== null && <Button variant="secondary" onClick={() => setCursor(value.next_cursor!)}>More results</Button>}
      </div>
    </>
  );
}
