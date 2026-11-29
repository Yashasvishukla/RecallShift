export default function Loading() {
  return (
    <section aria-busy="true" aria-label="Loading workspace">
      <div className="skeleton heading" />
      <div className="skeleton block" />
      <p role="status">Loading workspace…</p>
    </section>
  );
}
