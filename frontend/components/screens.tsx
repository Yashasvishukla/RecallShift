import { Today, Studio, Results, Calendar, ProgressView } from "./practice";
import {
  Capture,
  Source,
  Library,
  Concept,
  Graph,
  Connections,
  Comparison,
} from "./knowledge";
import { Login, Preferences, Notifications } from "./preferences";
import {
  concepts,
  sessionPath,
  resultPath,
  sourcePath,
  comparisonPath,
} from "../lib/content";
export function Screen({ path }: { path: string }) {
  const screens: Record<string, React.ReactNode> = {
    "/dashboard": <Today />,
    "/revision": <Today planner />,
    [sessionPath]: <Studio />,
    [resultPath]: <Results />,
    "/revision/calendar": <Calendar />,
    "/revision/history": <ProgressView history />,
    "/analytics": <ProgressView />,
    "/knowledge/new": <Capture />,
    [sourcePath]: <Source />,
    "/knowledge": <Library />,
    "/search": <Library search />,
    "/graph": <Graph />,
    "/connections": <Connections />,
    [comparisonPath]: <Comparison />,
    "/login": <Login />,
    "/onboarding": <Preferences onboard />,
    "/settings": <Preferences />,
    "/notifications": <Notifications />,
  };
  const match = concepts.find((c) => path === "/knowledge/" + c.id);
  return match ? <Concept id={match.id} /> : screens[path];
}
