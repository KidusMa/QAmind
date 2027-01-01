import { RunReport } from "@/components/run-report";

export default async function Page({ params }: PageProps<"/projects/[projectId]/runs/[runId]">) {
  const { runId } = await params;
  return <RunReport key={runId} runId={runId} />;
}
