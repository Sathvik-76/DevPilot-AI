import type { Coverage, Tests } from "./api";
import { CodeView } from "./CodeView";
import { Button } from "./ui";

// What the sandbox can say, from backend/app/sandbox.py.
const VERDICT: Record<string, string> = {
  passed: "All tests pass.",
  test_failure: "Either the code has a bug, or a test expects the wrong thing.",
  code_error: "Your code does not compile, so no tests ran.",
  test_compile_error: "The tests do not compile.",
  timeout: "The run took too long and was stopped.",
  sandbox_error: "The sandbox could not start.",
};

function download(name: string, text: string) {
  // The browser already has the code, so it makes the file itself and asks the server for nothing.
  const address = URL.createObjectURL(new Blob([text], { type: "text/x-java" }));
  const link = document.createElement("a");
  link.href = address;
  link.download = name;
  link.click();
  URL.revokeObjectURL(address);
}

/** JUnit ends its output with lines like "[ 3 tests failed ]". */
function countTests(output: string, what: "successful" | "failed"): number | null {
  const found = output.match(new RegExp(`\\[\\s*(\\d+) tests ${what}\\s*\\]`));
  return found && Number(found[1]);
}

// While the agent works, the code can be newer than the last test result, so we don't show that result then.
export function TestsResult({ tests, project, working }: { tests: Tests; project: string | null; working: boolean }) {
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-6">
      {working ? <p>The agent is still working on these tests.</p> : <Verdict tests={tests} />}
      {!working && tests.status === "code_error" && <MissingCode output={tests.output} project={project} />}
      <section>
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h3 className="font-mono text-sm font-medium">{tests.file_name}</h3>
          {!working && <Button quiet onClick={() => download(tests.file_name, tests.code)}>Download the tests</Button>}
        </div>
        <CodeView code={tests.code} />
      </section>
      {!working && tests.set_aside.length > 0 && (
        <section>
          <h3 className="font-semibold">Extra tests that failed</h3>
          <p className="mb-2 max-w-[75ch] text-sm text-muted">
            They are not part of the code above. Most likely they expect the wrong thing, but they may point at a bug.
          </p>
          <CodeView code={tests.set_aside.join("\n\n")} />
        </section>
      )}
      {!working && tests.output && (
        <details>
          <summary className="cursor-pointer text-sm font-medium">Output of the test run</summary>
          <pre className="mt-2 max-h-[32rem] overflow-auto rounded-lg border border-line bg-panel p-3 font-mono text-[0.8125rem]">{tests.output}</pre>
        </details>
      )}
    </div>
  );
}

/** Most code that doesn't compile here only misses another class of its project. Then we say how to give it to us. */
function MissingCode({ output, project }: { output: string; project: string | null }) {
  // javac writes "symbol:   class Warehouse" for a class it can't find, and "package org.x does not exist".
  const unique = (pattern: RegExp) => [...new Set([...output.matchAll(pattern)].map((found) => found[1]))];
  const classes = unique(/symbol:\s+class (\w+)/g);
  const packages = unique(/package ([\w.]+) does not exist/g);
  if (!classes.length && !packages.length) return <p>The output below shows the compiler's errors.</p>;
  return (
    <section className="max-w-[75ch] rounded-lg bg-risky-soft p-4">
      <p>It uses code that DevPilot doesn't have: <strong>{[...classes, ...packages].join(", ")}</strong>.</p>
      <p className="mt-2">
        {project
          ? `The indexed project "${project}" doesn't have it either. Index it again if it changed.`
          : <>If that is part of your project, <a className="font-medium text-accent underline" href="#/new/project">index the project</a> first. Then start a new run and enter its name under "Indexed project".</>}
        {packages.length > 0 && " Libraries such as Spring can't be used: the sandbox has only Java and JUnit."}
      </p>
    </section>
  );
}

function Verdict({ tests }: { tests: Tests }) {
  const passed = countTests(tests.output, "successful");
  const failed = countTests(tests.output, "failed");
  return (
    <section className="grid gap-x-10 gap-y-5 md:grid-cols-2">
      <div>
        {passed !== null && failed !== null && (
          <p className="text-lg font-semibold">
            {passed} passed{failed > 0 && <>, <span className="text-bug">{failed} failed</span></>}
          </p>
        )}
        <p>
          {VERDICT[tests.status] ?? tests.status}
          {tests.attempts > 1 && ` Attempt ${tests.attempts} of 3.`}
        </p>
        {tests.failed.length > 0 && (
          <ul className="mt-2 list-disc pl-5 font-mono text-[0.8125rem] wrap-anywhere text-bug">
            {tests.failed.map((name) => <li key={name}>{name.split(".").pop()}</li>)}
          </ul>
        )}
      </div>
      {tests.coverage && <CoverageResult now={tests.coverage} first={tests.first_coverage} />}
    </section>
  );
}

function CoverageResult({ now, first }: { now: Coverage; first: Coverage | null }) {
  const improved = first && (first.lines_covered < now.lines_covered || first.branches_covered < now.branches_covered);
  return (
    <div className="grid content-start gap-3 text-sm">
      <Meter label="Lines that ran" value={now.lines_covered} of={now.lines} />
      {now.branches > 0 && <Meter label="Outcomes of conditions tested" value={now.branches_covered} of={now.branches} />}
      {improved && <p className="text-muted">The first version ran {first.lines_covered} lines and {first.branches_covered} outcomes.</p>}
      {now.never_ran.length + now.half_tested.length > 0 && <p className="text-muted">"Your code" marks the missed lines.</p>}
    </div>
  );
}

function Meter({ label, value, of }: { label: string; value: number; of: number }) {
  return (
    <div>
      <p className="mb-1 flex justify-between"><span>{label}</span><span className="tabular-nums">{value} of {of}</span></p>
      <div className="h-2 overflow-hidden rounded-full bg-line">
        <div className="h-full rounded-full bg-accent" style={{ width: `${(100 * value) / of}%` }} />
      </div>
    </div>
  );
}
