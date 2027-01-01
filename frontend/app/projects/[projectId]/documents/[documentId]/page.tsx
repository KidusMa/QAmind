import { DocumentReview } from "@/components/document-review";

export default async function Page({
  params,
  searchParams,
}: PageProps<"/projects/[projectId]/documents/[documentId]">) {
  const { documentId } = await params;
  const { start, end } = await searchParams;
  const range = start && end ? { start: Number(start), end: Number(end) } : null;
  return <DocumentReview key={`${documentId}-${start}`} documentId={documentId} linked={range} />;
}
