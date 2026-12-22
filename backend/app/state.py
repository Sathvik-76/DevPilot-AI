import operator
from typing import Annotated, TypedDict


class State(TypedDict):
    task: str                                   # what the user asked for
    code: str                                   # the Java code to work on
    project: str                                # optional: an indexed project the code belongs to
    related_code: str                           # what the retrieval agent found in that project
    next: str                                   # which agent the supervisor picked
    done: Annotated[list[str], operator.add]    # agents that already ran
    results: Annotated[list[str], operator.add] # each agent's output
    test_code: str                              # the JUnit tests the LLM wrote
    test_status: str                            # what the sandbox said, e.g. "passed"
    test_output: str                            # compiler or JUnit output
    attempts: int                               # how many times tests were written
    feedback: str                               # what the human wants changed in the tests
