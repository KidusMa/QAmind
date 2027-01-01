import type { Metadata } from "next";
import { RunsPage } from "@/features/runs/runs-page";

export const metadata: Metadata = { title: "Runs" };

export default function Page() {
  return <RunsPage />;
}
