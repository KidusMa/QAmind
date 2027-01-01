import type { Metadata } from "next";
import { DesignReview } from "@/features/designs/design-review";

// Replaced by the real name once it has loaded.
export const metadata: Metadata = { title: "Design" };

export default async function Page({ params }: PageProps<"/projects/[projectId]/designs/[designId]">) {
  const { designId } = await params;
  return <DesignReview key={designId} designId={designId} />;
}
