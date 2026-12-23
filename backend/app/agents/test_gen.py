import re
from typing import Literal

from langgraph.types import Command, interrupt

from app import code_index, llm
from app.agents.retrieval import related_code
from app.chunker import add_tests, cut_tests, same_package
from app.coverage import has_gaps, list_gaps, score, summary
from app.sandbox import run_tests
from app.state import State
from app.untrusted import RULE, wrap

MAX_ATTEMPTS = 3
MAX_MORE_ROUNDS = 2  # extra model calls for code the tests don't reach

SYSTEM_PROMPT = (
    "You write JUnit 5 tests for Java code. Use only JUnit Jupiter, Mockito and the JDK. "
    "Test what the code is meant to do, judging by its names and comments, "
    "even if the current code gets it wrong. "
    "When the code needs another class that stores data or calls something outside, such as a repository or a payment "
    "gateway, make a stand-in with mock() and verify() the calls that matter. Don't use @Mock or MockitoExtension. "
    "Never mock the class you test, plain data classes or JDK classes. "
    "Put the tests in one class in the same package as the code. "
    "Reply with one ```java block and nothing else. "
    + RULE
)

MESSAGES = {
    "passed": "tests pass",
    "code_error": "the submitted code does not compile, so no tests were run",
    "test_compile_error": f"the tests still did not compile after {MAX_ATTEMPTS} attempts",
    "test_failure": "tests ran and some failed: either the code has a bug or a test expects the wrong thing",
    "timeout": "the run was stopped for taking too long",
    "sandbox_error": "the sandbox could not start",
}


def extract_java(reply: str) -> str:
    match = re.search(r"```(?:java)?\s*\n(.*?)```", reply, re.DOTALL)
    return match.group(1) if match else reply


def write_tests(state: State):
    prompt = f"Task: {state['task']}\n\n{wrap('code', state['code'])}" + related_code(state)
    reviews = [result for result in state["results"] if result.startswith("review:")]
    if reviews:
        prompt += (
            f"\n\n{wrap('review', reviews[0])}\n"
            "For each real bug in the review, write a test that expects the correct behaviour, "
            "so it fails until the bug is fixed. "
            "Don't test anything the review lists as risky code or style."
        )
    if state.get("test_code"):
        prompt += f"\n\n{wrap('last-tests', state['test_code'])}"
    if state.get("test_status") == "test_compile_error":
        prompt += f"\nThey did not compile:\n{wrap('errors', state['test_output'])}\nFix them."
    if state.get("feedback"):
        if has_gaps(state.get("coverage")):  # the human sees this list too, and may ask for a line of it
            prompt += f"\nThey miss this:\n{wrap('missed', list_gaps(state['coverage'], state['code']))}"
        if state.get("set_aside"):
            prompt += f"\nThese extra tests failed and were set aside:\n{wrap('set-aside', set_aside_code(state))}"
        prompt += f"\nA human wants this changed:\n<feedback>\n{state['feedback']}\n</feedback>\nFollow it."
    reply = llm.ask("test_gen", SYSTEM_PROMPT, prompt, max_tokens=12000)
    test_code = same_package(extract_java(reply), state["code"])
    return {"test_code": test_code, "attempts": state.get("attempts", 0) + 1}


def run(state: State, test_code: str):
    # The code may use other classes of its project, so the compiler needs those too.
    project_files = code_index.load_files(state["project"]) if state.get("project") else []
    return run_tests(state["code"], test_code, project_files)


def run_in_sandbox(state: State):
    result = run(state, state["test_code"])
    return {
        "test_status": result.status, "test_output": result.output,
        "coverage": result.coverage, "first_coverage": result.coverage, "more_rounds": 0, "more_errors": "",
        "failed_tests": result.failed, "set_aside": [],
    }


def after_run(state: State) -> str:
    # Only retry when the tests don't compile. A failing test may be a real bug,
    # and "fixing" it would teach the test to accept the bug.
    if state["test_status"] == "test_compile_error" and state["attempts"] < MAX_ATTEMPTS:
        return "write_tests"
    # Only ask a human about tests that actually ran.
    if state["test_status"] not in ("passed", "test_failure"):
        return "report_tests"
    # After feedback the human decides what the tests look like, so we add nothing on our own.
    if has_gaps(state["coverage"]) and not state.get("feedback"):
        return "write_more_tests"
    return "approval"


