import type { DashboardData } from "@/lib/api";
import { percent, plural } from "@/lib/utils";

export type Insight = { tone: "good" | "bad" | "warning" | "neutral"; title: string; detail: string; href?: string };

export const totalOf = (run: DashboardData["runs"][number]) => run.passed + run.failed + run.blocked;
export const rateOf = (run: DashboardData["runs"][number]) => percent(run.passed, totalOf(run));

/** What stands out in the numbers, most urgent first. Only says what the data shows. */
export function insightsFrom(data: DashboardData): Insight[] {
  const found: Insight[] = [];
  const [last, before] = [data.runs.at(-1), data.runs.at(-2)];

  if (last && before && totalOf(last) && totalOf(before)) {
    const change = rateOf(last) - rateOf(before);
    if (change) {
      const sameSize = totalOf(last) === totalOf(before);
      found.push({
        tone: change > 0 ? "good" : "bad",
        title: `The pass rate ${change > 0 ? "rose" : "fell"} by ${plural(Math.abs(change), "point")}`,
        detail:
          `Run ${last.number} passed ${rateOf(last)}%, run ${before.number} passed ${rateOf(before)}%.` +
          (sameSize ? "" : ` They ran different numbers of tests, ${totalOf(last)} and ${totalOf(before)}.`),
        href: `/runs/${last.id}`,
      });
    }
  }
  if (last?.blocked) {
    found.push({
      tone: "warning",
      title: `${plural(last.blocked, "test")} could not be carried out`,
      detail: `They were blocked in run ${last.number}. That is often the address or a variable, not the application.`,
      href: `/runs/${last.id}`,
    });
  }
  if (data.change && data.change.level === "high") {
    found.push({
      tone: "bad",
      title: "The latest change is risky",
      detail: `“${data.change.title}” scores ${data.change.risk} of 100. Look at what it can affect.`,
      href: `/changes/${data.change.id}`,
    });
  }
  const weeks = data.defects;
  const [now, earlier] = [weeks.at(-1), weeks.at(-5)];
  if (now && earlier && now.open !== earlier.open) {
    const more = now.open > earlier.open;
    found.push({
      tone: more ? "warning" : "good",
      title: more ? "More bugs are open than a month ago" : "Fewer bugs are open than a month ago",
      detail: `${now.open} now, ${earlier.open} four weeks ago.`,
      href: "/bugs",
    });
  }
  if (data.unstable.length) {
    found.push({
      tone: "warning",
      title: `${plural(data.unstable.length, "test")} can’t make up ${data.unstable.length === 1 ? "its" : "their"} mind`,
      detail: `TC-${data.unstable[0].number} changed between passing and failing ${data.unstable[0].turns} times in the last ten runs.`,
      href: "/runs",
    });
  }
  if (data.coverage && data.coverage.covered < data.coverage.total) {
    const missing = data.coverage.total - data.coverage.covered;
    found.push({
      tone: "neutral",
      title: `${plural(missing, "requirement")} without a test`,
      detail: `${data.coverage.covered} of ${data.coverage.total} have at least one. Generate tests from the document to cover more.`,
      href: "/tests",
    });
  }
  const rank = { bad: 0, warning: 1, neutral: 2, good: 3 };
  return found.sort((a, b) => rank[a.tone] - rank[b.tone]).slice(0, 5);
}
