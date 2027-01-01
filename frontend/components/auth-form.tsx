"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { useSWRConfig } from "swr";
import { api, messageOf, useApi, type Options } from "@/lib/api";
import { Logo } from "./shell";
import { Button } from "./ui/button";
import { Field, FormError, Input } from "./ui/field";

const SSO_ERRORS: Record<string, string> = {
  sso: "Single sign-on did not finish. Try again.",
  "sso-email": "Your identity provider did not confirm your email address, or another account already uses it.",
};

export function AuthForm({ mode }: { mode: "login" | "register" }) {
  const router = useRouter();
  const { mutate } = useSWRConfig();
  const failed = useSearchParams().get("error");
  const { data: options } = useApi<Options>("/auth/options");
  const [error, setError] = useState(failed ? (SSO_ERRORS[failed] ?? "") : "");
  const [busy, setBusy] = useState(false);
  const isNew = mode === "register";

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const user = await api(`/auth/${mode}`, "POST", Object.fromEntries(new FormData(event.currentTarget)));
      await mutate("/auth/me", user, { revalidate: false });
      router.replace("/");
    } catch (e) {
      setError(messageOf(e));
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto grid min-h-dvh w-full max-w-sm content-center gap-6 px-4 py-10">
      <div className="grid gap-2">
        <Logo />
        <h1 className="text-2xl font-semibold tracking-tight">{isNew ? "Create your account" : "Sign in"}</h1>
      </div>
      <form onSubmit={submit} className="grid gap-4">
        {isNew && (
          <Field label="Name">{(id) => <Input id={id} name="name" autoComplete="name" required maxLength={200} />}</Field>
        )}
        <Field label="Email">{(id) => <Input id={id} name="email" type="email" autoComplete="email" required />}</Field>
        <Field label="Password" hint={isNew ? "At least 10 characters." : undefined}>
          {(id) => (
            <Input
              id={id}
              name="password"
              type="password"
              autoComplete={isNew ? "new-password" : "current-password"}
              minLength={isNew ? 10 : undefined}
              required
            />
          )}
        </Field>
        <FormError>{error}</FormError>
        <Button disabled={busy}>{isNew ? "Create account" : "Sign in"}</Button>
      </form>
      {options?.oidc_name && (
        <Button variant="outline" asChild>
          <a href="/api/auth/oidc/login">Continue with {options.oidc_name}</a>
        </Button>
      )}
      <p className="text-sm text-muted-foreground">
        {isNew ? (
          <>
            Already have an account?{" "}
            <Link href="/login" className="text-primary underline underline-offset-4">
              Sign in
            </Link>
          </>
        ) : (
          options?.signup && (
            <>
              New here?{" "}
              <Link href="/register" className="text-primary underline underline-offset-4">
                Create an account
              </Link>
            </>
          )
        )}
      </p>
    </main>
  );
}
