import { useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm"; // adds tables, which the model likes to write
import { decide, getReport, resume, type Docs, type Run } from "./api";
import { CodeView } from "./CodeView";
import { DebugResult } from "./DebugResult";
import { download } from "./download";
import { Problem } from "./Problem";
import { PullRequestResult } from "./PullRequestResult";
import { TestsResult } from "./TestsResult";
import { Timeline } from "./Timeline";
import { Button, StatusBadge, Tabs, type TabItem } from "./ui";
import { useAction } from "./useAction";
import { useRun } from "./useRun";

export function RunPage({ id }: { id: string }) {
  const { run, setRun, error, retry } = useRun(id);

  if (!run) return error ? <Problem error={error} retry={retry} /> : <p>Loading the run…</p>;
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-6">
      <div>
        <div aria-live="polite"><StatusBadge status={run.status} testStatus={run.tests?.status} /></div>
        <h1 className="mt-2 text-2xl font-semibold tracking-tight wrap-anywhere">{run.title}</h1>
        <p className="mt-1 max-w-[75ch] text-muted">
          {run.plan_reason || (run.status === "running" && "The supervisor is choosing the agents…")}
        </p>
      </div>
      <Problem error={error} retry={retry} />
      {run.approval && <Approval run={run} onAnswer={setRun} />}
      {run.status === "unfinished" && <Resume run={run} onAnswer={setRun} />}
      <Timeline run={run} />
      <Results run={run} />
      {run.status === "finished" && <Report id={run.run_id} />}
    </div>
  );
}

/** What each agent made. An agent that makes something new needs one more entry here. */
function resultTabs(run: Run): TabItem[] {
  const tabs: TabItem[] = [];
  const review = run.results.find((result) => result.startsWith("review: "));
  if (run.tests) {
    const working = !run.approval && !run.agents_run.includes("test_gen");
    tabs.push({ name: "Tests", content: <TestsResult tests={run.tests} project={run.project} working={working} /> });
  }
  if (run.debug) {
    tabs.push({ name: "Cause and fix", content: <DebugResult debug={run.debug} working={!run.agents_run.includes("debug")} /> });
  }
  if (run.pr_review) tabs.push({ name: "Pull request review", content: <PullRequestResult review={run.pr_review} run={run} /> });
  if (review) tabs.push({ name: "Review", content: <ModelText text={review.slice("review: ".length)} /> });
  if (run.docs) tabs.push({ name: "Documentation", content: <DocsResult docs={run.docs} /> });
  if (run.code) tabs.push({ name: "Your code", content: <CodeView code={run.code} coverage={run.tests?.coverage ?? null} /> });
  return tabs;
}

function Results({ run }: { run: Run }) {
  const [chosen, setChosen] = useState<string | null>(null); // until the user picks one, the first tab is open
  const tabs = resultTabs(run);
  const open = tabs.find((tab) => tab.name === chosen) ?? tabs[0];
  if (!open) return null;
  return (
    <div>
      <Tabs tabs={tabs} open={open.name} onOpen={setChosen} />
      <div className="mt-5">{open.content}</div>
    </div>
  );
}

function DocsResult({ docs }: { docs: Docs }) {
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] justify-items-start gap-4">
      {docs.missing.length > 0 && <p className="text-bug">Not everything is documented. Left out: {docs.missing.length}.</p>}
      <div className="flex flex-wrap gap-2">
        <Button quiet onClick={() => download(`${docs.name}.md`, docs.markdown)}>Download as Markdown</Button>
        <Button quiet onClick={() => download(`${docs.name}.java`, docs.code)}>Download the code with Javadoc</Button>
      </div>
      <ModelText text={docs.markdown} />
    </div>
  );
}

/** The model writes Markdown about code we don't trust. This library never puts raw HTML on the page.
    Links and images are left out too: loading an image could send text to a stranger's server. */
function ModelText({ text }: { text: string }) {
  return (
    <div className="markdown">
      <Markdown remarkPlugins={[remarkGfm]} disallowedElements={["a", "img"]} unwrapDisallowed>{text}</Markdown>
    </div>
  );
}

type AnswerProps = { run: Run; onAnswer: (run: Run) => void };

function Approval({ run, onAnswer }: AnswerProps) {
  const [feedback, setFeedback] = useState("");
  const [approved, setApproved] = useState<boolean | null>(null); // nothing chosen yet, so nobody posts by accident
  const { run: send, busy, error } = useAction(async () =>
    onAnswer(await decide(run.run_id, { approved: approved === true, feedback })),
  );
  const [yes, no, hint, where] = run.pr_review
    ? ["Post on GitHub", "Don't post", "Why not? This is saved with the run.", "The review is below."]
    : ["Keep these tests", "Write them again", "What should change? The test agent follows this.", "The tests and their results are below."];
  const choice = "flex cursor-pointer items-center gap-2 text-sm font-medium";

  return (
    <div className="grid gap-3">
      <form className="grid justify-items-start gap-3 rounded-lg border border-risky bg-panel p-4 sm:p-5"
        onSubmit={(event) => { event.preventDefault(); send(); }}>
        <div>
          <h2 className="font-semibold">{run.approval!.question}</h2>
          <p className="text-sm text-muted">{where}</p>
        </div>
        <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
          <label className={choice}><input type="radio" name="answer" className="accent-accent" checked={approved === true} onChange={() => setApproved(true)} /> {yes}</label>
          <label className={choice}><input type="radio" name="answer" className="accent-accent" checked={approved === false} onChange={() => setApproved(false)} /> {no}</label>
        </div>
        {approved === false && (
          <label className="grid w-full max-w-2xl gap-1 text-sm font-medium">
            {hint}
            <textarea required rows={3} value={feedback} onChange={(event) => setFeedback(event.target.value)}
              className="rounded-md border border-line bg-page px-3 py-2 font-normal" />
          </label>
        )}
        <Button disabled={busy || approved === null}>{busy ? "Sending…" : "Send answer"}</Button>
      </form>
      <Problem error={error} retry={send} />
    </div>
  );
}

function Report({ id }: { id: string }) {
  // A plain link can't send who we are, so we fetch the file and hand it to the browser.
  const { run: load, busy, error } = useAction(async () => download(`devpilot-${id}.md`, await getReport(id)));
  return (
    <div className="grid justify-items-start gap-3">
      <Button quiet disabled={busy} onClick={load}>Download the report</Button>
      <Problem error={error} retry={load} />
    </div>
  );
}

function Resume({ run, onAnswer }: AnswerProps) {
  const { run: send, busy, error } = useAction(async () => onAnswer(await resume(run.run_id)));
  return (
    <div className="grid justify-items-start gap-3 rounded-lg border border-bug bg-panel p-4 sm:p-5">
      <p>{run.error ?? "The server stopped during this run."} Finished steps are saved and are not paid for again.</p>
      <Button disabled={busy} onClick={send}>{busy ? "Starting…" : "Resume"}</Button>
      <Problem error={error} retry={send} />
    </div>
  );
}
