import operator
from typing import Annotated, TypedDict


class State(TypedDict):
    task: str                                   # what the user asked for
    code: str                                   # the Java code to work on
    next: str                                   # which agent the supervisor picked
    done: Annotated[list[str], operator.add]    # agents that already ran
    results: Annotated[list[str], operator.add] # each agent's output