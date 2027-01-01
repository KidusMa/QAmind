export function Logo({ compact }: { compact?: boolean }) {
  return (
    <span className="inline-flex items-center text-lg leading-none font-bold tracking-tight">
      <span className="highlighter animate-highlight rounded-[0.25em] px-1.5 py-1">QA</span>
      <span className={compact ? "sr-only" : "pl-0.5"}>Mind</span>
    </span>
  );
}
