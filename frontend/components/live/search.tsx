"use client";
import { useState } from "react";
import Link from "next/link";
import { Search } from "lucide-react";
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

export function LibrarySearch({ me, onQuery }: { me: Me; onQuery: (active: boolean) => void }) {
  const [query, setQuery] = useState<Query | null>(null);
  return (
    <section className="library-search" aria-label="Search your sources">
      <form onSubmit={(event) => {
        event.preventDefault();
        const data = new FormData(event.currentTarget);
        const q = String(data.get("q") ?? "").trim();
        setQuery(q ? { q, kind: String(data.get("kind")) } : null);
        onQuery(Boolean(q));
      }}>
        <label className="sr-only" htmlFor="library-query">Search library</label>
        <input id="library-query" name="q" type="search" placeholder="Search your sources" maxLength={300} />
        <label className="sr-only" htmlFor="library-kind">Source type</label>
        <select id="library-kind" name="kind">
          <option value="">All sources</option>
          <option value="note">Notes</option>
          <option value="text">Pasted text</option>
          <option value="url">Web pages</option>
          <option value="pdf">PDFs</option>
        </select>
        <Button variant="secondary"><Search size={17} aria-hidden /> Search</Button>
      </form>
      {query && <SearchMatches key={JSON.stringify(query)} me={me} query={query} />}
    </section>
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
      {!value.items.length && <p>No sources matched your search.</p>}
      {value.items.map((item) => (
        <Link key={item.id} className="row"
          href={"/sources/" + item.id}>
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