def write_more_tests(state: State):
    prompt = (
        f"{wrap('code', state['code'])}" + related_code(state) +
        f"\n\n{wrap('tests', state['test_code'])}\n"
        "These tests already exist and stay as they are. JaCoCo measured what they don't reach:\n"
        f"{wrap('missed', list_gaps(state['coverage'], state['code']))}\n"
        "Write a new test class with only the extra tests that reach this. "
        "Work out which input leads to each line, and check the result the code is meant to give. "
        "Skip what no input can reach."
    )
    if state.get("more_errors"):
        prompt += (
            f"\n\nYour last try:\n{wrap('last-tests', state['more_tests'])}\n"
            f"It did not compile:\n{wrap('errors', state['more_errors'])}\nFix it."
        )
    if state["set_aside"]:
        # The model must not see what the code really returned: it would just expect that, right or wrong.
        prompt += (
            f"\n\nThese tests failed, so they were set aside:\n{wrap('set-aside', set_aside_code(state))}\n"
            "Don't write them again, also not in another form."
        )
    reply = llm.ask("test_gen", SYSTEM_PROMPT, prompt, max_tokens=12000)
    return {"more_tests": extract_java(reply), "more_rounds": state["more_rounds"] + 1}


def run_more_tests(state: State):
    # Plain code puts the new tests next to the old ones. The model never gets to rewrite a test that already runs,
    # because it could "fix" one that fails for a good reason.
    name = f"MissedCode{state['more_rounds']}"
    together = add_tests(state["test_code"], state["more_tests"], name)
    result = run(state, together)
    # Extra tests aim at rare corners, where the model often guesses the result wrong. One that fails is not thrown
    # away, because it may have found a bug. But it's shown apart, so it can't raise a false alarm in the real tests.
    wrong = {test.split(".")[-1] for test in result.failed if test.split(".")[-2].endswith(f"${name}")}
    together, cut = cut_tests(together, name, wrong)
    set_aside = state["set_aside"] + cut
    if cut:
        result = run(state, together)
    same_failures = (result.status, result.failed) == (state["test_status"], state["failed_tests"])
    if same_failures and score(result.coverage) > score(state["coverage"]):
        return {
            "test_code": together, "test_output": result.output, "coverage": result.coverage,
            "set_aside": set_aside, "gained": True, "more_errors": "",
        }
    # Nothing new was reached, so the tests we had stay.
    errors = result.output if result.status == "test_compile_error" else ""
    return {"gained": False, "more_errors": errors, "set_aside": set_aside}


def after_more(state: State) -> str:
    # Another round only makes sense when the last one helped, or when it just has to be repaired.
    useful = state["gained"] or state["more_errors"]
    if useful and has_gaps(state["coverage"]) and state["more_rounds"] < MAX_MORE_ROUNDS:
        return "write_more_tests"
    return "approval"


def approval(state: State) -> Command[Literal["write_tests", "report_tests"]]:
    # The run stops here and is saved. The human's answer comes back as `decision`.
    decision = interrupt({
        "question": "Keep these tests?",
        "test_status": state["test_status"],
        "test_code": state["test_code"],
        "test_output": state["test_output"],
        "coverage": state.get("coverage"),
        "set_aside": state.get("set_aside", []),
    })
    if decision["approved"]:
        return Command(goto="report_tests")
    return Command(goto="write_tests", update={"feedback": decision["feedback"], "attempts": 0})


def set_aside_code(state: State) -> str:
    return "\n\n".join(state["set_aside"])


def set_aside_text(state: State) -> str:
    if not state.get("set_aside"):
        return ""
    return (
        f"\n\n{len(state['set_aside'])} extra tests failed and are not part of the tests above. "
        "Most likely they expect the wrong thing, but they may point at a bug:\n\n"
        f"```java\n{set_aside_code(state)}\n```"
    )


def coverage_text(state: State) -> str:
    coverage = state.get("coverage")
    if not coverage:
        return ""
    text = f"The tests reach {summary(coverage)}."
    if score(coverage) > score(state["first_coverage"]):
        text += f" The first version reached {summary(state['first_coverage'])}."
    if has_gaps(coverage):
        text += f" Not reached:\n{list_gaps(coverage, state['code'])}"
    return text + "\n\n"


def report_tests(state: State):
    text = (
        f"test_gen: {MESSAGES[state['test_status']]} (attempts: {state['attempts']})\n\n"
        f"{coverage_text(state)}"
        f"```java\n{state['test_code']}\n```\n\n{state['test_output']}"
        f"{set_aside_text(state)}"
    )
    return {"results": [text], "done": ["test_gen"]}
