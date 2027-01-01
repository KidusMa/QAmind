import type { Metadata } from "next";
import { DocumentReview } from "@/features/documents/document-review";

// Replaced by the real name once it has loaded.
export const metadata: Metadata = { title: "Document" };

export default async function Page({
  params,
  searchParams,
}: PageProps<"/projects/[projectId]/documents/[documentId]">) {
  const { documentId } = await params;
  const { start, end } = await searchParams;
  const range = start && end ? { start: Number(start), end: Number(end) } : null;
  return <DocumentReview key={`${documentId}-${start}`} documentId={documentId} linked={range} />;
}
