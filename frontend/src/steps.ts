// What the page calls the steps of the graph (backend/app/graph.py). A new step works without an entry here:
// it then shows its own name.
const NAMES: Record<string, string> = {
  supervisor: "Pick the agents",
  retrieval: "Find related code",
  review: "Review the code",
  write_tests: "Write tests",
  run_in_sandbox: "Run the tests",
  write_more_tests: "Write extra tests",
  run_more_tests: "Run the extra tests",
  approval: "Your decision",
  load_files: "Read the pull request",
  review_file: "Review a file",
  pr_approval: "Your decision",
  post_review: "Post on GitHub",
};

const DETAILS: Record<string, string> = {
  passed: "all pass",
  test_failure: "some fail",
  test_compile_error: "don't compile",
  code_error: "your code doesn't compile",
  timeout: "stopped for taking too long",
  sandbox_error: "the sandbox didn't start",
  reached_more: "reached more code",
  nothing_new: "reached nothing new, not kept",
};

export const stepName = (name: string) => NAMES[name] ?? name.replaceAll("_", " ");
export const stepDetail = (detail: string) => DETAILS[detail] ?? detail;
