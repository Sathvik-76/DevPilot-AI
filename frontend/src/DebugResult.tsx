import type { Debug } from "./api";
import { CodeView } from "./CodeView";

// What the agent can end with, from backend/app/agents/debug.py.
const VERDICT: Record<string, { title: string; text: string }> = {
  proven: { title: "Fix proven", text: "One test fails on your code and passes with the fix. It proves this one case, so still read the change." },
  elsewhere: { title: "The cause is not in this file", text: "So there is no fix to try." },
  not_reproduced: { title: "Not proven", text: "The test passes on your code, so it doesn't show the problem." },
  other_error: { title: "Not proven", text: "The test fails, but not with the exception from your error log." },
  fix_failed: { title: "Not proven", text: "The test still fails with the fix." },
  test_broken: { title: "Not proven", text: "The test does not compile." },
  sandbox_error: { title: "Not proven", text: "The sandbox could not start." },
};

export function DebugResult({ debug, working }: { debug: Debug; working: boolean }) {
  const verdict = VERDICT[debug.status] ?? { title: debug.status, text: "" };
  const good = debug.status === "proven" || debug.status === "elsewhere";
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-6">
      {working ? <p>The agent is still working on this. What you see is its newest try.</p> : (
        <div>
          <p className={`text-lg font-semibold ${good ? "" : "text-bug"}`}>{verdict.title}</p>
          <p className="max-w-[75ch]">{verdict.text}{debug.attempts > 1 && ` Attempt ${debug.attempts} of 3.`}</p>
        </div>
      )}
      <section>
        <h3 className="mb-1 font-semibold">Cause</h3>
        <p className="max-w-[75ch] whitespace-pre-line wrap-anywhere">{debug.cause}</p>
      </section>
      {debug.diff && <section><h3 className="mb-2 font-semibold">Suggested fix</h3><Diff text={debug.diff} /></section>}
      {debug.test_code && (
        <section><h3 className="mb-2 font-semibold">The test that shows the problem</h3><CodeView code={debug.test_code} /></section>
      )}
      {!working && debug.output && (
        <details>
          <summary className="cursor-pointer text-sm font-medium">
            {debug.status === "proven" ? "What your code did in this test" : "Output of the last try"}
          </summary>
          <pre className="mt-2 max-h-[32rem] overflow-auto rounded-lg border border-line bg-panel p-3 font-mono text-[0.8125rem]">{debug.output}</pre>
        </details>
      )}
    </div>
  );
}

function Diff({ text }: { text: string }) {
  const look = (line: string) =>
    line.startsWith("+") ? "bg-accent-soft" : line.startsWith("-") ? "bg-bug-soft" : line.startsWith("@@") ? "text-muted" : "";
  return (
    <div className="max-h-[36rem] overflow-auto rounded-lg border border-line bg-panel py-3 font-mono text-[0.8125rem] leading-5">
      <div className="w-max min-w-full">
        {/* The first two lines only name the two versions. */}
        {text.split("\n").slice(2).map((line, index) => (
          <div key={index} className={`px-4 whitespace-pre ${look(line)}`}>{line || " "}</div>
        ))}
      </div>
    </div>
  );
}
