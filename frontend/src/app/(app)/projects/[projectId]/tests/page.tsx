import type { Metadata } from "next";
import { TestsPage } from "@/features/tests/tests-page";

export const metadata: Metadata = { title: "Tests" };

export default async function Page({ searchParams }: PageProps<"/projects/[projectId]/tests">) {
  const { open } = await searchParams;
  return <TestsPage key={String(open)} linked={typeof open === "string" ? open : null} />;
}
