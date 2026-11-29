"use client";
import { useState } from "react";
import { Button } from "../ui/button";
import { Panel, Title } from "../common";
import { api, clearDrafts, Me, useAction } from "./client";

function destination() {
  const next = new URLSearchParams(location.search).get("next");
  if (
    next &&
    /^\/(dashboard|knowledge|revision|sources|connections|graph|search|settings|onboarding)(\/|$)/.test(
      next,
    )
  ) {
    const target = new URL(next, location.origin);
    if (target.origin === location.origin) return target.pathname;
  }
  return "/dashboard";
}

export function Login() {
  const [mode, setMode] = useState<"login" | "register" | "recover">("login");
  const [code, setCode] = useState("");
  const { busy, run, error } = useAction();
  if (code)
    return (
      <>
        <Title category="Account recovery" title="Keep your recovery code" />
        <Panel title="Store this code privately">
          <p>Use it to reset your password if you lose access.</p>
          <code>{code}</code>
          <div className="links">
            <Button
              onClick={() =>
                location.replace(
                  "/onboarding?next=" + encodeURIComponent(destination()),
                )
              }
            >
              Continue
            </Button>
          </div>
        </Panel>
      </>
    );
  const title = {
    login: "Sign in",
    register: "Create account",
    recover: "Reset password",
  }[mode];
  return (
    <>
      <Title category="Private workspace" title={title}>
        Save a technical note and turn it into your next recall session.
      </Title>
      <Panel title="Your account">
        <form
          key={mode}
          onSubmit={(event) => {
            event.preventDefault();
            const data = Object.fromEntries(new FormData(event.currentTarget));
            void run(async () => {
              const result = await api<{ recovery_code?: string }>(
                "/auth/" + mode,
                "POST",
                data,
              );
              clearDrafts();
              localStorage.setItem(
                "recallshift-account-change",
                crypto.randomUUID(),
              );
              if (result.recovery_code) setCode(result.recovery_code);
              else location.replace(destination());
            });
          }}
        >
          <label htmlFor="username">Username</label>
          <input
            id="username"
            name="username"
            autoComplete="username"
            required
            minLength={3}
            maxLength={64}
            pattern={String.raw`[A-Za-z0-9_.\-]+`}
          />
          <small>3–64 letters, numbers, dots, underscores or hyphens.</small>
          {mode === "recover" && (
            <>
              <label htmlFor="recovery">Recovery code</label>
              <input id="recovery" name="recovery_code" required />
            </>
          )}
          <label htmlFor="password">
            {mode === "recover" ? "New password" : "Password"}
          </label>
          <input
            id="password"
            name="password"
            type="password"
            minLength={12}
            maxLength={256}
            required
            autoComplete={
              mode === "login" ? "current-password" : "new-password"
            }
          />
          {mode !== "login" && <small>Use at least 12 characters.</small>}
          {error}
          <Button disabled={busy}>{busy ? "Working…" : title}</Button>
        </form>
        <div className="links">
          {(["login", "register", "recover"] as const)
            .filter((v) => v !== mode)
            .map((v) => (
              <Button
                disabled={busy}
                variant="quiet"
                key={v}
                onClick={() => setMode(v)}
              >
                {
                  {
                    login: "Sign in",
                    register: "Create account",
                    recover: "Forgot password?",
                  }[v]
                }
              </Button>
            ))}
        </div>
      </Panel>
    </>
  );
}

export function Settings({ me, onboard, onSaved }: {
  me: Me;
  onboard: boolean;
  onSaved: (settings: Me) => void;
}) {
  const { run, busy, error } = useAction();
  const [saved, setSaved] = useState(false);
  return (
    <>
      <Title
        category="Practice preferences"
        title={onboard ? "Plan your practice" : "Settings"}
      />
      <Panel title="Daily practice">
        <form
          onChange={() => setSaved(false)}
          onSubmit={(e) => {
            e.preventDefault();
            const data = new FormData(e.currentTarget);
            void run(async () => {
              const settings = await api<Me>(
                "/me",
                "PUT",
                {
                  budget: Number(data.get("budget")),
                  timezone: data.get("timezone"),
                  ...(!onboard && { ai_processing: data.has("ai-processing") }),
                },
                me.id,
              );
              if (onboard) location.replace(destination());
              else {
                onSaved(settings);
                setSaved(true);
              }
            });
          }}
        >
          <label htmlFor="budget">Practice budget in minutes</label>
          <input
            id="budget"
            name="budget"
            type="number"
            min="1"
            max="60"
            required
            defaultValue={me.budget}
          />
          <label htmlFor="zone">Time zone</label>
          <input
            id="zone"
            name="timezone"
            required
            defaultValue={
              onboard
                ? Intl.DateTimeFormat().resolvedOptions().timeZone
                : me.timezone
            }
          />
          {!onboard && (
            <>
              <label className="check">
                <input type="checkbox" name="ai-processing" defaultChecked={me.ai_processing} />
                Allow Grok practice suggestions
              </label>
              <small>Choose which imports send selected passages to Grok. Turning this off revokes permission for pending suggestions.</small>
            </>
          )}
          <Button disabled={busy}>
            {onboard ? "Continue" : "Save preferences"}
          </Button>
          {saved && <p role="status">Preferences saved.</p>}
          {error}
        </form>
      </Panel>
      {!onboard && (
        <Panel title={me.username}>
          <Button
            variant="secondary"
            disabled={busy}
            onClick={() =>
              void run(async () => {
                await api("/auth/logout", "POST", {}, me.id);
                clearDrafts();
                localStorage.setItem(
                  "recallshift-account-change",
                  crypto.randomUUID(),
                );
                location.replace("/login");
              })
            }
          >
            Sign out
          </Button>
        </Panel>
      )}
    </>
  );
}
