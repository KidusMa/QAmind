import type { Metadata } from "next";
import { SecurityDetail } from "@/features/assessments/security-report";

// Replaced by the real name once it has loaded.
export const metadata: Metadata = { title: "Security scan" };

export default async function Page({ params }: PageProps<"/projects/[projectId]/security/[assessmentId]">) {
  const { assessmentId } = await params;
  return <SecurityDetail key={assessmentId} id={assessmentId} />;
}
