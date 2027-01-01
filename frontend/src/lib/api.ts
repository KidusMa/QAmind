import useSWR, { type SWRConfiguration } from "swr";

export type Role = "viewer" | "editor" | "owner";
export type JobStatus = "queued" | "running" | "ready" | "failed";
export type Severity = "high" | "medium" | "low";

export type User = { id: string; name: string; email: string };
export type Options = { signup: boolean; oidc_name: string | null; max_upload_mb: number };
export type Project = {
  id: string;
  name: string;
  description: string;
  created_at: string;
  role: Role;
  document_count: number;
};
export type Member = { user: User; role: Role };
export type AuditEvent = { id: number; action: string; target: string; created_at: string; user: User | null };

export const KINDS = {
  requirements: "Requirements",
  user_story: "User story",
  design: "Design document",
  api_spec: "API specification",
  test_cases: "Test cases",
  bug_report: "Bug report",
  release_notes: "Release notes",
  other: "Other",
} as const;
export type Kind = keyof typeof KINDS;

export type Doc = {
  id: string;
  title: string;
  kind: Kind;
  file_type: string;
  size: number;
  status: JobStatus;
  error: string | null;
  chunk_count: number;
  /** How many parts a long document is split into. 0 if it is read at once. */
  part_count: number;
  created_at: string;
};
export type DocText = Doc & { text: string | null };
/** One part of a long document. */
export type Chunk = {
  chunk_id: string;
  document_name: string;
  main_title: string;
  section_title: string;
  subsection_title: string | null;
  character_count: number;
  number: number;
  total: number;
  sequence: string;
  headings: string[];
  start: number;
  end: number;
  context: string;
};

export type Section =
  | "ambiguities"
  | "missing"
  | "criteria"
  | "risks"
  | "improvements"
  | "requirements"
  | "rules"
  | "actors"
  | "checklist";

