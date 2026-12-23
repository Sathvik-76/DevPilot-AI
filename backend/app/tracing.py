# Notes what every step of a run did: how long it took, which models it called, and what that cost.
import functools
from contextvars import ContextVar
from dataclasses import dataclass

from langgraph.errors import GraphInterrupt
from langgraph.runtime import get_runtime
from psycopg_pool import ConnectionPool

from app import history

# Dollars per million tokens, in and out. From AWS's price file for us-east-1, on 22 December 2026.
# A model that is not listed gets no cost at all, because a wrong number is worse than none.
PRICES = {
    "global.anthropic.claude-haiku-4-5-20251001-v1:0": (1.00, 5.00),
    "global.anthropic.claude-sonnet-4-6": (3.00, 15.00),
    "amazon.titan-embed-text-v2:0": (0.02, 0.00),
}

# The model calls of the step that runs now. Every step has its own list, also when several run at the same time.
calls: ContextVar[list | None] = ContextVar("calls", default=None)


@dataclass(frozen=True)
class Trace:
    """Given to the graph as its context. Without one (evals, unit tests), nothing is noted."""
    pool: ConnectionPool
    run_id: str


def cost(model: str, tokens_in: int, tokens_out: int) -> float | None:
    if model not in PRICES:
        return None
    price_in, price_out = PRICES[model]
    return (tokens_in * price_in + tokens_out * price_out) / 1_000_000


def count(model: str, tokens_in: int, tokens_out: int):
    """Called after every model call, by the two files that talk to Bedrock."""
    if calls.get() is not None:
        calls.get().append({"model": model, "in": tokens_in, "out": tokens_out, "cost": cost(model, tokens_in, tokens_out)})


def traced(name: str, node, detail=lambda state, update: ""):
    """Wraps a step of the graph. `detail` gives one line about it, first with an empty update, then with the real one."""
    @functools.wraps(node)  # LangGraph reads the type hints of a step, so they have to stay visible
    def step(state, *args, **kwargs):
        trace = get_runtime(Trace).context
        if trace is None:
            return node(state, *args, **kwargs)
        before = detail(state, {})
        # A step that waited for a human starts a second time when the answer comes. That is still the same step.
        step_id, waited = history.start_step(trace.pool, trace.run_id, name, before)
        mine = []
        token = calls.set(mine)
        try:
            update = node(state, *args, **kwargs)
        except GraphInterrupt:
            history.end_step(trace.pool, step_id, "waiting", before, mine)
            raise
        except Exception:
            # Tokens of a failed step are paid for too. The graph's own state would lose them.
            history.end_step(trace.pool, step_id, "failed", before, mine)
            raise
        finally:
            calls.reset(token)
        after = detail(state, update) if isinstance(update, dict) else before
        history.end_step(trace.pool, step_id, "answered" if waited else "done", after, mine)
        return update
    return step
