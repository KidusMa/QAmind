import type { Metadata } from "next";
import { ChangesPage } from "@/features/changes/changes-page";

export const metadata: Metadata = { title: "Regression" };

export default function Page() {
  return <ChangesPage />;
}
