"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef } from "react";
import {
  AudioLines,
  BookOpen,
  CalendarDays,
  ChartNoAxesColumn,
  Compass,
  GitFork,
  Layers3,
  Menu,
  Plus,
  Search,
  Settings,
  X,
  Bell,
} from "lucide-react";
import { routeTitles, sessionPath } from "../lib/content";

const nav = [
  { path: "/dashboard", name: "Today", icon: Compass },
  { path: "/revision", name: "Revision plan", icon: CalendarDays },
  { path: "/knowledge", name: "Library", icon: BookOpen },
  { path: "/connections", name: "Connections", icon: GitFork },
  { path: "/graph", name: "Knowledge graph", icon: Layers3 },
  { path: "/analytics", name: "Learning progress", icon: ChartNoAxesColumn },
];
function Brand({ live = false }: { live?: boolean }) {
  return (
    <Link href="/dashboard" className="brand">
      <span className="brandmark">
        <AudioLines size={24} aria-hidden />
      </span>
      {live ? "RecallShift" : "Revision"}
    </Link>
  );
}
export function Shell({
  children,
  live = false,
}: {
  children: React.ReactNode;
  live?: boolean;
}) {
  const path = usePathname().replace(/\/$/, "") || "/dashboard";
  const router = useRouter(),
    menu = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    menu.current?.close();
  }, [path]);
  useEffect(() => {
    const shortcut = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        menu.current?.close();
        if (live && path === "/search") document.getElementById("library-query")?.focus();
        else router.push("/search");
      }
    };
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, [router, live, path]);
  const destinations = live
    ? [
        ...nav.slice(0, 5),
        { path: "/revision/history", name: "Review history", icon: BookOpen },
      ]
    : nav;
  const links = (
    <>
      <Brand live={live} />
      <nav aria-label="Workspace">
        {destinations.map((n) => (
          <Link
            aria-current={path === n.path || (n.path === "/connections" && path.startsWith("/connections/")) ? "page" : undefined}
            key={n.path}
            href={n.path}
          >
            <n.icon size={19} />
            {n.name}
          </Link>
        ))}
      </nav>
      <nav className="lowernav" aria-label="Account">
        {!live && (
          <Link href="/notifications">
            <Bell size={19} />
            Notifications
          </Link>
        )}
        <Link href="/settings">
          <Settings size={19} />
          Settings
        </Link>
      </nav>
      <div className="sample">
        <span />
        {live ? "Private workspace" : "Sample workspace"}
      </div>
    </>
  );
  if (
    (live && /^\/revision\/session\/[^/]+$/.test(path)) ||
    path === sessionPath ||
    path === "/login" ||
    path === "/onboarding"
  )
    return (
      <>
        <a className="skip" href="#main">
          Skip to content
        </a>
        <header className="focushead">
          <Brand live={live} />
          <span>{live ? "Private workspace" : "Sample workspace"}</span>
        </header>
        <main id="main" tabIndex={-1} className="focusbody">
          {children}
        </main>
      </>
    );
  return (
    <div className="shell">
      <a className="skip" href="#main">
        Skip to content
      </a>
      <aside className="rail">{links}</aside>
      <dialog ref={menu} aria-label="Workspace navigation">
        <button
          className="icon close"
          aria-label="Close navigation"
          onClick={() => menu.current?.close()}
        >
          <X />
        </button>
        {links}
      </dialog>
      <div className="work">
        <header className="top">
          <button
            className="mobilemenu icon"
            aria-label="Open navigation"
            onClick={() => menu.current?.showModal()}
          >
            <Menu />
          </button>
          <span className="crumb">
            Workspace <span>/</span>{" "}
            <strong>
              {routeTitles[path] ||
                (path.startsWith("/sources/") ? "Source" :
                  path.startsWith("/connections/") ? "Connection" : "Revision")}
            </strong>
          </span>
          <div className="toptools">
            <Link
              className="searchlink"
              aria-label="Search workspace"
              aria-current={path === "/search" ? "page" : undefined}
              aria-keyshortcuts="Control+K Meta+K"
              href="/search"
            >
              <Search size={17} />
              <span>Search</span>
              <kbd>⌘ / Ctrl K</kbd>
            </Link>
            <Link className="add" href="/knowledge/new">
              <Plus size={17} />
              Add knowledge
            </Link>
          </div>
        </header>
        <main id="main" tabIndex={-1}>
          {children}
        </main>
        <nav className="dock" aria-label="Mobile shortcuts">
          {nav.slice(0, 3).map((n) => (
            <Link
              key={n.path}
              href={n.path}
              aria-current={path === n.path ? "page" : undefined}
            >
              <n.icon size={18} />
              {n.name}
            </Link>
          ))}
        </nav>
      </div>
    </div>
  );
}
