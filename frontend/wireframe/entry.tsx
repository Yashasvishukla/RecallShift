import { createRoot } from "react-dom/client";
import { useEffect } from "react";
import { usePathname, FocusOnRoute } from "./navigation";
import { Shell } from "../components/shell";
import { Screen } from "../components/screens";
import { routeTitles } from "../lib/content";
function Wireframe() {
  const route = usePathname(),
    path = routeTitles[route] ? route : "/dashboard";
  useEffect(() => {
    document.title = routeTitles[path] + " · Revision";
  }, [path]);
  return (
    <Shell>
      <FocusOnRoute route={path} />
      <Screen key={path} path={path} />
    </Shell>
  );
}
document.addEventListener("click", (e) => {
  const a = e.target instanceof Element ? e.target.closest("a.skip") : null;
  if (a) {
    e.preventDefault();
    const main = document.querySelector("main");
    if (main) {
      main.tabIndex = -1;
      main.focus();
    }
  }
});
createRoot(document.getElementById("root")!).render(<Wireframe />);
