import operator
from typing import Annotated, TypedDict


class State(TypedDict):
    task: str                                   # what the user asked for
    code: str                                   # the Java code to work on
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
    feedback: str                               # what the human wants changed in the tests
    # Only for pull requests:
    pull_request: dict                          # repo, number, title, body and the commit we review
    files: list[dict]                           # its changed Java files: path, code, patch
    skipped: list[str]                          # files we did not review, and why
    file_reviews: Annotated[list[dict], operator.add]  # one per file, written at the same time
    review: dict                                # everything together, for the human and for GitHub
