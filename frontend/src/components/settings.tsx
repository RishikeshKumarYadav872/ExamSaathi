"use client";

import Link from "next/link";
import { type FormEvent, type ReactNode, useState, useSyncExternalStore } from "react";

import { Page } from "@/components/app/page";
import { useWorkspace } from "@/components/app/workspace";
import { Alert } from "@/components/ui/alert";
import { Button, buttonClass } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { changePassword, deleteAccount, messageOf, saveProfile } from "@/lib/api";
import { applyTheme, readTheme, type Theme, THEMES } from "@/lib/theme";

const THEME_NAMES: Record<Theme, string> = {
  light: "Light",
  dark: "Dark",
  system: "Same as my device",
};

export function SettingsPage() {
  const { profile, setProfile, leave } = useWorkspace();
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);

  async function save(change: Parameters<typeof saveProfile>[0]) {
    setBusy(true);
    setError(null);
    setSaved(false);
    try {
      setProfile(await saveProfile(change));
      setSaved(true);
    } catch (reason) {
      setError(messageOf(reason));
    }
    setBusy(false);
  }

  function saveName(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void save({ full_name: String(new FormData(event.currentTarget).get("full_name")) });
  }

  return (
    <Page title="Settings">
      {error && <Alert>{error}</Alert>}
      {saved && <p role="status">Saved.</p>}
      <Section title="Profile">
        <form onSubmit={saveName} className="max-w-sm space-y-3">
          <Field
            label="Name"
            name="full_name"
            autoComplete="name"
            maxLength={100}
            defaultValue={profile.full_name}
          />
          <p className="text-muted-foreground">Email: {profile.email}</p>
          <Button type="submit" disabled={busy}>
            Save name
          </Button>
        </form>
      </Section>
      <Section title="Password">
        <PasswordForm email={profile.email} />
      </Section>
      <Section title="Theme">
        <ThemeChoice />
      </Section>
      <Section title="Web search">
        <label className="flex cursor-pointer items-start gap-2">
          <input
            type="checkbox"
            checked={profile.allow_web_search}
            disabled={busy}
            onChange={(event) => void save({ allow_web_search: event.target.checked })}
            className="mt-1 accent-primary"
          />
          <span>
            Search the web without asking me each time
            <span className="block text-muted-foreground">
              Only for questions in the mode “Documents, then web”, and only if your documents do
              not have the full answer. “Documents only” never searches the web.
            </span>
          </span>
        </label>
      </Section>
      <Section title="What leaves this app">
        <ul className="list-disc space-y-1 pl-5 text-muted-foreground">
          <li>
            Google Gemini writes the answers. It gets your question, the end of the chat and the
            passages of your documents that fit best, never whole documents. On its free tier,
            Google may use them to improve its products, so upload nothing private.
          </li>
          <li>
            Tavily searches the web after you allow it. It gets only what you asked, never text from
            your documents, and may use questions to improve its products.
          </li>
        </ul>
      </Section>
      {profile.role === "admin" && (
        <Section title="Quality">
          <Link href="/evaluation" className={buttonClass({ variant: "outline" })}>
            Open the evaluation
          </Link>
        </Section>
      )}
      <Section title="This device">
        <Button
          variant="outline"
          onClick={() => leave().catch((reason) => setError(messageOf(reason)))}
        >
          Log out
        </Button>
      </Section>
      <Section title="Delete account">
        <DeleteAccount email={profile.email} />
      </Section>
    </Page>
  );
}

function PasswordForm({ email }: { email: string }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [changed, setChanged] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const element = event.currentTarget;
    const form = new FormData(element);
    setBusy(true);
    setError(null);
    setChanged(false);
    try {
      await changePassword(String(form.get("current")), String(form.get("wanted")));
      element.reset();
      setChanged(true);
    } catch (reason) {
      setError(messageOf(reason));
    }
    setBusy(false);
  }

  return (
    // method="post": if the script has not loaded, the passwords must not go into the URL.
    <form method="post" onSubmit={submit} className="max-w-sm space-y-3">
      {error && <Alert>{error}</Alert>}
      {changed && <p role="status">Password changed. Your other logins have ended.</p>}
      {/* Tells a password manager which account this is. */}
      <input type="hidden" name="username" autoComplete="username" value={email} />
      <Field
        label="Current password"
        name="current"
        type="password"
        autoComplete="current-password"
        maxLength={128}
      />
      <Field
        label="New password"
        name="wanted"
        type="password"
        autoComplete="new-password"
        minLength={10}
        maxLength={128}
        hint="At least 10 characters. This also logs you out on all other devices."
      />
      <Button type="submit" disabled={busy}>
        {busy ? "Please wait…" : "Change password"}
      </Button>
    </form>
  );
}

function DeleteAccount({ email }: { email: string }) {
  const [isOpen, setIsOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const password = String(new FormData(event.currentTarget).get("password"));
    setBusy(true);
    setError(null);
    try {
      await deleteAccount(password);
      // The whole page again, so that nothing of this student stays in memory.
      window.location.replace("/");
    } catch (reason) {
      setError(messageOf(reason));
      setBusy(false);
    }
  }

  const explanation = (
    <p className="text-muted-foreground">
      This deletes your account, documents, chats and study material for good. Nobody can bring
      them back.
    </p>
  );
  if (!isOpen) {
    return (
      <>
        {explanation}
        <Button variant="danger" onClick={() => setIsOpen(true)}>
          Delete my account
        </Button>
      </>
    );
  }
  return (
    // method="post": if the script has not loaded, the password must not go into the URL.
    <form method="post" onSubmit={submit} className="max-w-sm space-y-3">
      {explanation}
      {error && <Alert>{error}</Alert>}
      <input type="hidden" name="username" autoComplete="username" value={email} />
      <Field
        label="Your password, to confirm"
        name="password"
        type="password"
        autoComplete="current-password"
        maxLength={128}
        autoFocus
      />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" variant="danger" disabled={busy}>
          {busy ? "Deleting…" : "Delete everything"}
        </Button>
        <Button variant="outline" disabled={busy} onClick={() => setIsOpen(false)}>
          Keep my account
        </Button>
      </div>
    </form>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="space-y-3 rounded-xl border bg-card p-4 text-sm">
      <h2 className="font-medium">{title}</h2>
      {children}
    </section>
  );
}

const listeners = new Set<() => void>();

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function ThemeChoice() {
  // The server does not know the choice, so it starts with "system".
  const theme = useSyncExternalStore(subscribe, readTheme, () => "system" as const);
  return (
    <fieldset className="flex flex-wrap gap-x-5 gap-y-2">
      <legend className="sr-only">Theme</legend>
      {THEMES.map((value) => (
        <label key={value} className="flex cursor-pointer items-center gap-2">
          <input
            type="radio"
            name="theme"
            checked={theme === value}
            onChange={() => {
              applyTheme(value);
              listeners.forEach((listener) => listener());
            }}
            className="accent-primary"
          />
          {THEME_NAMES[value]}
        </label>
      ))}
    </fieldset>
  );
}
