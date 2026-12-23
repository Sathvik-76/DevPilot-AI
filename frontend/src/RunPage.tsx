import { useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm"; // adds tables, which the model likes to write
import { decide, resume, type Run } from "./api";
import { Problem } from "./Problem";
import { PullRequestResult } from "./PullRequestResult";
import { TestsResult } from "./TestsResult";
import { useAction } from "./useAction";
import { useRun } from "./useRun";

const STATUS = {
  running: "Running",
  waiting_for_approval: "Waiting for you",
  unfinished: "Stopped before the end",
  finished: "Finished",
};

const AGENTS: Record<string, string> = {
  retrieval: "Find related code",
  review: "Review the code",
  test_gen: "Write and run tests",
  pr_review: "Review the pull request",
};

export function RunPage({ id }: { id: string }) {
  const { run, setRun, error, retry } = useRun(id);

  if (!run) return error ? <Problem error={error} retry={retry} /> : <p>Loading the run…</p>;
  return (
    <>
      <h1 aria-live="polite" data-status={run.status}>{STATUS[run.status]}</h1>
      <Problem error={error} retry={retry} />
      <Plan run={run} />
      <CodeReview run={run} />
      {run.tests && <TestsResult tests={run.tests} working={!run.approval && !run.agents_run.includes("test_gen")} />}
      {run.pr_review && <PullRequestResult review={run.pr_review} run={run} />}
      {run.approval && <Approval run={run} onAnswer={setRun} />}
      {run.status === "unfinished" && <Resume run={run} onAnswer={setRun} />}
    </>
  );
}

function Plan({ run }: { run: Run }) {
  if (!run.plan.length) {
    return <p>{run.status === "running" ? "The supervisor is choosing the agents…" : run.plan_reason}</p>;
  }
  const current = run.status === "finished" ? undefined : run.plan.find((agent) => !run.agents_run.includes(agent));
  return (
    <section>
      <p>{run.plan_reason}</p>
      <ol className="plan">
        {run.plan.map((agent) => {
          const state = run.agents_run.includes(agent) ? "done" : agent === current ? "current" : "next";
          return <li key={agent} data-state={state}>{AGENTS[agent] ?? agent} <small>{state}</small></li>;
        })}
      </ol>
    </section>
  );
}

function CodeReview({ run }: { run: Run }) {
  const text = run.results.find((result) => result.startsWith("review: "));
  if (!text) return null;
  return (
    <section>
      <h2>Review</h2>
      {/* The model writes Markdown about code we don't trust. This library never puts raw HTML on the page.
          Links and images are left out too: loading an image could send text to a stranger's server. */}
      <div className="markdown">
        <Markdown remarkPlugins={[remarkGfm]} disallowedElements={["a", "img"]} unwrapDisallowed>
          {text.slice("review: ".length)}
        </Markdown>
      </div>
    </section>
  );
}

type AnswerProps = { run: Run; onAnswer: (run: Run) => void };

function Approval({ run, onAnswer }: AnswerProps) {
  const [feedback, setFeedback] = useState("");
  const [approved, setApproved] = useState<boolean | null>(null); // nothing chosen yet, so nobody posts by accident
  const { run: send, busy, error } = useAction(async () =>
    onAnswer(await decide(run.run_id, { approved: approved === true, feedback })),
  );
  const [yes, no, hint] = run.pr_review
    ? ["Post on GitHub", "Don't post", "Why not? This is saved with the run."]
    : ["Keep these tests", "Write them again", "What should change? The test agent follows this."];

  return (
    <>
      <form className="approval" onSubmit={(event) => { event.preventDefault(); send(); }}>
        <h2>{run.approval!.question}</h2>
        <label><input type="radio" name="answer" checked={approved === true} onChange={() => setApproved(true)} /> {yes}</label>
        <label><input type="radio" name="answer" checked={approved === false} onChange={() => setApproved(false)} /> {no}</label>
        {approved === false && (
          <label>
            {hint}
            <textarea required rows={3} value={feedback} onChange={(event) => setFeedback(event.target.value)} />
          </label>
        )}
        <button disabled={busy || approved === null}>{busy ? "Sending…" : "Send answer"}</button>
      </form>
      <Problem error={error} retry={send} />
    </>
  );
}

function Resume({ run, onAnswer }: AnswerProps) {
  const { run: send, busy, error } = useAction(async () => onAnswer(await resume(run.run_id)));
  return (
    <section className="approval">
      <p>{run.error ?? "The server stopped during this run."} Finished steps are saved and are not paid for again.</p>
      <button disabled={busy} onClick={send}>{busy ? "Starting…" : "Resume"}</button>
      <Problem error={error} retry={send} />
    </section>
  );
}
