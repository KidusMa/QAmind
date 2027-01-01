import { Check, X } from "lucide-react";
import { cn } from "@/lib/utils";

/**
 * What QAMind does, as one small story: a vague word in a requirement becomes a finding, a test, and an answer about the
 * release. An illustration, so it is hidden from screen readers; the sentence below it says the same.
 */
export function Showcase() {
  return (
    <aside aria-label="What QAMind does" className="relative isolate hidden overflow-hidden bg-[#06181b] text-[#e4eeef] lg:flex lg:flex-col lg:justify-center lg:px-12 xl:px-20">
      <span className="absolute -top-1/4 -left-1/4 -z-10 size-[46rem] animate-drift rounded-full bg-[radial-gradient(circle,#0f8f85,transparent_65%)] opacity-45 blur-3xl" />
      <span className="absolute -right-1/4 -bottom-1/3 -z-10 size-[42rem] animate-drift rounded-full bg-[radial-gradient(circle,#1d5f8f,transparent_65%)] opacity-50 blur-3xl [animation-direction:alternate-reverse]" />
      <span className="absolute top-1/2 right-0 -z-10 size-72 animate-drift rounded-full bg-[radial-gradient(circle,#ffe45c,transparent_65%)] opacity-15 blur-3xl" />

      <div aria-hidden className="mx-auto grid w-full max-w-lg gap-4 text-sm">
        <Pane className="animate-float" delay={150}>
          <p className="text-xs text-white/60">Requirement 4</p>
          <p className="mt-2 text-lg leading-8">
            Transfers to a new payee must arrive{" "}
            <mark className="animate-highlight bg-[linear-gradient(#ffe45c,#ffe45c)] bg-[length:100%_100%] bg-no-repeat px-1 text-[#14212a] [animation-delay:900ms] [background-color:transparent]">
              quickly
            </mark>
            .
          </p>
        </Pane>
        <Pane className="ml-14 animate-float [animation-delay:-3s]" delay={1300}>
          <p className="font-medium">“Quickly” is not defined</p>
          <p className="mt-1 text-white/70">How many seconds may a transfer take, and what happens after that?</p>
        </Pane>
        <Pane className="mr-14 animate-float [animation-delay:-5s]" delay={1800}>
          <ul className="grid gap-2.5">
            {[
              ["Arrives within 10 seconds", true],
              ["Shows the fee before sending", true],
              ["Refuses an amount above the limit", false],
            ].map(([title, passed]) => (
              <li key={String(title)} className="flex items-center gap-3">
                <span className={cn("grid size-5 place-items-center rounded-full text-white", passed ? "bg-[#0b8f7f]" : "bg-[#d1453b]")}>
                  {passed ? <Check className="size-3" strokeWidth={3} /> : <X className="size-3" strokeWidth={3} />}
                </span>
                {title}
              </li>
            ))}
          </ul>
        </Pane>
      </div>
      <p className="mx-auto mt-12 max-w-lg text-2xl leading-9 font-medium tracking-tight text-balance">
        From an unclear sentence to a clear answer: can we release?
      </p>
    </aside>
  );
}

function Pane({ className, delay, children }: { className?: string; delay: number; children: React.ReactNode }) {
  return (
    <div className="animate-rise" style={{ animationDelay: `${delay}ms` }}>
      <div className={cn("rounded-2xl border border-white/12 bg-white/7 p-5 shadow-2xl shadow-black/30 backdrop-blur-xl", className)}>
        {children}
      </div>
    </div>
  );
}
