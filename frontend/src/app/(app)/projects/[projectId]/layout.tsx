import { ProjectFrame } from "@/components/layout/project-frame";

export default async function Layout({ children, params }: LayoutProps<"/projects/[projectId]">) {
  const { projectId } = await params;
  return <ProjectFrame projectId={projectId}>{children}</ProjectFrame>;
}
