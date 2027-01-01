"use client";

import { Command } from "cmdk";
import {
  BookOpenText,
  Bug,
  FileText,
  FlaskConical,
  FolderKanban,
  GitCompare,
  Keyboard,
  LoaderCircle,
  LogOut,
  Moon,
  Palette,
  Play,
  Search,
  Sun,
} from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { Dialog } from "radix-ui";
import { useState } from "react";
import {
  CATEGORIES,
  KINDS,
  useApi,
  type BugSummary,
  type ChangeSummary,
  type DesignListed,
  type Doc,
  type Project,
  type Run,
  type TestCase,
} from "@/lib/api";
import { useSignOut } from "@/lib/session";
import { isDark, useTheme } from "@/lib/theme";
import { ago, plural } from "@/lib/utils";
import { BUG_STATUS } from "@/features/bugs/bug-labels";
import { RUN_STATUS } from "@/features/runs/outcome";
import { Kbd } from "../ui/kbd";
import { DESTINATIONS } from "./navigation";
import { Initials } from "./sidebar";

type Hit = { id: string; name: string; note: string; href: string };

const MOST = 6; // per kind

/** Search for anything in the project, go anywhere, and do common things, without leaving the keyboard. */
export function CommandPalette({ onClose, onHelp }: { onClose: () => void; onHelp: () => void }) {
  const router = useRouter();
  const { projectId } = useParams<{ projectId?: string }>();
  const { setTheme } = useTheme();
  const signOut = useSignOut();
  const [search, setSearch] = useState("");
  const { data: projects } = useApi<Project[]>("/projects");
  const project = projects?.find((p) => p.id === projectId);
  const words = search.trim().toLowerCase();
  const { groups, loading } = useHits(projectId, words);

  const go = (href: string) => () => {
    onClose();
    router.push(href);
  };
  const then = (action: () => void) => () => {
    onClose();
    action();
  };
  const matches = (text: string) => words.split(/\s+/).every((w) => text.toLowerCase().includes(w));

  const pages = DESTINATIONS.filter(
    (d) => projectId && (!d.owner || project?.role === "owner") && matches(`${d.label} go to`),
  );
  const shownProjects = (projects ?? []).filter((p) => p.id !== projectId && matches(p.name)).slice(0, MOST);
  const dark = isDark();
  const actions = [
    {
      name: dark ? "Switch to light mode" : "Switch to dark mode",
      icon: dark ? Sun : Moon,
      run: then(() => setTheme(dark ? "light" : "dark")),
    },
    { name: "Show keyboard shortcuts", icon: Keyboard, run: then(onHelp), keys: ["?"] },
    { name: "Sign out", icon: LogOut, run: then(signOut) },
  ].filter((a) => matches(a.name));

  return (
    <Dialog.Root open onOpenChange={(open) => !open && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 animate-fade bg-[#06141799] backdrop-blur-[3px]" />
        <Dialog.Content
          aria-describedby={undefined}
          className="glass fixed inset-x-3 top-[max(0.75rem,12dvh)] z-50 mx-auto max-w-2xl origin-top animate-pop overflow-hidden rounded-2xl border shadow-overlay"
        >
          <Dialog.Title className="sr-only">Search and commands</Dialog.Title>
          <Command shouldFilter={false} loop label="Search and commands">
            <div className="flex items-center gap-3 border-b px-4">
              {loading && words ? (
                <LoaderCircle aria-hidden className="size-4.5 shrink-0 animate-spin text-muted-foreground" />
              ) : (
                <Search aria-hidden className="size-4.5 shrink-0 text-muted-foreground" />
              )}
              <Command.Input
                autoFocus
                value={search}
                onValueChange={setSearch}
                placeholder={project ? `Search ${project.name} or type a command` : "Search projects or type a command"}
                className="h-14 w-full bg-transparent text-base outline-none placeholder:text-muted-foreground"
              />
              <Kbd keys={["Esc"]} className="max-sm:hidden" />
            </div>
            <Command.List className="max-h-[min(26rem,60dvh)] scroll-py-2 overflow-y-auto p-2">
              <Command.Empty className="px-4 py-10 text-center text-sm text-muted-foreground">
                {loading ? "Searching…" : `Nothing is called “${search.trim()}”.`}
              </Command.Empty>
              {groups.map(({ label, icon: Icon, hits }) => (
                <Group key={label} heading={label}>
                  {hits.map((h) => (
                    <Item key={h.id} value={h.id} onSelect={go(h.href)} icon={<Icon />} note={h.note}>
                      {h.name}
                    </Item>
                  ))}
                </Group>
              ))}
              {projectId && words.length > 2 && (
                <Group heading="Meaning">
                  <Item
                    value="knowledge-search"
                    icon={<BookOpenText />}
                    onSelect={go(`/projects/${projectId}/knowledge?q=${encodeURIComponent(search.trim())}`)}
                  >
                    Look for “{search.trim()}” in the knowledge base
                  </Item>
                </Group>
              )}
              {pages.length > 0 && (
                <Group heading="Go to">
                  {pages.map((d) => (
                    <Item
                      key={d.path}
                      value={`page-${d.label}`}
                      icon={<d.icon />}
                      onSelect={go(`/projects/${projectId}${d.path}`)}
                      keys={["G", d.key.toUpperCase()]}
                    >
                      {d.label}
                    </Item>
                  ))}
                </Group>
              )}
              {(shownProjects.length > 0 || matches("All projects")) && (
                <Group heading="Projects">
                  {shownProjects.map((p) => (
                    <Item
                      key={p.id}
                      value={p.id}
                      icon={<Initials name={p.name} className="size-5 rounded text-[0.5625rem]" />}
                      note={plural(p.document_count, "document")}
                      onSelect={go(`/projects/${p.id}/dashboard`)}
                    >
                      {p.name}
                    </Item>
                  ))}
                  {matches("All projects") && (
                    <Item value="all-projects" icon={<FolderKanban />} onSelect={go("/")} keys={["G", "P"]}>
                      All projects
                    </Item>
                  )}
                </Group>
              )}
              {actions.length > 0 && (
                <Group heading="Commands">
                  {actions.map((a) => (
                    <Item key={a.name} value={a.name} icon={<a.icon />} onSelect={a.run} keys={a.keys}>
                      {a.name}
                    </Item>
                  ))}
                </Group>
              )}
            </Command.List>
          </Command>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

/** Loads the project's lists once the palette is open, and searches them here. */
function useHits(projectId: string | undefined, words: string) {
  const base = projectId ? `/projects/${projectId}` : null;
  const at = (path: string) => base && base + path;
  const documents = useApi<Doc[]>(at("/documents"));
  const designs = useApi<DesignListed[]>(at("/designs"));
  const tests = useApi<TestCase[]>(at("/tests"));
  const bugs = useApi<BugSummary[]>(at("/bugs"));
  const runs = useApi<Run[]>(at("/runs"));
  const changes = useApi<ChangeSummary[]>(at("/changes"));

  const loading = [documents, designs, tests, bugs, runs, changes].some((r) => r.isLoading);
  if (!words || !base) return { groups: [], loading };
  const terms = words.split(/\s+/);
  const find = (hits: Hit[] | undefined) =>
    (hits ?? []).filter((h) => terms.every((t) => `${h.name} ${h.note}`.toLowerCase().includes(t))).slice(0, MOST);

  const groups = [
    {
      label: "Documents",
      icon: FileText,
      hits: find(
        documents.data
          ?.filter((d) => d.status === "ready")
          .map((d) => ({ id: d.id, name: d.title, note: KINDS[d.kind], href: `${base}/documents/${d.id}` })),
      ),
    },
    {
      label: "Designs",
      icon: Palette,
      hits: find(
        designs.data
          ?.filter((d) => d.imports > 0)
          .map((d) => ({ id: d.id, name: d.title, note: plural(d.screen_count, "screen"), href: `${base}/designs/${d.id}` })),
      ),
    },
    {
      label: "Bugs",
      icon: Bug,
      hits: find(
        bugs.data?.map((b) => ({
          id: b.id,
          name: b.title,
          note: `BUG-${b.number}, ${BUG_STATUS[b.status].toLowerCase()}`,
          href: `${base}/bugs/${b.id}`,
        })),
      ),
    },
    {
      label: "Tests",
      icon: FlaskConical,
      hits: find(
        tests.data?.map((t) => ({
          id: t.id,
          name: t.title,
          note: `TC-${t.number}, ${CATEGORIES[t.category].toLowerCase()}`,
          href: `${base}/tests?open=${t.id}`,
        })),
      ),
    },
    {
      label: "Changes",
      icon: GitCompare,
      hits: find(
        changes.data?.map((c) => ({ id: c.id, name: c.title, note: `Change ${c.number}`, href: `${base}/changes/${c.id}` })),
      ),
    },
    {
      label: "Runs",
      icon: Play,
      hits: find(
        runs.data?.map((r) => ({
          id: r.id,
          name: `Run ${r.number}`,
          note: `${RUN_STATUS[r.status]}, ${ago(r.created_at)}`,
          href: `${base}/runs/${r.id}`,
        })),
      ),
    },
  ].filter((g) => g.hits.length);
  return { groups, loading };
}

function Group({ heading, children }: { heading: string; children: React.ReactNode }) {
  return (
    <Command.Group
      heading={heading}
      className="[&_[cmdk-group-heading]]:px-3 [&_[cmdk-group-heading]]:pt-3 [&_[cmdk-group-heading]]:pb-1.5 [&_[cmdk-group-heading]]:text-xs [&_[cmdk-group-heading]]:font-medium [&_[cmdk-group-heading]]:text-muted-foreground"
    >
      {children}
    </Command.Group>
  );
}

function Item({
  value,
  icon,
  note,
  keys,
  onSelect,
  children,
}: {
  value: string;
  icon: React.ReactNode;
  note?: string;
  keys?: string[];
  onSelect: () => void;
  children: React.ReactNode;
}) {
  return (
    <Command.Item
      value={value}
      onSelect={onSelect}
      className="flex cursor-pointer items-center gap-3 rounded-lg px-3 py-2.5 text-sm select-none data-[selected=true]:bg-primary-soft [&_svg]:size-4 [&_svg]:shrink-0 [&_svg]:text-muted-foreground data-[selected=true]:[&_svg]:text-primary"
    >
      {icon}
      <span className="min-w-0 flex-1 truncate">{children}</span>
      {note && <span className="shrink-0 text-xs text-muted-foreground max-sm:hidden">{note}</span>}
      {keys && <Kbd keys={keys} className="max-sm:hidden" />}
    </Command.Item>
  );
}