export type Item = {
  id: string;
  section: Section;
  title: string;
  detail: string;
  severity: Severity | null;
  question: string | null;
  suggestion: string | null;
  points: string[];
  refs: string[];
  quote: string;
  start: number | null;
  end: number | null;
};
export type Report = {
  summary: string;
  items: Item[];
  sources: { document_id: string; title: string; start: number; end: number }[];
};
export type Step = {
  name: string;
  status: JobStatus;
  detail: Record<string, number | string>;
  started_at: string;
  finished_at: string | null;
};
export type AnalysisSummary = {
  id: string;
  document_id: string;
  engine: string;
  status: JobStatus;
  error: string | null;
  created_at: string;
  finished_at: string | null;
};
export type Analysis = AnalysisSummary & { result: Report | null; steps: Step[] };
export type DesignSection = "accessibility" | "consistency" | "layout" | "missing" | "tests" | "checklist";
export type Verdict = "ready" | "needs_work" | "not_ready";
export type Design = {
  id: string;
  title: string;
  source: "figma" | "images" | "file";
  figma_url: string | null;
  screen_count: number;
  imports: number;
  imported_at: string | null;
  status: JobStatus;
  error: string | null;
  created_at: string;
};
export type DesignListed = Design & { score: number | null; verdict: Verdict | null };
export type DesignOptions = {
  ai_model: boolean;
  figma_connected: boolean;
  tokens_name: string | null;
  tokens_count: number;
};
export type Screen = {
  number: number;
  name: string;
  page: string;
  width: number;
  height: number;
  image: string | null;
  purpose: string;
};
export type Place = {
  screen: number;
  label: string;
  box: [left: number, top: number, width: number, height: number] | null;
  approximate: boolean;
};
export type DesignItem = {
  id: string;
  section: DesignSection;
  title: string;
  detail: string;
  severity: Severity | null;
  suggestion: string;
  standard: string;
  measured: boolean;
  category: string;
  preconditions: string[];
  steps: string[];
  expected: string;
  places: Place[];
  place_count: number;
};
export type DesignReport = {
  summary: string;
  score: { total: number; verdict: Verdict; categories: { section: DesignSection; score: number | null }[] };
  screens: Screen[];
  states: { state: string; status: "shown" | "missing" | "not_needed"; screens: number[] }[];
  items: DesignItem[];
  notes: string[];
  sources: Report["sources"];
};
export type ReviewSummary = Omit<AnalysisSummary, "document_id"> & { design_id: string };
export type Review = ReviewSummary & { result: DesignReport | null; steps: Step[] };
export const CATEGORIES = {
  functional: "Functional",
  negative: "Negative",
  boundary: "Boundary",
  security: "Security",
  performance: "Performance",
  accessibility: "Accessibility",
  localization: "Localization",
  compatibility: "Compatibility",
  responsive: "Responsive",
  visual: "Visual regression",
} as const;
export type Category = keyof typeof CATEGORIES;
export type BrowserScript = { type: "browser"; lines: string[] };
export type ApiScript = {
  type: "api";
  method: string;
  path: string;
  query: Record<string, unknown>;
  headers: Record<string, string>;
  body: unknown;
  expect: { status: number[]; body_schema: object | null; max_ms: number | null };
  repeat: number;
};
export type Script = BrowserScript | ApiScript;
export type TestCase = {
  id: string;
  number: number;
  /** The test scenario. */
  title: string;
  description: string;
  category: Category;
  priority: Severity;
  preconditions: string[];
  steps: string[];
  test_data: { name: string; value: string }[];
  expected: string;
  actual: string;
  refs: string[];
  script: Script | null;
  changes_data: boolean;
  document_id: string | null;
  design_id: string | null;
  engine: string | null;
  /** New test cases follow it. */
  sample: boolean;
  created_at: string;
};
export type Generation = {
  id: string;
  agent: "test_cases" | "api_tests";
  document_id: string | null;
  design_id: string | null;
  engine: string;
  status: JobStatus;
  error: string | null;
  result: { created: number; automated: number; known: number; notes: string[]; samples?: number } | null;
  steps: Step[];
};
export type TestEnvironment = { app_url: string | null; api_url: string | null; variables: string[] };
export type Outcome = "waiting" | "running" | "passed" | "failed" | "blocked" | "skipped";
export type Run = {
  id: string;
  number: number;
  status: "queued" | "running" | "done" | "cancelled" | "failed";
  error: string | null;
  app_url: string | null;
  api_url: string | null;
  retries: number;
  parallel: number;
  change_id: string | null;
  pipeline: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  counts: Partial<Record<Outcome, number>>;
};
export type ResultSummary = {
  id: string;
  number: number;
  title: string;
  category: Category;
  type: "browser" | "api";
  outcome: Outcome;
  attempts: number;
  message: string | null;
  duration_ms: number | null;
};
export type Result = ResultSummary & {
  files: string[];
  detail: {
    steps?: { line: string; status: "waiting" | "passed" | "failed"; error?: string; ms?: number }[];
    console?: { type: string; text: string }[];
    network?: { method: string; url: string; status: number; error?: string }[];
    request?: { method: string; url: string; headers: Record<string, string>; body: unknown };
    response?: { status: number; headers: Record<string, string>; body: string; ms: number };
    statuses?: Record<string, number>;
  };
};
export type FailureVerdict = "defect" | "test" | "environment" | "unstable";
export type Problem = {
  verdict: FailureVerdict;
  title: string;
  root_cause: string;
  confidence: number | null;
  evidence: { source: string; quote: string }[];
  suggested_fix: string;
  tests: { id: string; number: number; title: string }[];
  bug_id: string | null;
  bug_number: number | null;
  known: "open" | "returned" | "rejected" | null;
};
export type Investigation = {
  id: string;
  engine: string;
  status: JobStatus;
  error: string | null;
  created_at: string;
  result: { problems: Problem[]; notes: string[] } | null;
  steps: Step[];
};
export type BugStatus = "draft" | "confirmed" | "fixed" | "rejected";
export type BugSummary = {
  id: string;
  number: number;
  status: BugStatus;
  title: string;
  severity: "critical" | Severity;
  priority: Severity;
  occurrences: number;
  last_run_number: number | null;
  external_key: string | null;
  external_url: string | null;
  duplicate: number | null;
  created_at: string;
};
export type Match = {
  kind: "bug" | "issue";
  id: string;
  key: string;
  title: string;
  state: string;
  url: string | null;
  probability: number;
  reason: string;
};
export type Bug = BugSummary & {
  environment: string;
  steps: string[];
  expected: string;
  actual: string;
  logs: string;
  root_cause: string;
  confidence: number | null;
  suggested_fix: string;
  files: string[];
  tests: string[];
  last_run_id: string | null;
  matches: Match[] | null;
  engine: string | null;
};
export type Tracker = {
  kind: "github" | "jira" | "azure";
  name: string;
  site: string;
  place: string;
  email: string;
  status: JobStatus;
  error: string | null;
  synced_at: string | null;
  issues: number;
};
export type RiskLevel = "high" | "medium" | "low";
export type PlanLevel = "must" | "should" | "optional";
export type PlannedTest = {
  id: string;
  number: number;
  title: string;
  category: Category;
  type: "browser" | "api" | "manual";
  changes_data: boolean;
  duration_ms: number | null;
  level: PlanLevel;
  score: number;
  reasons: string[];
};
export type RegressionPlan = {
  summary: string;
  risk: { score: number; level: RiskLevel; factors: { title: string; points: number }[] };
  areas: { name: string; effect: string; files: string[] }[];
  dependencies: { name: string; old: string | null; new: string | null }[];
  tests: PlannedTest[];
  gaps: { title: string; reason: string }[];
  notes: string[];
};
type ChangeBase = {
  id: string;
  number: number;
  title: string;
  url: string | null;
  pipeline: string | null;
  created_at: string;
};
export type ChangeSummary = ChangeBase & {
  status: JobStatus;
  risk: number | null;
  level: RiskLevel | null;
  chosen: number | null;
};
export type Change = ChangeBase & {
  files: { path: string; old_path: string | null; status: string; kind: string; added: number; removed: number }[];
  plan: {
    id: string;
    engine: string;
    status: JobStatus;
    error: string | null;
    created_at: string;
    result: RegressionPlan | null;
    steps: Step[];
  };
  runs: Run[];
};
export type Judged =
  | "requirements"
  | "design_review"
  | "failures"
  | "duplicates"
  | "regression"
  | "performance"
  | "security"
  | "visual";
