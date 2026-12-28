"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";
import { BookOpen, CalendarDays, Columns2, House, Layers3, Network, Plus, Search, Settings } from "lucide-react";
import { ComparisonBell } from "./insights";

const destinations = [
  { path: "/dashboard", label: "Today", icon: House },
  { path: "/knowledge", label: "Library", icon: BookOpen },
  { path: "/revision", label: "Revision", icon: Layers3 },
  { path: "/calendar", label: "Calendar", icon: CalendarDays },
  { path: "/revision/compare", label: "Compare", icon: Columns2 },
  { path: "/graph", label: "Graph", icon: Network },
];

export function LiveShell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const auth = path === "/login" || path === "/onboarding";
  useEffect(() => {
    if (auth) return;
    const shortcut = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        if (path === "/knowledge") document.getElementById("library-query")?.focus();
        else router.push("/knowledge");
      }
    };
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, [auth, path, router]);

  const current = path === "/dashboard" ? "/dashboard" : path.startsWith("/sources/") || path === "/knowledge" ? "/knowledge"
    : path === "/revision/compare" ? path
    : path.startsWith("/revision") ? "/revision"
    : path === "/graph" || path === "/calendar" ? path : "";
  return <div className={"live-shell" + (auth ? " live-auth" : "")}>
    <a className="skip" href="#main">Skip to content</a>
    <header className="live-bar">
      <div className="live-bar-inner">
        <Link href="/dashboard" className="live-brand"><span aria-hidden="true" className="live-brand-mark" />RecallShift</Link>
        {!auth && <>
          <nav className="live-nav" aria-label="Workspace">
            {destinations.map(({ path, label, icon: Icon }) => <Link href={path} key={path}
              aria-current={path === current ? "page" : undefined}><Icon size={18} aria-hidden />{label}</Link>)}
          </nav>
          <div className="live-tools">
            <Link href="/knowledge" className="live-search" aria-label="Search library" onClick={(event) => {
              if (path === "/knowledge" && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) {
                event.preventDefault(); document.getElementById("library-query")?.focus();
              }
            }}><Search size={18} aria-hidden /><span>Search library</span><kbd>⌘ K</kbd></Link>
            <ComparisonBell current={path === "/insights"} />
            <Link className="live-settings" href="/settings" aria-label="Settings" aria-current={path === "/settings" ? "page" : undefined}>
              <Settings size={20} aria-hidden />
            </Link>
            <Link className="live-add" href="/knowledge/new" aria-label="Add source" aria-current={path === "/knowledge/new" ? "page" : undefined}>
              <Plus size={18} aria-hidden /><span>Add source</span>
            </Link>
          </div>
        </>}
      </div>
    </header>
    <main id="main" tabIndex={-1} className="live-main">{children}</main>
  </div>;
}
