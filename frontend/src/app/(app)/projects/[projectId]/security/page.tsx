import type { Metadata } from "next";
import { SecurityPage } from "@/features/assessments/security-page";

export const metadata: Metadata = { title: "Security" };

export default function Page() {
  return <SecurityPage />;
}
