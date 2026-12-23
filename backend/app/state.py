import operator
from typing import Annotated, TypedDict


class State(TypedDict):
    task: str                                   # what the user asked for
    code: str                                   # the Java code to work on
    error_log: str                              # optional: the error the user saw, e.g. a stack trace
    project: str                                # optional: an indexed project the code belongs to
    related_code: str                           # what the retrieval agent found in that project
    plan: list[str]                             # the agents the supervisor picked, in order
    plan_reason: str                            # why it picked them
    next: str                                   # which agent runs now
    done: Annotated[list[str], operator.add]    # agents that already ran
    results: Annotated[list[str], operator.add] # each agent's output
    test_code: str                              # the JUnit tests the LLM wrote
    test_status: str                            # what the sandbox said, e.g. "passed"
    test_output: str                            # compiler or JUnit output
    attempts: int                               # how many times tests were written
    coverage: dict                              # what the tests reached, see app/coverage.py
    first_coverage: dict                        # the same for the first version of the tests
    more_tests: str                             # extra tests for missed lines, not accepted yet
    more_rounds: int                            # how many times extra tests were written
    more_errors: str                            # why the last extra tests did not compile
    failed_tests: list[str]                     # names of the tests that fail
    set_aside: list[str]                        # extra tests that failed, so they are not part of test_code
    gained: bool                                # True when the last extra tests reached something new
    feedback: str                               # what the human wants changed in the tests
    debug: dict                                 # the cause, the fix and whether it was proven, see agents/debug.py
    docs: dict                                  # the documentation, see agents/docs.py
    # Only for pull requests:
    pull_request: dict                          # repo, number, title, body and the commit we review
    files: list[dict]                           # its changed Java files: path, code, patch
    skipped: list[str]                          # files we did not review, and why
    file_reviews: Annotated[list[dict], operator.add]  # one per file, written at the same time
    review: dict                                # everything together, for the human and for GitHub
