"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { Title, Panel, Action } from "./common";
import { change, useWorkspace } from "../lib/store";
import { Button } from "./ui/button";
export function Preferences({ onboard = false }: { onboard?: boolean }) {
  const s = useWorkspace(),
    router = useRouter(),
    [saved, setSaved] = useState(false),
    [budget, setBudget] = useState<number | null>(null);
  return (
    <>
      <Title
        category={onboard ? "Getting started" : "Workspace"}
        title={onboard ? "Set your practice budget" : "Settings and privacy"}
      >
        {onboard
          ? "Choose a manageable amount of daily practice. You can change it later."
          : "Manage practice time and understand where this sample stores your work."}
      </Title>
      <Panel title="Daily practice">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            change((x) => ({ ...x, budget: budget ?? x.budget }));
            setSaved(true);
            if (onboard) router.push("/dashboard");
          }}
        >
          <label htmlFor="budget">Time budget</label>
          <select
            id="budget"
            value={budget ?? s.budget}
            onChange={(e) => {
              setBudget(Number(e.target.value));
              setSaved(false);
            }}
          >
            {[10, 15, 20, 30].map((v) => (
              <option key={v} value={v}>
                {v} minutes per day
              </option>
            ))}
          </select>
          <Button>{onboard ? "Open workspace" : "Save preferences"}</Button>
          <p role="status">{saved ? "Preferences saved." : ""}</p>
        </form>
      </Panel>
      {!onboard && (
        <Panel title="Privacy">
          <p>
            Practice answers and the sample note are saved in this browser
            profile. Clearing this site's browser data removes them.
          </p>
          <Action href="/login" variant="secondary">
            View sign-in preview
          </Action>
        </Panel>
      )}
    </>
  );
}
export function Login() {
  return (
    <>
      <Title category="Sample workspace" title="Welcome to Revision">
        Explore a personal technical learning session with example data. This
        preview runs without an account.
      </Title>
      <Action href="/onboarding">Continue in demo</Action>
    </>
  );
}
export function Notifications() {
  const s = useWorkspace();
  return (
    <>
      <Title category="Workspace" title="Notifications" />
      <Panel title={s.read ? "Read updates" : "One unread update"}>
        <h3>Today’s indexing session is ready</h3>
        <p>Three prompts are available in your practice plan.</p>
        <div className="links">
          <Action href="/revision">Open plan</Action>
          {!s.read && (
            <Button
              variant="quiet"
              onClick={() => change((x) => ({ ...x, read: true }))}
            >
              Mark as read
            </Button>
          )}
        </div>
      </Panel>
    </>
  );
}
