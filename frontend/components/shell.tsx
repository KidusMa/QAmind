"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { useSWRConfig } from "swr";
import { api, useApi, type User } from "@/lib/api";
import { Button } from "./ui/button";

export function Logo() {
  return (
    <span className="text-lg font-semibold tracking-tight">
      <span className="bg-marker px-1 text-marker-ink">QA</span>Mind
    </span>
  );
}

/** Top bar for signed-in pages. Sends anyone else to the sign-in page. */
export function Shell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const { mutate } = useSWRConfig();
  const { data: user, error } = useApi<User>("/auth/me");

  useEffect(() => {
    if (error?.status === 401) router.replace("/login");
  }, [error, router]);

  async function signOut() {
    await api("/auth/logout", "POST");
    await mutate(() => true, undefined, { revalidate: false });
    router.replace("/login");
  }

  if (!user) {
    return (
      <p className="p-8 text-muted-foreground" role="status">
        {error && error.status !== 401 ? error.message : "Loading…"}
      </p>
    );
  }
  return (
    <div className="flex min-h-dvh flex-col">
      <header className="flex h-14 shrink-0 items-center justify-between gap-4 border-b bg-card px-4 sm:px-6">
        <Link href="/" aria-label="QAMind, all projects">
          <Logo />
        </Link>
        <div className="flex min-w-0 items-center gap-2">
          <span className="truncate text-sm text-muted-foreground">{user.name}</span>
          <Button variant="ghost" size="sm" onClick={signOut}>
            Sign out
          </Button>
        </div>
      </header>
      {children}
    </div>
  );
}
