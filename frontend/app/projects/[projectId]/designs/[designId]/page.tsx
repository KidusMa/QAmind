import { DesignReview } from "@/components/design-review";

export default async function Page({ params }: PageProps<"/projects/[projectId]/designs/[designId]">) {
  const { designId } = await params;
  return <DesignReview key={designId} designId={designId} />;
}
