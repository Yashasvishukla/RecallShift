import Link from "next/link";
import { Button } from "./ui/button";
import type { ReactNode } from "react";

export function Action({
  href,
  children,
  variant = "default",
}: {
  href: string;
  children: ReactNode;
  variant?: "default" | "light" | "quiet" | "secondary";
}) {
  return (
    <Button asChild variant={variant}>
      <Link href={href}>{children}</Link>
    </Button>
  );
}
export function Title({
  category,
  title,
  children,
}: {
  category: string;
  title: string;
  children?: ReactNode;
}) {
  return (
    <div className="titleblock">
      <p className="eyebrow">{category}</p>
      <h1>{title}</h1>
      {children && <p className="intro">{children}</p>}
    </div>
  );
}
export function Panel({
  title,
  children,
  action,
}: {
  title: string;
  children: ReactNode;
  action?: ReactNode;
}) {
  return (
    <section className="panel">
      <div className="panelhead">
        <h2>{title}</h2>
        {action}
      </div>
      {children}
    </section>
  );
}
export function Contours() {
  return (
    <svg
      className="contours"
      aria-hidden="true"
      viewBox="0 0 440 240"
      preserveAspectRatio="xMidYMid slice"
    >
      <g fill="none" stroke="currentColor" strokeWidth="1">
        {Array.from({ length: 42 }, (_, i) => {
          const points = Array.from({ length: 141 }, (_, j) => {
            const t = (j * Math.PI) / 70,
              r = 35 + i * 2.6,
              shape =
                1 +
                0.13 * Math.sin(3 * t + i * 0.024) +
                0.1 * Math.cos(2 * t - i * 0.038);
            return [
              (238 + 1.36 * r * shape * Math.cos(t)).toFixed(1),
              (
                127 +
                0.67 * r * shape * Math.sin(t) +
                0.26 * r * Math.cos(t)
              ).toFixed(1),
            ].join(",");
          });
          return <polygon key={i} points={points.join(" ")} />;
        })}
      </g>
    </svg>
  );
}
