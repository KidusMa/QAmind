import { CircleAlert, Search } from "lucide-react";
import { useId } from "react";
import { cn } from "@/lib/utils";

export const control =
  "w-full rounded-lg border border-input/70 bg-card px-3 text-base text-foreground transition-[border-color,box-shadow] placeholder:text-muted-foreground hover:border-input focus-visible:border-primary focus-visible:ring-4 focus-visible:ring-primary/15 focus-visible:outline-none disabled:opacity-60 sm:text-sm";

export function Input({ className, ...props }: React.ComponentProps<"input">) {
  return (
    <input
      className={cn(
        control,
        "h-10 file:mr-3 file:h-full file:border-0 file:border-r file:bg-transparent file:pr-3 file:font-medium",
        className,
      )}
      {...props}
    />
  );
}

export function SearchInput({ className, ...props }: React.ComponentProps<"input">) {
  return (
    <span className={cn("relative block", className)}>
      <Search aria-hidden className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
      <Input type="search" data-page-search className="pl-9" {...props} />
    </span>
  );
}

export function Textarea({ className, ...props }: React.ComponentProps<"textarea">) {
  return <textarea className={cn(control, "py-2", className)} {...props} />;
}

export function Checkbox({ className, ...props }: Omit<React.ComponentProps<"input">, "type">) {
  return (
    <input
      type="checkbox"
      className={cn(
        "size-4.5 shrink-0 cursor-pointer appearance-none rounded-[0.3rem] border border-input bg-card bg-center bg-no-repeat transition-[background-color,border-color,transform] active:scale-90 checked:border-primary checked:bg-primary checked:bg-(image:--check)",
        className,
      )}
      {...props}
    />
  );
}

export function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: (id: string) => React.ReactNode;
}) {
  const id = useId();
  return (
    <div className="grid content-start gap-1.5">
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      {children(id)}
      {hint && <p className="text-sm text-muted-foreground">{hint}</p>}
    </div>
  );
}

export function FormError({ children }: { children: React.ReactNode }) {
  if (!children) return null;
  return (
    <p
      role="alert"
      className="flex animate-rise items-start gap-2 rounded-lg bg-destructive-soft px-3 py-2 text-sm text-destructive"
    >
      <CircleAlert aria-hidden className="mt-0.5 size-4 shrink-0" />
      <span className="min-w-0 break-words">{children}</span>
    </p>
  );
}
