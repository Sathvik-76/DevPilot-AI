import type { Coverage, Tests } from "./api";

// What the sandbox can say, from backend/app/sandbox.py.
const VERDICT: Record<string, string> = {
  passed: "All tests pass.",
  test_failure: "Some tests fail. Either the code has a bug, or a test expects the wrong thing.",
  code_error: "Your code does not compile, so no tests were run.",
  test_compile_error: "The tests do not compile.",
  timeout: "The run took too long and was stopped.",
  sandbox_error: "The sandbox could not start.",
};

// While the agent works, the code can be newer than the last test result, so we don't show that result then.
export function TestsResult({ tests, working }: { tests: Tests; working: boolean }) {
  return (
    <section>
      <h2>Tests</h2>
      <p>
        {working ? "The agent is still working on these tests." : VERDICT[tests.status] ?? tests.status}
        {tests.attempts > 1 && ` Attempt ${tests.attempts} of 3.`}
      </p>
      {!working && tests.coverage && <CoverageResult now={tests.coverage} first={tests.first_coverage} />}
      <h3>JUnit code</h3>
      <pre>{tests.code}</pre>
      {!working && tests.set_aside.length > 0 && (
        <>
          <h3>Extra tests that failed</h3>
          <p>They are not part of the code above. Most likely they expect the wrong thing, but they may point at a bug.</p>
          <pre>{tests.set_aside.join("\n\n")}</pre>
        </>
      )}
      {!working && tests.output && (
        <>
          <h3>Output of the test run</h3>
          <pre>{tests.output}</pre>
        </>
      )}
    </section>
  );
}

function CoverageResult({ now, first }: { now: Coverage; first: Coverage | null }) {
  const improved = first && (first.lines_covered < now.lines_covered || first.branches_covered < now.branches_covered);
  return (
    <>
      <h3>Coverage</h3>
      <p>
        The tests run {now.lines_covered} of {now.lines} lines
        {now.branches > 0 && ` and ${now.branches_covered} of ${now.branches} outcomes of the conditions`}.
        {improved && ` The first version ran ${first.lines_covered} lines and ${first.branches_covered} outcomes.`}
      </p>
      {now.never_ran.length > 0 && <p>Lines that never ran: {now.never_ran.join(", ")}</p>}
      {now.half_tested.length > 0 && <p>Conditions tested only one way, on lines: {now.half_tested.join(", ")}</p>}
    </>
  );
}
