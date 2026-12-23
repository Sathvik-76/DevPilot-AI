# Finds the cause of an error the user reports, and proves the fix: one test has to fail on the user's code
# and pass on the fixed code. The model's word alone is never enough.
import difflib
import re

from app import code_index, llm
from app.agents.retrieval import related_code
from app.chunker import same_package
from app.sandbox import class_name, run_tests
from app.state import State
from app.untrusted import RULE, wrap

MAX_ATTEMPTS = 3

SYSTEM_PROMPT = (
    "You are a Java debugger. The user has code and a problem: an exception, or a result that is wrong. "
    "Find what causes this problem, which is often not the line where it shows. "
    "Explain the cause in a few plain sentences: which input or state leads to it, and why. "
    "Then write the whole corrected file. Fix only this problem and change as little as possible: "
    "nothing renamed, nothing tidied up, no other bugs fixed. "
    "Don't hide an exception by catching it, and don't return a made-up value. "
    "Also write one small JUnit 5 test class in the same package. It must fail on the current code because of the "
    "reported problem, and pass on the corrected file. Check the correct result, and let exceptions pass through. "
    "Use only JUnit Jupiter, Mockito's mock() and the JDK. "
    "If the cause is not in this file, set in_this_file to false, say where to look, and leave both codes empty. "
    + RULE
)

SCHEMA = {
    "type": "object",
    "properties": {
        # First, so the model has worked out the cause before it writes the fix.
        "cause": {"type": "string"},
        "in_this_file": {"type": "boolean"},
        "fixed_code": {"type": "string"},
        "test_code": {"type": "string"},
    },
    "required": ["cause", "in_this_file", "fixed_code", "test_code"],
    "additionalProperties": False,
}

MESSAGES = {
    "proven": "A test fails on your code and passes with the fix.",
    "elsewhere": "The cause is not in this file, so there is no fix to try.",
    "not_reproduced": "NOT PROVEN: the test passes on your code, so it doesn't show the problem.",
    "other_error": "NOT PROVEN: the test fails on your code, but not with the exception from your error log.",
    "fix_failed": "NOT PROVEN: the test still fails with the fix.",
    "test_broken": "NOT PROVEN: the test does not compile.",
    "sandbox_error": "NOT PROVEN: the sandbox could not start.",
}


def lines_in_log(log: str, code: str) -> str:
    """The lines of this file that a stack trace names, with their text, because a model is bad at counting lines."""
    source = code.split("\n")
    numbers = dict.fromkeys(int(n) for n in re.findall(rf"\({re.escape(class_name(code))}\.java:(\d{{1,7}})\)", log))
    return "\n".join(f"line {n}: {source[n - 1].strip()}" for n in numbers if 0 < n <= len(source))


def exceptions_in(text: str) -> set[str]:
    # Full names only, like java.lang.NullPointerException. A test can be called throwsNullPointerException.
    return set(re.findall(r"\b(?:[a-z]\w*\.)+[A-Z]\w*(?:Exception|Error)\b", text))


def find_cause(state: State):
    log, last = state.get("error_log", ""), state.get("debug")
    prompt = f"Task: {state['task']}\n\n{wrap('code', state['code'])}" + related_code(state)
    if log:
        prompt += f"\n\nThe error the user saw:\n{wrap('error-log', log)}"
        if lines := lines_in_log(log, state["code"]):
            prompt += f"\nIt names these lines of the code:\n{wrap('lines', lines)}"
    if last:
        prompt += (
            f"\n\nYour last try:\n{wrap('last-cause', last['cause'])}\n{wrap('last-fix', last['fixed_code'])}\n"
            f"{wrap('last-test', last['test_code'])}\n{MESSAGES[last['status']]}\n{wrap('output', last['output'])}\n"
            "Work out whether the cause, the fix or the test was wrong, and try again."
        )
    answer = llm.ask("debug", SYSTEM_PROMPT, prompt, max_tokens=16000, schema=SCHEMA)
    found = {
        "cause": answer["cause"], "fixed_code": "", "test_code": "", "diff": "",
        "status": "elsewhere", "output": "", "attempts": last["attempts"] + 1 if last else 1,
    }
    if answer["in_this_file"]:
        found |= {
            "fixed_code": answer["fixed_code"],
            "test_code": same_package(answer["test_code"], state["code"]),
            "diff": diff(state["code"], answer["fixed_code"]),
            "status": "untested",
        }
    return {"debug": found}


def diff(old: str, new: str) -> str:
    # Made by plain code, so it shows every change, also one the model doesn't mention.
    start = len(old) - len(old.lstrip("\n"))  # the model leaves out empty lines at the top
    old_lines, new_lines = old.splitlines(), ("\n" * start + new.lstrip("\n")).splitlines()
    return "\n".join(difflib.unified_diff(old_lines, new_lines, "your code", "fixed", lineterm=""))


def try_fix(state: State):
    found = state["debug"]
    if found["status"] == "elsewhere":
        return {}
    project_files = code_index.load_files(state["project"]) if state.get("project") else []
    status, output = prove(state["code"], found, state.get("error_log", ""), project_files)
    return {"debug": found | {"status": status, "output": output}}


def prove(code: str, found: dict, log: str, project_files: list[str]) -> tuple[str, str]:
    before = run_tests(code, found["test_code"], project_files)
    problems = {"passed": "not_reproduced", "test_compile_error": "test_broken", "sandbox_error": "sandbox_error"}
    if before.status in problems:
        return problems[before.status], before.output
    # A failing test, code that doesn't compile and a run that never ends all count as showing a problem.
    # But when the log names an exception, the failing test has to show that one.
    expected = exceptions_in(log)
    if before.status == "test_failure" and expected and not expected & exceptions_in(before.output):
        return "other_error", before.output
    after = run_tests(found["fixed_code"], found["test_code"], project_files)
    if after.status == "passed":
        return "proven", before.output  # what the user's code did, as evidence
    problems = {"test_compile_error": "test_broken", "sandbox_error": "sandbox_error"}
    return problems.get(after.status, "fix_failed"), after.output


def after_try(state: State) -> str:
    found = state["debug"]
    finished = found["status"] in ("proven", "elsewhere", "sandbox_error")
    return "report_fix" if finished or found["attempts"] >= MAX_ATTEMPTS else "find_cause"


def report_fix(state: State):
    found = state["debug"]
    text = f"debug: {MESSAGES[found['status']]} (attempts: {found['attempts']})\n\n{found['cause']}"
    if found["diff"]:
        text += f"\n\n```diff\n{found['diff']}\n```\n\n```java\n{found['test_code']}\n```"
    return {"results": [text], "done": ["debug"]}
