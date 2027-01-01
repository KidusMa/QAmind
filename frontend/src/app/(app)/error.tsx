"use client";

import { useEffect } from "react";
import { Button } from "@/components/ui/button";

export default function ErrorPage({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => console.error(error), [error]);
  return (
    <main role="alert" className="grid flex-1 place-content-center justify-items-center gap-3 px-6 py-24 text-center">
      <h1 className="text-2xl font-semibold tracking-tight">This page stopped working</h1>
      <p className="max-w-sm text-muted-foreground">
        Your data is safe. Try the page again, and if it keeps failing, reload the browser.
      </p>
      <Button className="mt-3" onClick={reset}>
        Try again
      </Button>
    </main>
  );
}
