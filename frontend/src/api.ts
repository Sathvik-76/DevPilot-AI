// The one place that talks to the DevPilot API. The types match the classes in backend/app/main.py.

export type Finding = { path: string; line: number; severity: "bug" | "risky"; problem: string; fix: string };

export type PullRequestReview = {
  summary: string;
  warnings: string[];
  skipped: string[];
  comments: Finding[]; // on lines that the diff shows
  elsewhere: Finding[]; // on other lines of the same files
};

export type Coverage = {
  lines: number;
  lines_covered: number;
  branches: number; // the outcomes of all conditions, so an "if" counts as two
  branches_covered: number;
  never_ran: number[]; // line numbers
  half_tested: number[]; // lines with a condition that never had one of its outcomes
};

export type Tests = {
  status: string;
  code: string;
  output: string;
  attempts: number;
  coverage: Coverage | null;
  first_coverage: Coverage | null; // of the first version, before the agent added tests
  set_aside: string[]; // extra tests that failed, so they are not part of the code
};

export type Run = {
  run_id: string;
  status: "running" | "waiting_for_approval" | "unfinished" | "finished";
  plan: string[];
  plan_reason: string;
  agents_run: string[];
  results: string[];
  tests: Tests | null;
  pr_review: PullRequestReview | null;
  approval: { question: string } | null;
  error: string | null;
};

export type Decision = { approved: boolean; feedback: string };

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

// The key is typed in by the user and forgotten when the tab closes. It must never be part of the built files,
// because everyone can download those.
const KEY = "devpilot-key";
export const saveKey = (key: string) => sessionStorage.setItem(KEY, key);

async function call<T>(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  const response = await fetch(path, {
    method,
    signal,
    headers: { "Content-Type": "application/json", "X-API-Key": sessionStorage.getItem(KEY) ?? "" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) throw new ApiError(response.status, await problemIn(response));
  return response.json();
}

async function problemIn(response: Response): Promise<string> {
  // Our own errors have a text in "detail". FastAPI's validation errors have a list there.
  const detail = (await response.json().catch(() => null))?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((problem) => problem.msg).join(". ");
  return `The server answered with error ${response.status}`;
}

const runPath = (id: string) => `/runs/${encodeURIComponent(id)}`;

export const startRun = (task: string, code: string, project?: string) =>
  call<Run>("POST", "/runs", { task, code, project });
export const reviewPullRequest = (url: string, project?: string) =>
  call<Run>("POST", "/pull-requests", { url, project });
export const getRun = (id: string, signal: AbortSignal) => call<Run>("GET", runPath(id), undefined, signal);
export const decide = (id: string, decision: Decision) => call<Run>("POST", `${runPath(id)}/decision`, decision);
export const resume = (id: string) => call<Run>("POST", `${runPath(id)}/resume`);
export const indexProject = (name: string, files: Record<string, string>) =>
  call<{ files: number; chunks: number }>("PUT", `/projects/${encodeURIComponent(name)}`, { files });
