import type { Metadata } from "next";
import { BugReport } from "@/features/bugs/bug-report";

// Replaced by the real name once it has loaded.
export const metadata: Metadata = { title: "Bug" };

export default async function Page({ params }: PageProps<"/projects/[projectId]/bugs/[bugId]">) {
  const { bugId } = await params;
  return <BugReport key={bugId} bugId={bugId} />;
}
