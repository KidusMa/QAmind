import {
  Activity,
  BookOpenText,
  Bug,
  FileText,
  FlaskConical,
  Gauge,
  GitCompare,
  LayoutDashboard,
  Palette,
  Play,
  ScanEye,
  Settings,
  ShieldCheck,
  Stamp,
  type LucideIcon,
} from "lucide-react";

export type Destination = {
  /** The end of the address, after the project. Documents live at the project's own address. */
  path: string;
  label: string;
  icon: LucideIcon;
  /** Press G, then this key. */
  key: string;
  owner?: boolean;
};

export const SECTIONS: { label: string | null; items: Destination[] }[] = [
  { label: null, items: [{ path: "/dashboard", label: "Dashboard", icon: LayoutDashboard, key: "h" }] },
  {
    label: "Understand",
    items: [
      { path: "", label: "Documents", icon: FileText, key: "d" },
      { path: "/designs", label: "Designs", icon: Palette, key: "e" },
      { path: "/knowledge", label: "Knowledge base", icon: BookOpenText, key: "k" },
    ],
  },
  {
    label: "Verify",
    items: [
      { path: "/tests", label: "Tests", icon: FlaskConical, key: "t" },
      { path: "/changes", label: "Regression", icon: GitCompare, key: "c" },
      { path: "/runs", label: "Runs", icon: Play, key: "r" },
      { path: "/bugs", label: "Bugs", icon: Bug, key: "b" },
      { path: "/visual", label: "Visual", icon: ScanEye, key: "v" },
      { path: "/performance", label: "Performance", icon: Gauge, key: "l" },
      { path: "/security", label: "Security", icon: ShieldCheck, key: "y" },
      { path: "/sign-off", label: "Sign-off", icon: Stamp, key: "o" },
    ],
  },
  {
    label: "Manage",
    items: [
      { path: "/activity", label: "Activity", icon: Activity, key: "a", owner: true },
      { path: "/settings", label: "Settings", icon: Settings, key: "s", owner: true },
    ],
  },
];
export const DESTINATIONS = SECTIONS.flatMap((s) => s.items);

/** Which destination an address belongs to. `base` is the project's address. */
export function isAt(pathname: string, base: string, { path }: Destination): boolean {
  if (path === "") return pathname === base || pathname.startsWith(`${base}/documents`);
  return pathname === base + path || pathname.startsWith(`${base}${path}/`);
}
