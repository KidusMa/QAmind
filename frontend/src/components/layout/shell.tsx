"use client";

import { Menu as MenuIcon, PanelLeft, Search } from "lucide-react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useParams, usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { useApi, type Project, type User } from "@/lib/api";
import { useKeys, useModKey } from "@/lib/hooks";
import { useStored } from "@/lib/use-stored";
import { cn } from "@/lib/utils";
import { Breadcrumbs, type Crumb } from "../ui/breadcrumbs";
import { Button } from "../ui/button";
import { Drawer } from "../ui/dialog";
import { Kbd } from "../ui/kbd";
import { Loading, Skeleton } from "../ui/skeleton";
import { LoadError } from "../ui/states";
import { Tooltip } from "../ui/tooltip";
import { Logo } from "./logo";
import { DESTINATIONS, isAt } from "./navigation";
import { Sidebar } from "./sidebar";
import { ThemeToggle } from "./theme-toggle";

// Neither is needed until someone asks for it.
const CommandPalette = dynamic(() => import("./command-palette").then((m) => m.CommandPalette), { ssr: false });
const ShortcutHelp = dynamic(() => import("./shortcut-help").then((m) => m.ShortcutHelp), { ssr: false });

/** The frame around every signed-in page. Sends anyone else to the sign-in page. */
export function Shell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const { data: user, error } = useApi<User>("/auth/me");
  const [compact, setCompact] = useStored("qamind:sidebar-compact", false);
  const [drawer, setDrawer] = useState(false);
  const [palette, setPalette] = useState(false);
  const [help, setHelp] = useState(false);

  useEffect(() => {
    if (error?.status === 401) router.replace("/login");
  }, [error, router]);

  useEffect(() => {
    const open = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPalette((on) => !on);
      }
    };
    window.addEventListener("keydown", open);
    return () => window.removeEventListener("keydown", open);
  }, []);
  useShortcuts({ onHelp: () => setHelp(true), onSidebar: () => setCompact(!compact) });

  if (!user) {
    return error && error.status !== 401 ? (
      <LoadError error={error} className="mx-auto mt-24 w-full max-w-lg" />
    ) : (
      <ShellSkeleton />
    );
  }
  return (
    <div className="flex min-h-dvh">
      <a
        href="#content"
        className="fixed top-2 left-2 z-60 -translate-y-20 rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground focus:translate-y-0"
      >
        Skip to content
      </a>
      <aside
        style={{ viewTransitionName: "sidebar" }}
        className={cn(
          "sticky top-0 z-30 hidden h-dvh shrink-0 border-r bg-background transition-[width] duration-300 lg:block",
          compact ? "w-17" : "w-62",
        )}
      >
        <Sidebar user={user} compact={compact} />
      </aside>
      <div className="flex min-w-0 flex-1 flex-col pb-16 lg:pb-0">
        <header
          style={{ viewTransitionName: "topbar" }}
          className="glass sticky top-0 z-30 flex h-14 shrink-0 items-center gap-2 border-b px-3 sm:px-5"
        >
          <Tooltip text={compact ? "Widen the sidebar" : "Shrink the sidebar"} keys={["["]} side="bottom">
            <Button
              variant="ghost"
              size="icon-sm"
              className="max-lg:hidden"
              aria-label={compact ? "Widen the sidebar" : "Shrink the sidebar"}
              onClick={() => setCompact(!compact)}
            >
              <PanelLeft />
            </Button>
          </Tooltip>
          <Link href="/" className="rounded-md px-1 lg:hidden">
            <Logo compact />
            <span className="sr-only">, all projects</span>
          </Link>
          <Trail />
          <span className="flex-1" />
          <SearchButton onClick={() => setPalette(true)} />
          <ThemeToggle />
        </header>
        {children}
      </div>
      <TabBar onMenu={() => setDrawer(true)} />
      <Drawer side="left" open={drawer} onOpenChange={setDrawer} title="Menu">
        <Sidebar user={user} onNavigate={() => setDrawer(false)} />
      </Drawer>
      {palette && <CommandPalette onClose={() => setPalette(false)} onHelp={() => setHelp(true)} />}
      {help && <ShortcutHelp onClose={() => setHelp(false)} />}
    </div>
  );
}

function SearchButton({ onClick }: { onClick: () => void }) {
  const mod = useModKey();
  return (
    <button
      onClick={onClick}
      className="group flex h-9 items-center gap-2 rounded-lg border bg-card/70 px-2.5 text-sm text-muted-foreground transition-colors hover:border-input hover:text-foreground sm:w-56"
    >
      <Search aria-hidden className="size-4" />
      <span className="flex-1 text-left max-sm:sr-only">
        Search<span className="sr-only"> and commands</span>
      </span>
      <Kbd keys={[mod, "K"]} className="max-sm:hidden" />
    </button>
  );
}

