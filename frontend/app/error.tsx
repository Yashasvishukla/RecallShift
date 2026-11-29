"use client";
import { Button } from "../components/ui/button";
export default function ErrorView({
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <section className="panel" role="alert">
      <h1>Couldn’t load this view</h1>
      <p>Try opening the view again.</p>
      <Button onClick={reset}>Try again</Button>
    </section>
  );
}
