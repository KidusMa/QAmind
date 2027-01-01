"use client";

import { Check, ChevronsUpDown, FolderKanban, LogOut } from "lucide-react";
import Link from "next/link";
import { useParams, usePathname, useRouter } from "next/navigation";
import { ViewTransition } from "react";
import { useApi, type Project, type User } from "@/lib/api";
import { useSignOut } from "@/lib/session";
import { cn } from "@/lib/utils";
import { Menu, MenuContent, MenuItem, MenuLabel, MenuSeparator, MenuTrigger } from "../ui/menu";
import { Skeleton } from "../ui/skeleton";
import { Tooltip } from "../ui/tooltip";
import { Logo } from "./logo";
import { isAt, SECTIONS } from "./navigation";

const HUES = [186, 158, 212, 42, 14, 262];

/** A square with the first letters of a name. The same name always gets the same colour. */
export function Initials({ name, round, className }: { name: string; round?: boolean; className?: string }) {
  const letters = name.trim().split(/\s+/).slice(0, 2).map((w) => [...w][0]).join("");
  const hue = HUES[[...name].reduce((sum, c) => sum + (c.codePointAt(0) ?? 0), 0) % HUES.length];
  return (
    <span
      aria-hidden
      className={cn(
        "grid size-8 shrink-0 place-items-center text-xs font-semibold text-white uppercase",
        round ? "rounded-full" : "rounded-lg",
        className,
      )}
      style={{ background: `linear-gradient(140deg, oklch(0.58 0.1 ${hue}), oklch(0.4 0.08 ${hue + 24}))` }}
    >
      {letters}
    </span>
  );
}

/** The navigation down the side. `compact` leaves only the icons; `onNavigate` closes the drawer on phones. */
export function Sidebar({ user, compact, onNavigate }: { user: User; compact?: boolean; onNavigate?: () => void }) {
  const { projectId } = useParams<{ projectId?: string }>();
  const { data: projects } = useApi<Project[]>("/projects");
  const { data: loaded } = useApi<Project>(projectId ? `/projects/${projectId}` : null);
  const project = loaded ?? projects?.find((p) => p.id === projectId);

  return (
    <div className="flex h-full flex-col">
      <div className={cn("flex h-14 shrink-0 items-center px-4", compact && "justify-center px-0")}>
        <Link href="/" onClick={onNavigate} className="rounded-md">
          <Logo compact={compact} />
          <span className="sr-only">, all projects</span>
        </Link>
      </div>
      {projectId ? (
        <>
          <ProjectSwitcher project={project} projects={projects} compact={compact} onNavigate={onNavigate} />
          <ProjectLinks projectId={projectId} owner={project?.role === "owner"} compact={compact} onNavigate={onNavigate} />
        </>
      ) : (
        <ProjectList projects={projects} compact={compact} onNavigate={onNavigate} />
      )}
      <UserMenu user={user} compact={compact} />
    </div>
  );
}

function NavLink({
  href,
  label,
  active,
  compact,
  icon,
  keys,
  onNavigate,
}: {
  href: string;
  label: string;
  active: boolean;
  compact?: boolean;
  icon: React.ReactNode;
  keys?: string[];
  onNavigate?: () => void;
}) {
  return (
    <Tooltip text={label} keys={keys} side="right" disabled={!compact}>
      <Link
        href={href}
        onClick={onNavigate}
        aria-current={active ? "page" : undefined}
        aria-label={compact ? label : undefined}
        className={cn(
          "group/link relative flex h-9 items-center [@media(max-height:820px)]:h-8 gap-3 rounded-lg px-3 text-sm text-muted-foreground transition-colors hover:text-foreground",
          active && "font-medium text-foreground",
          compact && "justify-center px-0",
        )}
      >
        {active ? (
          <ViewTransition name={onNavigate ? "nav-drawer" : "nav"} share="auto" default="none">
            <span aria-hidden className="absolute inset-0 rounded-lg border bg-card shadow-card" />
          </ViewTransition>
        ) : (
          <span aria-hidden className="absolute inset-0 rounded-lg transition-colors group-hover/link:bg-muted" />
        )}
        <span
          className={cn(
            "relative transition-[color,transform] group-hover/link:scale-110 [&_svg]:size-4.5",
            active && "text-primary",
          )}
        >
          {icon}
        </span>
        {!compact && <span className="relative min-w-0 truncate">{label}</span>}
      </Link>
    </Tooltip>
  );
}

