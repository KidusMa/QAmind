import type { Tone } from "@/components/ui/badge";
import type { EvidenceState, SignOffVerdict } from "@/lib/api";

export const VERDICTS: Record<SignOffVerdict, { label: string; tone: Tone }> = {
  go: { label: "GO", tone: "good" },
  conditions: { label: "GO WITH CONDITIONS", tone: "warning" },
  no_go: { label: "NO-GO", tone: "bad" },
};
export const STATES: Record<EvidenceState, { label: string; tone: Tone }> = {
  passed: { label: "Met", tone: "good" },
  warning: { label: "Gaps", tone: "warning" },
  failed: { label: "Not met", tone: "bad" },
  missing: { label: "No evidence", tone: "neutral" },
};
