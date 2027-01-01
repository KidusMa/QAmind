import type { Metadata } from "next";
import { KnowledgePage } from "@/features/knowledge/knowledge-page";

export const metadata: Metadata = { title: "Knowledge base" };

export default async function Page({ searchParams }: PageProps<"/projects/[projectId]/knowledge">) {
  const { q } = await searchParams;
  const question = typeof q === "string" ? q : "";
  return <KnowledgePage key={question} asked={question} />;
}
