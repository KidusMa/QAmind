import { ChangePlan } from "@/components/change-plan";

export default async function Page({ params }: PageProps<"/projects/[projectId]/changes/[changeId]">) {
  const { changeId } = await params;
  return <ChangePlan key={changeId} changeId={changeId} />;
}
