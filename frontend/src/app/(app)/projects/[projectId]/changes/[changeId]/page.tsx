import type { Metadata } from "next";
import { ChangePlan } from "@/features/changes/change-plan";

// Replaced by the real name once it has loaded.
export const metadata: Metadata = { title: "Change" };

export default async function Page({ params }: PageProps<"/projects/[projectId]/changes/[changeId]">) {
  const { changeId } = await params;
  return <ChangePlan key={changeId} changeId={changeId} />;
}
