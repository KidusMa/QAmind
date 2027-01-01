"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Eye, EyeOff } from "lucide-react";
import { useState } from "react";
import { useSWRConfig } from "swr";
import { api, messageOf, useApi, type Options } from "@/lib/api";
import { Logo } from "@/components/layout/logo";
import { ThemeToggle } from "@/components/layout/theme-toggle";
import { Button } from "@/components/ui/button";
import { Field, FormError, Input } from "@/components/ui/field";
import { Showcase } from "./showcase";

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
    <div className="grid min-h-dvh lg:grid-cols-[minmax(26rem,1fr)_1.2fr]">
      <main className="flex flex-col px-6 py-6 sm:px-10">
        <div className="flex items-center justify-between">
          <Logo />
          <ThemeToggle />
        </div>
        <div className="mx-auto grid w-full max-w-sm flex-1 content-center gap-6 py-10">
          <div className="animate-rise">
            <h1 className="text-3xl font-semibold tracking-tight">{isNew ? "Create your account" : "Sign in"}</h1>
            <p className="mt-2 text-muted-foreground">
              {isNew ? "Find the gaps before anyone writes code." : "Pick up where your tests left off."}
            </p>
          </div>
          <form onSubmit={submit} className="grid animate-rise gap-4 stagger" style={{ "--i": 1 } as React.CSSProperties}>
            {isNew && (
              <Field label="Name">
                {(id) => <Input id={id} name="name" autoComplete="name" required maxLength={200} />}
              </Field>
            )}
            <Field label="Email">
              {(id) => <Input id={id} name="email" type="email" autoComplete="email" required />}
            </Field>
            <Field label="Password" hint={isNew ? "At least 10 characters." : undefined}>
              {(id) => <PasswordInput id={id} isNew={isNew} />}
            </Field>
            <FormError>{error}</FormError>
            <Button busy={busy} className="mt-1 h-11">
              {isNew ? "Create account" : "Sign in"}
            </Button>
          </form>
          {options?.oidc_name && (
            <>
              <p className="flex items-center gap-3 text-sm text-muted-foreground before:h-px before:flex-1 before:bg-border after:h-px after:flex-1 after:bg-border">
                or
              </p>
              <Button variant="outline" className="h-11" asChild>
                <a href="/api/auth/oidc/login">Continue with {options.oidc_name}</a>
              </Button>
            </>
          )}
          <p className="text-sm text-muted-foreground">
            {isNew ? (
              <>
                Already have an account?{" "}
                <Link href="/login" className="font-medium text-primary underline underline-offset-4">
                  Sign in
                </Link>
              </>
            ) : (
              options?.signup && (
                <>
                  New here?{" "}
                  <Link href="/register" className="font-medium text-primary underline underline-offset-4">
                    Create an account
                  </Link>
                </>
              )
            )}
          </p>
        </div>
      </main>
      <Showcase />
    </div>
  );
}

function PasswordInput({ id, isNew }: { id: string; isNew: boolean }) {
  const [shown, setShown] = useState(false);
  return (
    <span className="relative">
      <Input
        id={id}
        name="password"
        type={shown ? "text" : "password"}
        autoComplete={isNew ? "new-password" : "current-password"}
        minLength={isNew ? 10 : undefined}
        required
        className="pr-11"
      />
      <button
        type="button"
        aria-label={shown ? "Hide what you typed" : "Show what you type"}
        onClick={() => setShown(!shown)}
        className="absolute top-1/2 right-1.5 grid size-8 -translate-y-1/2 place-items-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground"
      >
        {shown ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
      </button>
    </span>
  );
}
