import type { Metadata } from "next";
import { BugsPage } from "@/features/bugs/bugs-page";

export const metadata: Metadata = { title: "Bugs" };

export default function Page() {
  return <BugsPage />;
}
