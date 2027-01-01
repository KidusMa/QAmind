import { ProjectFrame } from "@/components/project-frame";

export default async function Layout({ children, params }: LayoutProps<"/projects/[projectId]">) {
  const { projectId } = await params;
  return <ProjectFrame projectId={projectId}>{children}</ProjectFrame>;
}