export type Feedback = {
  id: string;
  agent: Judged;
  subject: string;
  right: boolean | null;
  note: string;
  created_at: string;
};
export type Gate = { pass_rate: number; severity: BugSummary["severity"] };
export type FindingSeverity = "critical" | "high" | "medium" | "low" | "info";
export type Finding = {
  title: string;
  detail: string;
  severity: FindingSeverity;
  category: string;
  place: string;
  evidence: string;
  recommendation: string;
  weakness: string;
  source: "measured" | "pattern" | "advisory" | "model";
  subject: string;
  key: string;
};
export type LoadKind = "load" | "scalability" | "stress" | "endurance";
type LoadStats = { count: number; errors: number; error_rate: number; p50: number; p95: number; p99: number; max: number };
export type PerformanceReport = {
  kind: LoadKind;
  summary: string;
  verdict: "passed" | "failed";
  limits: { p95_ms: number; error_rate: number };
  capacity: { users: number; rps: number } | null;
  main: number;
  measured: {
    stages: {
      name: string;
      users: number;
      seconds: number;
      rps: number;
      stats: LoadStats;
      requests: Record<string, LoadStats>;
    }[];
    windows: { at: number; users: number; rps: number; p50: number; p95: number; errors: number }[];
  };
  findings: Finding[];
  resources: { peak: Record<string, number>; samples: number } | null;
  notes: string[];
};
export type CheckState = "problem" | "ok" | "not_checked";
export type SecurityReport = {
  summary: string;
  parts: string[];
  partial: boolean;
  counts: Record<FindingSeverity, number>;
  findings: Finding[];
  owasp: {
    code: string;
    name: string;
    state: CheckState;
    findings: number;
    checks: { title: string; state: CheckState; detail: string }[];
  }[];
  files: number;
  packages: number;
  requests: number;
  notes: string[];
};
export const AREAS = {
  functional: "Functional tests",
  api: "API tests",
  ui: "User interface tests",
  regression: "Regression tests",
  performance: "Performance",
  security: "Security",
  accessibility: "Accessibility",
  coverage: "Requirements with a test",
  bugs: "Open bugs",
  manual: "Tests by hand",
  other: "Languages, browsers and screen sizes",
} as const;
export type Area = keyof typeof AREAS;
export type QualityGates = {
  required: Area[];
  p95_ms: number;
  error_rate: number;
  security_severity: FindingSeverity;
  accessibility: number;
  coverage: number;
  max_age_days: number;
};
export type SignOffVerdict = "go" | "conditions" | "no_go";
export type EvidenceState = "passed" | "warning" | "failed" | "missing";
type Condition = { title: string; action: string; area: Area };
export type SignOffReport = {
  verdict: SignOffVerdict;
  summary: string;
  gates: { area: Area; required: boolean; effect: "none" | "condition" | "blocks" }[];
  evidence: {
    area: Area;
    title: string;
    state: EvidenceState;
    detail: string;
    facts: string[];
    problems: string[];
    action: string;
    link: string | null;
    at: string | null;
    agents: string[];
  }[];
  blockers: Condition[];
  conditions: Condition[];
  known: number;
  settings: QualityGates;
  pass_rate: number;
  bug_severity: string;
  accepted: string[];
  notes: string[];
};
/** x, y, width and height in the pixels of the design. */
export type PixelBox = [x: number, y: number, width: number, height: number];
export type VisualFinding = Finding & {
  expected: string;
  actual: string;
  spots: { screen: number; design: PixelBox | null; page: PixelBox | null }[];
};
export type VisualReport = {
  summary: string;
  verdict: "passed" | "failed";
  counts: Partial<Record<FindingSeverity, number>>;
  screens: {
    number: number;
    name: string;
    width: number;
    height: number;
    image: string | null;
    page_height: number;
    url: string;
    things: number;
    found: number;
  }[];
  findings: VisualFinding[];
  notes: string[];
};

