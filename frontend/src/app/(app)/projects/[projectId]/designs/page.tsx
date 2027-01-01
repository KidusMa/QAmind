import type { Metadata } from "next";
import { DesignsPage } from "@/features/designs/designs-page";

export const metadata: Metadata = { title: "Designs" };

export default function Page() {
  return <DesignsPage />;
}