function ProjectLinks({
  projectId,
  owner,
  compact,
  onNavigate,
}: {
  projectId: string;
  owner: boolean;
  compact?: boolean;
  onNavigate?: () => void;
}) {
  const pathname = usePathname();
  const base = `/projects/${projectId}`;
  return (
    <nav aria-label="Project" className="flex-1 overflow-y-auto px-3 pt-1 pb-4">
      {SECTIONS.map((section) => {
        const items = section.items.filter((i) => owner || !i.owner);
        if (!items.length) return null;
        return (
          <div key={section.label} className="pt-3 first:pt-1">
            {section.label &&
              (compact ? (
                <hr aria-hidden className="mx-2 mb-3" />
              ) : (
                <p className="px-3 pb-1.5 text-xs font-medium text-muted-foreground">{section.label}</p>
              ))}
            <ul className="grid gap-0.5">
              {items.map((item) => (
                <li key={item.path}>
                  <NavLink
                    href={base + item.path}
                    label={item.label}
                    active={isAt(pathname, base, item)}
                    compact={compact}
                    icon={<item.icon aria-hidden />}
                    keys={["G", item.key.toUpperCase()]}
                    onNavigate={onNavigate}
                  />
                </li>
              ))}
            </ul>
          </div>
        );
      })}
    </nav>
  );
}

function ProjectList({
  projects,
  compact,
  onNavigate,
}: {
  projects: Project[] | undefined;
  compact?: boolean;
  onNavigate?: () => void;
}) {
  return (
    <nav aria-label="Projects" className="flex-1 overflow-y-auto px-3 pt-2">
      <ul className="grid gap-0.5">
        <li>
          <NavLink href="/" label="All projects" active compact={compact} icon={<FolderKanban aria-hidden />} onNavigate={onNavigate} />
        </li>
        {!compact && !!projects?.length && (
          <li aria-hidden className="px-3 pt-4 pb-1.5 text-xs font-medium text-muted-foreground">
            Your projects
          </li>
        )}
        {projects?.slice(0, 12).map((p) => (
          <li key={p.id}>
            <NavLink
              href={`/projects/${p.id}/dashboard`}
              label={p.name}
              active={false}
              compact={compact}
              icon={<Initials name={p.name} className="size-5 rounded text-[0.5625rem]" />}
              onNavigate={onNavigate}
            />
          </li>
        ))}
      </ul>
    </nav>
  );
}

function ProjectSwitcher({
  project,
  projects,
  compact,
  onNavigate,
}: {
  project: Project | undefined;
  projects: Project[] | undefined;
  compact?: boolean;
  onNavigate?: () => void;
}) {
  const router = useRouter();
  const go = (href: string) => {
    onNavigate?.();
    router.push(href);
  };
  if (!project) return <Skeleton className="mx-3 my-1 h-12 rounded-lg" />;
  return (
    <Menu>
      <MenuTrigger asChild>
        <button
          className={cn(
            "mx-3 my-1 flex items-center gap-2.5 rounded-lg border bg-card p-2 text-left text-sm shadow-card transition-colors hover:border-input data-[state=open]:border-input",
            compact && "justify-center border-transparent bg-transparent p-1 shadow-none",
          )}
        >
          <Initials name={project.name} />
          <span className="sr-only">Switch project{compact && `, now ${project.name}`}</span>
          {!compact && (
            <>
              <span className="min-w-0 flex-1">
                <span className="block truncate font-medium">{project.name}</span>
                <span className="block text-xs text-muted-foreground capitalize">{project.role}</span>
              </span>
              <ChevronsUpDown aria-hidden className="size-4 text-muted-foreground" />
            </>
          )}
        </button>
      </MenuTrigger>
      <MenuContent align="start" className="w-64">
        <MenuLabel>Switch project</MenuLabel>
        {projects?.map((p) => (
          <MenuItem key={p.id} onSelect={() => go(`/projects/${p.id}/dashboard`)}>
            <Initials name={p.name} className="size-6 rounded-md text-[0.625rem]" />
            <span className="min-w-0 flex-1 truncate">{p.name}</span>
            {p.id === project.id && <Check aria-label="Open now" />}
          </MenuItem>
        ))}
        <MenuSeparator />
        <MenuItem onSelect={() => go("/")}>
          <FolderKanban /> All projects
        </MenuItem>
      </MenuContent>
    </Menu>
  );
}

function UserMenu({ user, compact }: { user: User; compact?: boolean }) {
  const signOut = useSignOut();
  return (
    <div className="border-t p-3">
      <Menu>
        <MenuTrigger asChild>
          <button
            className={cn(
              "flex w-full items-center gap-2.5 rounded-lg p-1.5 text-left text-sm transition-colors hover:bg-muted data-[state=open]:bg-muted",
              compact && "justify-center",
            )}
          >
            <Initials name={user.name} round />
            <span className="sr-only">Account{compact && ` of ${user.name}`}</span>
            {!compact && (
              <span className="min-w-0">
                <span className="block truncate font-medium">{user.name}</span>
                <span className="block truncate text-xs text-muted-foreground">{user.email}</span>
              </span>
            )}
          </button>
        </MenuTrigger>
        <MenuContent side="top" align="start" className="w-60">
          <MenuItem onSelect={signOut}>
            <LogOut /> Sign out
          </MenuItem>
        </MenuContent>
      </Menu>
    </div>
  );
}
