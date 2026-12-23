import { useEffect, useState } from "react";
import { listRuns, type RunList, type RunSummary, type StepTotal } from "./api";
import { dollars, duration, tokens, when } from "./format";
import { Problem } from "./Problem";
import { stepName } from "./steps";
import { Button, Card, StatusBadge } from "./ui";

const POLL_MS = 5000;
const FIRST = 20;
const MOST = 100; // the server's limit

export function Dashboard() {
  const [list, setList] = useState<RunList | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [limit, setLimit] = useState(FIRST);
  const [again, setAgain] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    listRuns(limit, controller.signal).then(
      (answer) => {
        setError(null);
        setList(answer);
        // Only ask again while something moves. Like useRun, the next question waits for the last answer.
        if (answer.runs.some((run) => run.status === "running")) {
          timer = setTimeout(() => setAgain((count) => count + 1), POLL_MS);
        }
      },
      (problem) => { if (!controller.signal.aborted) setError(problem); },
    );
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [limit, again]);

  const problem = <Problem error={error} retry={() => setAgain((count) => count + 1)} />;
  if (!list) return error ? problem : <p>Loading the runs…</p>;
  if (!list.runs.length) return <Welcome />;
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-6">
      <div className="flex items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold tracking-tight">Dashboard</h1>
        <a href="#/new" className="rounded-md bg-accent px-3.5 py-1.5 text-sm font-medium text-on-accent hover:opacity-90">New run</a>
      </div>
      {problem}
      <div className="grid gap-6 grid-cols-[minmax(0,1fr)] lg:grid-cols-[1fr_2fr]">
        <Totals totals={list.totals} />
        <CostByStep steps={list.totals.by_step} />
      </div>
      <Runs runs={list.runs} />
      {list.runs.length === limit && limit < MOST && (
        <Button quiet className="justify-self-start" onClick={() => setLimit(MOST)}>Show up to {MOST} runs</Button>
      )}
    </div>
  );
}

function Welcome() {
  return (
    <div className="max-w-xl">
      <h1 className="mb-3 text-2xl font-semibold tracking-tight">No runs yet</h1>
      <p className="mb-5 text-muted">
        Give DevPilot a Java class or a pull request. Its agents review the code, write tests and run them in a sandbox.
        You decide what is kept.
      </p>
      <a href="#/new" className="rounded-md bg-accent px-3.5 py-2 text-sm font-medium text-on-accent hover:opacity-90">Start the first run</a>
    </div>
  );
}

function Totals({ totals }: { totals: RunList["totals"] }) {
  const average = { cost: totals.cost / totals.runs, cost_known: totals.cost_known };
  return (
    <Card title="All runs">
      <dl className="grid gap-4">
        <div>
          <dt className="text-sm text-muted">Model cost, estimated</dt>
          <dd className="text-3xl font-semibold tracking-tight">{dollars(totals)}</dd>
        </div>
        <div className="flex gap-8">
          <div><dt className="text-sm text-muted">Runs</dt><dd className="text-lg font-medium">{tokens(totals.runs)}</dd></div>
          <div><dt className="text-sm text-muted">Average per run</dt><dd className="text-lg font-medium">{dollars(average)}</dd></div>
        </div>
      </dl>
    </Card>
  );
}

function CostByStep({ steps }: { steps: StepTotal[] }) {
  const most = Math.max(...steps.map((step) => step.cost));
  return (
    <Card title="Where the cost comes from" aside="AWS list prices for the tokens used">
      {steps.length === 0 && <p className="text-sm text-muted">No step has called a model yet.</p>}
      <ul className="grid gap-2.5 text-sm">
        {steps.map((step) => (
          <li key={step.name} className="grid grid-cols-[8.5rem_1fr_auto] items-center gap-3 sm:grid-cols-[10rem_1fr_auto]"
            title={`${step.times} times, ${tokens(step.tokens_in)} tokens in, ${tokens(step.tokens_out)} out`}>
            <span>{stepName(step.name)}</span>
            <span className="h-3">
              <span className="block h-full min-w-0.5 rounded-r bg-accent" style={{ width: `${most ? (100 * step.cost) / most : 0}%` }} />
            </span>
            <span className="text-right tabular-nums">{dollars(step)}</span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function Runs({ runs }: { runs: RunSummary[] }) {
  const number = "py-2.5 pl-6 text-right tabular-nums whitespace-nowrap";
  return (
    <Card title="Run history">
      <div className="-mx-1 overflow-x-auto px-1">
        <table className="w-full text-sm">
          <thead className="text-left text-muted">
            <tr className="border-b border-line *:pb-2 *:font-normal *:whitespace-nowrap">
              <th>Run</th><th className="pl-6">Status</th><th className="pl-6">Started</th>
              <th className="pl-6 text-right">Work time</th><th className="pl-6 text-right">Tokens</th><th className="pl-6 text-right">Cost</th>
            </tr>
          </thead>
          <tbody>
            {runs.map((run) => (
              <tr key={run.run_id} className="border-b border-line last:border-0 hover:bg-page">
                <td className="w-full max-w-0 min-w-44 py-2.5">
                  <a href={`#/run/${run.run_id}`} className="block truncate font-medium hover:text-accent">{run.title}</a>
                  <span className="text-xs text-muted">{run.kind === "pull_request" ? "Pull request" : "Java code"}</span>
                </td>
                <td className="py-2.5 pl-6"><StatusBadge status={run.status} testStatus={run.test_status} /></td>
                <td className="py-2.5 pl-6 whitespace-nowrap text-muted">{when(run.created_at)}</td>
                <td className={number}>{duration(run.seconds)}</td>
                <td className={number}>{tokens(run.tokens_in + run.tokens_out)}</td>
                <td className={number}>{dollars(run)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}
