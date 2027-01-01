/* Small drawings for empty pages. Each shows what the page is for, in the colours of the theme. */

import { cn } from "@/lib/utils";

const FRAME = "h-28 w-44 overflow-visible";
const paper = "fill-card stroke-border";
const line = "stroke-input/60";

function Drawing({ children, className }: { children: React.ReactNode; className?: string }) {
  return (
    <svg viewBox="0 0 176 112" fill="none" strokeWidth="2" strokeLinecap="round" className={cn(FRAME, className)}>
      <ellipse cx="88" cy="104" rx="62" ry="5" className="fill-muted" />
      {children}
    </svg>
  );
}

/** A page with one passage highlighted. */
export const DocumentArt = () => (
  <Drawing>
    <g className="origin-center rotate-6 opacity-60">
      <rect x="62" y="12" width="66" height="84" rx="6" className={paper} />
    </g>
    <rect x="52" y="10" width="68" height="86" rx="6" className={paper} />
    <path d="M62 24h30M62 36h46M62 62h46M62 74h38M62 84h24" className={line} />
    <rect x="60" y="44" width="42" height="10" rx="2" className="origin-left animate-grow-x fill-marker" style={{ transformBox: "fill-box", animationDelay: "350ms" }} />
    <path d="M62 49h36" className="stroke-marker-ink/70" />
  </Drawing>
);

export const DesignArt = () => (
  <Drawing>
    {[30, 70, 110].map((x, n) => (
      <g key={x} className="animate-rise stagger" style={{ "--i": n * 2 } as React.CSSProperties}>
        <rect x={x} y={n === 1 ? 8 : 18} width="36" height={n === 1 ? 88 : 74} rx="7" className={paper} />
        <path d={`M${x + 8} ${n === 1 ? 22 : 32}h14M${x + 8} ${n === 1 ? 32 : 42}h20`} className={line} />
        <rect x={x + 8} y={n === 1 ? 74 : 74} width="20" height="9" rx="3" className={n === 1 ? "fill-primary" : "fill-muted"} />
      </g>
    ))}
    <rect x="66" y="68" width="44" height="20" rx="4" className="stroke-chart-failed" strokeDasharray="4 4" />
  </Drawing>
);

export const TestArt = () => (
  <Drawing>
    <rect x="34" y="12" width="108" height="82" rx="8" className={paper} />
    {[30, 53, 76].map((y, n) => (
      <g key={y} className="animate-rise stagger" style={{ "--i": n * 3 } as React.CSSProperties}>
        <circle cx="52" cy={y} r="7" className={n === 1 ? "fill-chart-failed" : "fill-chart-passed"} />
        <path d={n === 1 ? `M49.5 ${y - 2.5}l5 5m0-5l-5 5` : `M48.5 ${y}l2.5 2.5 4.5-5`} className="stroke-white" />
        <path d={`M68 ${y}h${[52, 38, 58][n]}`} className={line} />
      </g>
    ))}
  </Drawing>
);

export const RunArt = () => (
  <Drawing>
    <rect x="30" y="14" width="116" height="80" rx="8" className={paper} />
    <path d="M30 30h116" className="stroke-border" />
    {[38, 46, 54].map((x) => (
      <circle key={x} cx={x} cy="22" r="2.5" className="fill-input/60" />
    ))}
    <circle cx="88" cy="62" r="19" className="fill-primary-soft" />
    <path d="M83 53.5l13 8.5-13 8.5z" strokeLinejoin="round" className="fill-primary stroke-primary" />
  </Drawing>
);

export const BugArt = () => (
  <Drawing>
    <rect x="42" y="10" width="92" height="86" rx="8" className={paper} />
    <path d="M56 26h40M56 78h64M56 86h42" className={line} />
    <ellipse cx="88" cy="54" rx="12" ry="15" className="fill-chart-failed" />
    <path d="M88 41v26M76 48l-9-5M76 56H65M77 63l-8 6M100 48l9-5M100 56h11M99 63l8 6M83 39l-3-6M93 39l3-6" className="stroke-foreground/70" />
  </Drawing>
);

export const ChangeArt = () => (
  <Drawing>
    <path d="M36 80V30M36 54c0-18 28-10 44-24" className="stroke-input" />
    <circle cx="36" cy="86" r="6" className="fill-card stroke-input" />
    <circle cx="36" cy="24" r="6" className="fill-card stroke-input" />
    <circle cx="86" cy="24" r="6" className="fill-primary stroke-primary" />
    <rect x="98" y="40" width="50" height="50" rx="6" className={paper} />
    <path d="M106 54h26M106 76h20" className={line} />
    <path d="M106 65h32" className="stroke-chart-passed" />
    <path d="M92 30c8 3 10 5 14 10" className="stroke-input" strokeDasharray="3 4" />
  </Drawing>
);

/** A needle on a dial. */
export const SpeedArt = () => (
  <Drawing>
    <path d="M40 88a48 48 0 0 1 96 0" className="stroke-border" strokeWidth="10" />
    <path d="M40 88a48 48 0 0 1 70-43" className="stroke-chart-passed" strokeWidth="10" />
    <path d="M88 88l24-28" className="stroke-primary" strokeWidth="4" />
    <circle cx="88" cy="88" r="6" className="fill-primary stroke-primary" />
  </Drawing>
);

export const ShieldArt = () => (
  <Drawing>
    <path d="M88 12l36 12v28c0 22-14 36-36 44-22-8-36-22-36-44V24z" className={paper} />
    <path d="M73 54l11 11 20-23" className="stroke-chart-passed" strokeWidth="5" />
  </Drawing>
);

/** A list of gates with a stamp on it. */
export const StampArt = () => (
  <Drawing>
    <rect x="46" y="10" width="72" height="86" rx="6" className={paper} />
    <path d="M70 26h36M70 42h30M70 58h36" className={line} />
    <path d="M56 26l3 3 5-6M56 42l3 3 5-6M56 58l3 3 5-6" className="stroke-chart-passed" />
    <g className="origin-center -rotate-12">
      <rect x="84" y="70" width="46" height="20" rx="5" className="fill-card stroke-primary" />
      <path d="M94 80h26" className="stroke-primary" strokeWidth="4" />
    </g>
  </Drawing>
);

export const ProjectArt = () => (
  <Drawing>
    <rect x="46" y="16" width="84" height="22" rx="6" className={cn(paper, "opacity-60")} />
    <rect x="38" y="30" width="100" height="26" rx="7" className={paper} />
    <rect x="30" y="46" width="116" height="48" rx="8" className={paper} />
    <rect x="42" y="58" width="30" height="24" rx="5" className="fill-marker" />
    <path d="M50 70l5 5 9-10" className="stroke-marker-ink" strokeWidth="3" />
    <path d="M84 65h44M84 76h28" className={line} />
  </Drawing>
);
