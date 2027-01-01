import type { Metadata } from "next";
import { SignOffPage } from "@/features/assessments/sign-off-page";

export const metadata: Metadata = { title: "Sign-off" };

export default function Page() {
  return <SignOffPage />;
}
