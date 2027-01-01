import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function plural(n: number, noun: string) {
  return `${n.toLocaleString()} ${noun}${n === 1 ? "" : "s"}`;
}

export function when(iso: string) {
  return new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

const RELATIVE = new Intl.RelativeTimeFormat("en", { numeric: "auto" });

/** “5 minutes ago”, or the date once it is more than a week old. */
export function ago(iso: string) {
  const minutes = (new Date(iso).getTime() - Date.now()) / 60_000;
  if (minutes > -1) return "just now";
  if (minutes > -60) return RELATIVE.format(Math.ceil(minutes), "minute");
  if (minutes > -60 * 24) return RELATIVE.format(Math.ceil(minutes / 60), "hour");
  if (minutes > -60 * 24 * 7) return RELATIVE.format(Math.ceil(minutes / 60 / 24), "day");
  return new Date(iso).toLocaleDateString(undefined, { dateStyle: "medium" });
}

export function day(iso: string) {
  return new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

export function percent(part: number, whole: number) {
  return whole ? Math.floor((100 * part) / whole) : 0;
}

export function fileSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}
