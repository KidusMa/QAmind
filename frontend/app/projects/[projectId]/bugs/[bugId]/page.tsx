import { BugReport } from "@/components/bug-report";

export default async function Page({ params }: PageProps<"/projects/[projectId]/bugs/[bugId]">) {
  const { bugId } = await params;
  return <BugReport key={bugId} bugId={bugId} />;
}
