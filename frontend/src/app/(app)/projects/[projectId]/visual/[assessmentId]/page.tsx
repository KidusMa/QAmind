import type { Metadata } from "next";
import { VisualDetail } from "@/features/assessments/visual-report";

// Replaced by the real name once it has loaded.
export const metadata: Metadata = { title: "Visual comparison" };

export default async function Page({ params }: PageProps<"/projects/[projectId]/visual/[assessmentId]">) {
  const { assessmentId } = await params;
  return <VisualDetail key={assessmentId} id={assessmentId} />;
}
