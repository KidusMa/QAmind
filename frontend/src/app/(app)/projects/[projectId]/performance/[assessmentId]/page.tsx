import type { Metadata } from "next";
import { PerformanceDetail } from "@/features/assessments/performance-report";

// Replaced by the real name once it has loaded.
export const metadata: Metadata = { title: "Performance test" };

export default async function Page({ params }: PageProps<"/projects/[projectId]/performance/[assessmentId]">) {
  const { assessmentId } = await params;
  return <PerformanceDetail key={assessmentId} id={assessmentId} />;
}
