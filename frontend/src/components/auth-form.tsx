"use client";

import { type ComponentProps, type FormEvent, useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { login, messageOf, register } from "@/lib/api";

function Field({ label, hint, ...props }: ComponentProps<"input"> & { label: string; hint?: string }) {
  return (
    <label className="block space-y-1.5">
      <span className="font-medium">{label}</span>
      <input
        required
        className="w-full rounded-lg border bg-background px-3 py-2 outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
        {...props}
      />
      {hint && <span className="block text-muted-foreground">{hint}</span>}
    </label>
  );
}

export function AuthForm({ notice, onLogin }: { notice: string | null; onLogin: () => void }) {
  const [isNew, setIsNew] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const email = String(form.get("email"));
    const password = String(form.get("password"));
    setBusy(true);
    setError(null);
    try {
      if (isNew) await register(String(form.get("full_name")), email, password);
      else await login(email, password);
      onLogin();
    } catch (reason) {
      setError(messageOf(reason));
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto flex w-full max-w-md flex-1 flex-col justify-center gap-6 p-6">
      <div>
        <h1 className="text-3xl font-semibold tracking-tight">ExamSaathi</h1>
        <p className="mt-2 text-muted-foreground">
          Ask questions about your own study material. Every answer shows the page it comes from.
        </p>
      </div>
      <Card>
        <CardHeader>
          <CardTitle>{isNew ? "Create an account" : "Log in"}</CardTitle>
          <CardDescription>
            {isNew ? "Only you can see the documents you upload." : "Welcome back."}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {/* method="post": if the script has not loaded, the password must not go into the URL. */}
          <form method="post" onSubmit={submit} className="space-y-4">
            {notice && !error && <p role="status">{notice}</p>}
            {error && <Alert>{error}</Alert>}
            {isNew && <Field label="Name" name="full_name" autoComplete="name" maxLength={100} />}
            <Field label="Email" name="email" type="email" autoComplete="email" />
            <Field
              label="Password"
              name="password"
              type="password"
              autoComplete={isNew ? "new-password" : "current-password"}
              minLength={isNew ? 10 : undefined}
              maxLength={128}
              hint={isNew ? "At least 10 characters. A few unusual words work well." : undefined}
            />
            <Button type="submit" disabled={busy} className="w-full">
              {busy ? "Please wait…" : isNew ? "Create account" : "Log in"}
            </Button>
          </form>
          <Button
            variant="ghost"
            className="w-full"
            disabled={busy}
            onClick={() => {
              setIsNew(!isNew);
              setError(null);
            }}
          >
            {isNew ? "I already have an account" : "I am new here"}
          </Button>
        </CardContent>
      </Card>
    </main>
  );
}
