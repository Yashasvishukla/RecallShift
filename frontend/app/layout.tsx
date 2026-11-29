import type { Metadata } from "next";
import { Shell } from "../components/shell";
import "./globals.css";
export const metadata: Metadata = {
  title: {
    default: "RecallShift · Daily practice",
    template: "%s · RecallShift",
  },
  description:
    "A guided technical revision workspace for recall, connections and application.",
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <Shell live>{children}</Shell>
      </body>
    </html>
  );
}
