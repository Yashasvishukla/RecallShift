import { notFound } from "next/navigation";
import { Workspace } from "../../components/live/workspace";

const fixed = [
  "/login",
  "/dashboard",
  "/revision",
  "/revision/compare",
  "/knowledge",
  "/knowledge/new",
  "/connections",
  "/connections/new",
  "/graph",
  "/insights",
  "/calendar",
  "/settings",
  "/onboarding",
  "/revision/history",
];
const uuid = "[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}";
const sourceId = new RegExp("^" + uuid + "$");
const record = new RegExp(
  "^/(?:(?:sources|connections)/" + uuid + "|revision/read/" + uuid + "|revision/session/" + uuid + "(?:/results)?)$",
);

export default async function Page({
  params,
  searchParams,
}: {
  params: Promise<{ segments: string[] }>;
  searchParams: Promise<{ source?: string | string[]; peer?: string | string[]; day?: string | string[]; topic?: string | string[] }>;
}) {
  const path = "/" + (await params).segments.join("/");
  if (!fixed.includes(path) && !record.test(path)) notFound();
  const query = await searchParams;
  const source = path === "/graph" || path === "/revision/compare" ? query.source : undefined;
  const date = path === "/calendar" && typeof query.day === "string" &&
    /^\d{4}-\d{2}-\d{2}$/.test(query.day) && Number(query.day.slice(0, 4)) >= 1902 &&
    Number(query.day.slice(0, 4)) <= 9996 ? new Date(query.day + "T12:00:00Z") : null;
  const day = date && Number.isFinite(+date) && date.toISOString().slice(0, 10) === query.day ? query.day : undefined;
  const focus = typeof source === "string" && sourceId.test(source) ? source : undefined;
  const topic = path === "/graph" && !focus && typeof query.topic === "string" ? query.topic : undefined;
  const peer = path === "/revision/compare" && typeof query.peer === "string" && sourceId.test(query.peer) ? query.peer : undefined;
  return <Workspace key={[path,focus,peer].join(":")} peer={peer} path={path} focus={focus} day={day} topic={topic} />;
}
