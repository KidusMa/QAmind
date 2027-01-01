import { Shell } from "@/components/layout/shell";

export default function Layout({ children }: LayoutProps<"/">) {
  return <Shell>{children}</Shell>;
}
