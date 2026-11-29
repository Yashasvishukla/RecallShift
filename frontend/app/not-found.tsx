import { Action, Title } from "../components/common";
export default function NotFound() {
  return (
    <>
      <Title category="Workspace" title="Page unavailable">
        The address may have changed. Open the library or return to your
        practice plan.
      </Title>
      <Action href="/dashboard">Return to Today</Action>
    </>
  );
}