/** G and a letter goes to a page, / to the search box of this page. */
function useShortcuts({ onHelp, onSidebar }: { onHelp: () => void; onSidebar: () => void }) {
  const router = useRouter();
  const { projectId } = useParams<{ projectId?: string }>();
  const { data: project } = useApi<Project>(projectId ? `/projects/${projectId}` : null);
  const goingUntil = useRef(0);

  useKeys((e) => {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    const key = e.key.toLowerCase();
    if (Date.now() < goingUntil.current) {
      goingUntil.current = 0;
      if (key === "p") return router.push("/");
      const to = DESTINATIONS.find((d) => d.key === key && (!d.owner || project?.role === "owner"));
      if (to && projectId) router.push(`/projects/${projectId}${to.path}`);
      return;
    }
    if (key === "g") goingUntil.current = Date.now() + 1200;
    else if (key === "?") onHelp();
    else if (key === "[") onSidebar();
    else if (key === "/") {
      const box = document.querySelector<HTMLInputElement>("[data-page-search]");
      if (box) {
        e.preventDefault();
        box.focus();
      }
    }
  });
}

const NAMES: Record<string, (row: { number: number; title: string }) => string> = {
  runs: (r) => `Run ${r.number}`,
  bugs: (r) => `BUG-${r.number}`,
  changes: (r) => `Change ${r.number}`,
  designs: (r) => r.title,
  documents: (r) => r.title,
  performance: (r) => `Performance test ${r.number}`,
  security: (r) => `Security scan ${r.number}`,
  "sign-off": (r) => r.title,
  visual: (r) => `Visual comparison ${r.number}`,
};
/** Pages whose things have another address in the API than in the browser. */
const SOURCES: Record<string, string> = {
  performance: "assessments",
  security: "assessments",
  "sign-off": "assessments",
  visual: "assessments",
};

/** Where you are: project, page, and the thing that is open. */
function Trail() {
  const pathname = usePathname();
  const { projectId } = useParams<{ projectId?: string }>();
  const base = `/projects/${projectId}`;
  const [kind, id] = projectId ? pathname.slice(base.length + 1).split("/") : [];
  const { data: project } = useApi<Project>(projectId ? base : null);
  // The page itself loads the same address, so this adds no request.
  const { data: row } = useApi<{ number: number; title: string }>(id ? `${base}/${SOURCES[kind] ?? kind}/${id}` : null);
  if (!projectId) return <Breadcrumbs items={[{ label: "Projects" }]} />;

  const at = DESTINATIONS.find((d) => isAt(pathname, base, d));
  const items: Crumb[] = [];
  if (at) items.push({ label: at.label, href: id ? base + at.path : undefined });
  if (id) items.push({ label: row && NAMES[kind] ? NAMES[kind](row) : "…" });
  return (
    <>
      <span className="truncate text-sm text-muted-foreground max-md:hidden">{project?.name}</span>
      <span aria-hidden className="text-border max-md:hidden">
        /
      </span>
      <Breadcrumbs items={items} />
    </>
  );
}

const TABS = ["/dashboard", "/tests", "/runs", "/bugs"];

/** On phones and tablets, the main pages are within reach of the thumb. */
function TabBar({ onMenu }: { onMenu: () => void }) {
  const pathname = usePathname();
  const { projectId } = useParams<{ projectId?: string }>();
  const base = `/projects/${projectId}`;
  const cell =
    "flex min-h-14 flex-1 flex-col items-center justify-center gap-1 text-[0.6875rem] text-muted-foreground transition-colors [&_svg]:size-5";
  return (
    <nav
      aria-label="Main pages"
      style={{ viewTransitionName: "tabbar" }}
      className="glass fixed inset-x-0 bottom-0 z-30 flex border-t pb-[env(safe-area-inset-bottom)] lg:hidden"
    >
      {projectId &&
        TABS.map((path) => {
          const to = DESTINATIONS.find((d) => d.path === path)!;
          const active = isAt(pathname, base, to);
          return (
            <Link
              key={path}
              href={base + path}
              aria-current={active ? "page" : undefined}
              className={cn(cell, active && "font-medium text-primary")}
            >
              <to.icon aria-hidden />
              {to.label}
            </Link>
          );
        })}
      <button onClick={onMenu} className={cell}>
        <MenuIcon aria-hidden />
        Menu
      </button>
    </nav>
  );
}

function ShellSkeleton() {
  return (
    <Loading className="flex min-h-dvh">
      <div className="hidden w-62 shrink-0 flex-col gap-3 border-r p-4 lg:flex">
        <Skeleton className="mb-3 h-7 w-24" />
        <Skeleton className="mb-3 h-12 rounded-lg" />
        {[0, 1, 2, 3, 4, 5].map((n) => (
          <Skeleton key={n} className="h-8 rounded-lg" />
        ))}
      </div>
      <div className="flex-1">
        <div className="h-14 border-b" />
        <div className="mx-auto grid max-w-6xl gap-6 px-4 py-8 sm:px-8">
          <Skeleton className="h-8 w-56" />
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {[0, 1, 2].map((n) => (
              <Skeleton key={n} className="h-40 rounded-xl" />
            ))}
          </div>
        </div>
      </div>
    </Loading>
  );
}
