import Link from "next/link";
import { Logo } from "@/components/layout/logo";
import { Button } from "@/components/ui/button";

export default function NotFound() {
  return (
    <main className="grid min-h-dvh place-content-center justify-items-center gap-3 px-6 text-center">
      <Logo />
      <h1 className="mt-6 text-3xl font-semibold tracking-tight">There is no page here</h1>
      <p className="max-w-sm text-muted-foreground">The address may be wrong, or the page was removed.</p>
      <Button asChild className="mt-3">
        <Link href="/">See your projects</Link>
      </Button>
    </main>
  );
}
