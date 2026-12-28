import type { Metadata } from "next";
import { LiveShell } from "../components/live/shell";
import "./globals.css";
import "./live.css";
import "./pair.css";
import "./redesign.css";

export const metadata: Metadata = {
  title: { default: "RecallShift", template: "%s · RecallShift" },
  description: "Digest articles, explore connections, and revisit what matters.",
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return <html lang="en"><body><LiveShell>{children}</LiveShell></body></html>;
}
