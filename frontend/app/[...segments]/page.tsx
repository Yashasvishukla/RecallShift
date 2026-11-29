import { notFound } from "next/navigation";
import { Workspace } from "../../components/live/workspace";

const fixed = [
  "/login",
  "/dashboard",
  "/revision",
  "/knowledge",
  "/knowledge/new",
  "/search",
  "/connections",
  "/connections/new",
  "/graph",
  "/settings",
  "/onboarding",
  "/revision/history",
];
const uuid = "[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}";
const record = new RegExp(
  "^/(?:(?:sources|connections)/" + uuid + "|revision/session/" + uuid + "(?:/results)?)$",
);

export default async function Page({
  params,
}: {
  params: Promise<{ segments: string[] }>;
}) {
  const path = "/" + (await params).segments.join("/");
  if (!fixed.includes(path) && !record.test(path)) notFound();
  return <Workspace key={path} path={path} />;
}
