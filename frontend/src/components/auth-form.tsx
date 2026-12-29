"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";

import { Logo } from "@/components/logo";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { login, messageOf, register, restoreSession } from "@/lib/api";
import { safeNextPath } from "@/lib/next-path";

export function AuthForm({ isNew }: { isNew: boolean }) {
  const router = useRouter();
  const parameters = useSearchParams();
  const next = safeNextPath(parameters.get("next"));
  const hasEnded = parameters.has("ended");
  const [checking, setChecking] = useState(!hasEnded);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Somebody who is still logged in does not need this form.
  useEffect(() => {
    if (hasEnded) return;
    let isGone = false;
    restoreSession().then(
      (restored) => {
        if (isGone) return;
        if (restored) router.replace(next);
        else setChecking(false);
      },
      () => !isGone && setChecking(false), // The form will show what is wrong.
    );
    return () => {
      isGone = true;
    };
  }, [hasEnded, next, router]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const element = event.currentTarget;
    const form = new FormData(element);
    const email = String(form.get("email"));
    const password = String(form.get("password"));
    setBusy(true);
    setError(null);
    try {
      if (isNew) await register(String(form.get("full_name")), email, password);
      else await login(email, password);
      element.reset(); // Next.js keeps the last pages in memory, but not this password.
      router.replace(next);
    } catch (reason) {
      setError(messageOf(reason));
      setBusy(false);
    }
  }

  const other = isNew ? "/login" : "/register";
  const query = parameters.get("next") ? `?next=${encodeURIComponent(next)}` : "";
  return (
    <main className="mx-auto flex w-full max-w-md flex-1 flex-col justify-center gap-6 p-6">
      <Link href="/" className="self-center">
        <Logo className="text-2xl" />
      </Link>
      <Card>
        <CardHeader>
          <CardTitle>
            <h1>{isNew ? "Create an account" : "Log in"}</h1>
          </CardTitle>
          <CardDescription>
            {isNew ? "Only you can see the documents you upload." : "Welcome back."}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {checking ? (
            <p className="py-8 text-center text-muted-foreground">Loading…</p>
          ) : (
            // method="post": if the script has not loaded, the password must not go into the URL.
            <form method="post" onSubmit={submit} className="space-y-4">
              {hasEnded && !error && (
                <p role="status">Your session has ended. Please log in again.</p>
              )}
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
          )}
          <p className="text-center text-muted-foreground">
            {isNew ? "Already have an account?" : "New here?"}{" "}
            <Link
              href={other + query}
              className="font-medium text-foreground underline underline-offset-4"
            >
              {isNew ? "Log in" : "Create an account"}
            </Link>
          </p>
        </CardContent>
      </Card>
    </main>
  );
}
