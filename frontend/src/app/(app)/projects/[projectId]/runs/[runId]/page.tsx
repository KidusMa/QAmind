import type { Metadata } from "next";
import { RunReport } from "@/features/runs/run-report";

// Replaced by the real name once it has loaded.
export const metadata: Metadata = { title: "Test run" };

export default async function Page({ params }: PageProps<"/projects/[projectId]/runs/[runId]">) {
  const { runId } = await params;
  return <RunReport key={runId} runId={runId} />;
}
