import type { Metadata } from "next";
import { VisualPage } from "@/features/assessments/visual-page";

export const metadata: Metadata = { title: "Visual comparisons" };

export default function Page() {
  return <VisualPage />;
}
