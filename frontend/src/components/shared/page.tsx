import { cn } from "@/lib/utils";

/** The column that a page's content sits in. */
export function Page({ narrow, className, ...props }: React.ComponentProps<"main"> & { narrow?: boolean }) {
  return (
    <main
      id="content"
      className={cn("mx-auto w-full px-4 py-6 sm:px-8 sm:py-8", narrow ? "max-w-4xl" : "max-w-6xl", className)}
      {...props}
    />
  );
}

export function PageHeader({
  title,
  description,
  children,
}: {
  title: React.ReactNode;
  description?: React.ReactNode;
  children?: React.ReactNode;
}) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-x-6 gap-y-4">
      <div className="min-w-0">
        <h1 className="text-2xl font-semibold tracking-tight break-words sm:text-[1.75rem] sm:leading-9">{title}</h1>
        {description && <div className="mt-1 max-w-prose text-muted-foreground">{description}</div>}
      </div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </header>
  );
}
