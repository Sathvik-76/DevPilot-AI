import { accessToken } from "./auth";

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
  file_name: string;
  failed: string[]; // names like com.shop.MoneyTest.addsTax
  output: string;
  attempts: number;
  coverage: Coverage | null;
  first_coverage: Coverage | null; // of the first version, before the agent added tests
  set_aside: string[]; // extra tests that failed, so they are not part of the code
};

export type Debug = {
  status: string; // "proven" only when a test failed on the old code and passed on the new
  cause: string;
  diff: string;
  test_code: string;
  output: string;
  attempts: number;
};

export type Docs = {
  name: string; // of the class
  markdown: string;
  code: string; // the same code with Javadoc
  missing: string[]; // what the model left out
};

export type Usage = {
  seconds: number; // how long DevPilot worked, without the time a human needed
  tokens_in: number;
  tokens_out: number;
  cost: number; // dollars, an estimate from list prices
  cost_known: boolean; // false when the server has no price for a model, so the real cost is higher
};

export type Step = Usage & {
  name: string;
  status: "running" | "done" | "failed" | "stopped" | "waiting" | "answered";
  detail: string;
  models: string[]; // empty for a step that is plain code
  at: number; // when it started, in seconds of work since the run began
};

export type Status = "running" | "waiting_for_approval" | "unfinished" | "finished";

export type RunSummary = Usage & {
  run_id: string;
  kind: "code" | "pull_request";
  title: string;
  status: Status;
  test_status: string; // what the sandbox said last, empty when no tests were written
  created_at: string;
};

export type StepTotal = Omit<Usage, "seconds"> & { name: string; times: number };

export type RunList = {
  runs: RunSummary[]; // the newest ones
  totals: { runs: number; cost: number; cost_known: boolean; by_step: StepTotal[] }; // of all runs
};

export type Run = {
  run_id: string;
  title: string;
  code: string; // empty for a pull request
  project: string | null; // the indexed project the code belongs to
  status: Status;
  plan: string[];
  plan_reason: string;
  agents_run: string[];
  results: string[];
  tests: Tests | null;
  debug: Debug | null;
  docs: Docs | null;
  pr_review: PullRequestReview | null;
  approval: { question: string } | null;
  error: string | null;
  steps: Step[];
  usage: Usage;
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
  return (await send(method, path, body, signal)).json();
}

async function send(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<Response> {
  const token = await accessToken();
  const response = await fetch(path, {
    method,
    signal,
    headers: {
      "Content-Type": "application/json",
      "X-API-Key": sessionStorage.getItem(KEY) ?? "",
      ...(token && { Authorization: `Bearer ${token}` }),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) throw new ApiError(response.status, await problemIn(response));
  return response;
}

async function problemIn(response: Response): Promise<string> {
  // Our own errors have a text in "detail". FastAPI's validation errors have a list there.
  const detail = (await response.json().catch(() => null))?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((problem) => problem.msg).join(". ");
  return `The server answered with error ${response.status}`;
}

const runPath = (id: string) => `/runs/${encodeURIComponent(id)}`;

export const startRun = (task: string, code: string, project?: string, error_log = "") =>
  call<Run>("POST", "/runs", { task, code, project, error_log });
export const reviewPullRequest = (url: string, project?: string) =>
  call<Run>("POST", "/pull-requests", { url, project });
export const listRuns = (limit: number, signal: AbortSignal) =>
  call<RunList>("GET", `/runs?limit=${limit}`, undefined, signal);
export const getRun = (id: string, signal: AbortSignal) => call<Run>("GET", runPath(id), undefined, signal);
export const decide = (id: string, decision: Decision) => call<Run>("POST", `${runPath(id)}/decision`, decision);
export const getReport = async (id: string) => (await send("GET", `${runPath(id)}/report`)).text();
export const resume = (id: string) => call<Run>("POST", `${runPath(id)}/resume`);
export const indexProject = (name: string, files: Record<string, string>) =>
  call<{ files: number; chunks: number }>("PUT", `/projects/${encodeURIComponent(name)}`, { files });
