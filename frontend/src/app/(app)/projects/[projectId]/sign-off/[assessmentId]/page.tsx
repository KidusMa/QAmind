import type { Metadata } from "next";
import { SignOffDetail } from "@/features/assessments/sign-off-report";

// Replaced by the real name once it has loaded.
export const metadata: Metadata = { title: "Release sign-off" };

export default async function Page({ params }: PageProps<"/projects/[projectId]/sign-off/[assessmentId]">) {
  const { assessmentId } = await params;
  return <SignOffDetail key={assessmentId} id={assessmentId} />;
}
