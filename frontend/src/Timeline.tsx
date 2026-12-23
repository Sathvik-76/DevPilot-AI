import type { Run, Step } from "./api";
import { dollars, duration, shortModel, tokens } from "./format";
import { stepDetail, stepName } from "./steps";
import { Card } from "./ui";

const BLINK = 0.1; // seconds

// The supervisor also runs between the agents, as plain code that takes no time. Those rows would only be noise.
const worthShowing = (step: Step) => step.models.length > 0 || step.status !== "done" || step.seconds >= BLINK;

export function Timeline({ run }: { run: Run }) {
  const steps = run.steps.filter(worthShowing);
  if (!steps.length) return null;
  const { usage } = run;
  return (
    <Card
      title="What happened"
      aside={`${duration(usage.seconds)} of work, ${tokens(usage.tokens_in)} tokens in, ${tokens(usage.tokens_out)} out, ${dollars(usage)}`}
    >
      <div className="-mx-1 overflow-x-auto px-1">
        <table className="w-full text-sm">
          <thead className="text-left text-muted">
            <tr className="border-b border-line *:pb-2 *:font-normal">
              <th>Step</th>
              <th className="w-2/5 min-w-40 pl-4">
                <span className="flex justify-between"><span>0 s</span><span>{duration(usage.seconds)}</span></span>
              </th>
              <th className="pl-4 text-right">Time</th><th className="pl-4 text-right">Tokens</th><th className="pl-4 text-right">Cost</th>
            </tr>
          </thead>
          <tbody>{steps.map((step, index) => <Row key={index} step={step} total={usage.seconds} />)}</tbody>
        </table>
      </div>
      <p className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted">
        <span><i className="mr-1.5 inline-block size-2.5 rounded-xs bg-accent" />Calls a model</span>
        <span><i className="mr-1.5 inline-block size-2.5 rounded-xs bg-plain" />Plain code or the sandbox</span>
        <span>Costs are estimates from AWS list prices.</span>
      </p>
    </Card>
  );
}

const STATE: Partial<Record<Step["status"], string>> = {
  running: "running", failed: "failed", stopped: "the server stopped here",
};

function Row({ step, total }: { step: Step; total: number }) {
  const human = step.status === "waiting" || step.status === "answered";
  const number = "py-2 pl-4 text-right tabular-nums whitespace-nowrap";
  const percent = (seconds: number) => `${total ? (100 * seconds) / total : 0}%`;
  // Which models a step calls is only known when it ends, so until then its bar is empty.
  const color = step.status === "running" ? "border border-accent" : step.status === "failed" ? "bg-bug" : step.models.length ? "bg-accent" : "bg-plain";
  const notes = [step.detail && stepDetail(step.detail), step.models.map(shortModel).join(" + ")].filter(Boolean);
  const state = STATE[step.status];
  return (
    <tr className="border-b border-line align-top last:border-0">
      <td className="min-w-44 py-2">
        <span className="font-medium">{stepName(step.name)}</span>
        {state && <span className={step.status === "running" ? "text-accent" : "text-bug"}> {state}</span>}
        {notes.length > 0 && <span className="block text-xs wrap-anywhere text-muted">{notes.join(", ")}</span>}
      </td>
      <td className="py-2 pl-4">
        {human ? (
          <span className="text-muted">
            {step.status === "waiting" ? "The run waits, and nothing is paid meanwhile" : `You answered after ${duration(step.seconds)}`}
          </span>
        ) : (
          <span className="relative mt-1 block h-3">
            <span
              className={`absolute h-full min-w-0.5 rounded-xs ${color} ${step.status === "running" ? "motion-safe:animate-pulse" : ""}`}
              style={{ left: percent(step.at), width: percent(step.seconds) }}
            />
          </span>
        )}
      </td>
      <td className={number}>{human || step.status === "stopped" ? "" : duration(step.seconds)}</td>
      <td className={number} title={`${tokens(step.tokens_in)} in, ${tokens(step.tokens_out)} out`}>
        {step.models.length > 0 && tokens(step.tokens_in + step.tokens_out)}
      </td>
      <td className={number}>{step.models.length > 0 && dollars(step)}</td>
    </tr>
  );
}