export type AssessmentAgent = "performance" | "security" | "sign_off" | "visual";
export type AssessmentSummary = {
  id: string;
  agent: AssessmentAgent;
  number: number;
  title: string;
  created_at: string;
  created_by: string | null;
  status: JobStatus;
  error: string | null;
  finished_at: string | null;
  engine: string;
  summary: string | null;
  verdict: string | null;
  counts: Record<FindingSeverity, number> | null;
  parts: string[] | null;
  capacity: { users: number; rps: number } | null;
  decision: { approved: boolean; note: string; by: string; at: string } | null;
};
export type Assessment<Result> = AssessmentSummary & {
  settings: { run_first?: string[]; users?: number; seconds?: number; children?: Record<string, string>; design_id?: string; design?: string };
  result: Result | null;
  steps: Step[];
};
export type TestingPermission = {
  allowed: boolean;
  app_url: string | null;
  api_url: string | null;
  max_users: number;
  metrics_url: string | null;
  allowed_by: string | null;
  allowed_at: string | null;
  /** Whether there is a second test account, to check who can open what. */
  other_token: boolean;
};
export type PipelineKey = { id: string; name: string; created_at: string; last_used_at: string | null };
export type DashboardData = {
  verdict: "ready" | "not_ready" | "unknown";
  checks: { title: string; state: "passed" | "failed" | "unknown"; detail: string }[];
  gate: Gate;
  agents_active: number;
  runs_active: number;
  coverage: { covered: number; total: number } | null;
  accessibility: number | null;
  confidence: number | null;
  open_bugs: number;
  change: {
    id: string;
    number: number;
    title: string;
    risk: number;
    level: RiskLevel;
    chosen: number;
    tests: number;
  } | null;
  runs: { id: string; number: number; created_at: string; passed: number; failed: number; blocked: number }[];
  defects: { week: string; found: number; closed: number; open: number }[];
  failures: {
    run_id: string;
    run_number: number;
    number: number;
    title: string;
    message: string | null;
    outcome: Outcome;
  }[];
  unstable: { number: number; title: string; turns: number }[];
  agreement: { agent: Judged | "bug_reports"; right: number; wrong: number }[];
};
export type Passage = {
  document_id: string;
  document_title: string;
  start: number;
  end: number;
  text: string;
  score: number;
};

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

function readable(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail[0]?.msg) {
    const field = String(detail[0].loc?.at(-1) ?? "");
    const message = String(detail[0].msg);
    // Our own checks give whole sentences. The others need the name of the field.
    if (message.startsWith("Value error, ")) return message.slice(13);
    return `${field.charAt(0).toUpperCase()}${field.slice(1)}: ${message}`;
  }
  return "The server could not be reached. Try again in a moment.";
}

export async function api<T>(path: string, method = "GET", body?: object | FormData): Promise<T> {
  const form = body instanceof FormData;
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      body: form ? body : body && JSON.stringify(body),
      headers: body && !form ? { "Content-Type": "application/json" } : undefined,
    });
  } catch {
    throw new ApiError(0, readable(null));
  }
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => null);
  if (response.ok) return data as T;
  if (response.status === 401 && !path.startsWith("/auth/")) window.location.assign("/login");
  throw new ApiError(response.status, readable(data?.detail));
}

export function useApi<T>(path: string | null, options?: SWRConfiguration<T, ApiError>) {
  "use no memo";
  // SWR asks for the interval again only when it gets a new function. The compiler would keep the same one,
  // and a page would stop following a job that starts after it opened.
  const interval = options?.refreshInterval;
  return useSWR<T, ApiError>(path, (p: string) => api<T>(p), {
    shouldRetryOnError: (e) => (e as ApiError).status === 0 || (e as ApiError).status >= 500,
    ...options,
    refreshInterval: typeof interval === "function" ? (latest) => interval(latest) : interval,
  });
}

export const isActive = (status: JobStatus | Run["status"] | undefined) => status === "queued" || status === "running";
export const messageOf = (error: unknown) => (error instanceof Error ? error.message : String(error));
