# Decides which agents a task needs. The model picks them once, plain code runs them in order.
from app import llm
from app.state import State

# In the order they run. The test writer uses what the review found, and is last because it waits for a human.
AGENTS = {
    "review": "reads the Java code and reports bugs, risky code and style problems",
    "debug": "finds the cause of one error or wrong result that the user describes, and proves a fix for it",
    "docs": "writes documentation and Javadoc for the Java code",
    "test_gen": "writes JUnit tests for the Java code and runs them",
}

SYSTEM_PROMPT = (
    "You are the supervisor of a team of agents that work on Java code. Decide which agents a task needs.\n"
    + "".join(f"- {name}: {what}\n" for name, what in AGENTS.items())
    + "Judge by what the user wants, not by single words. "
    "Checking, judging or looking for problems is a review. "
    "Debugging needs a problem the user already has: an exception, or a result that is wrong. "
    "Pick an agent only when the task asks for its work, and respect it when the user rules one out. "
    "Pick no agent when the task asks for something none of them does, like renaming, translating or adding a feature. "
    "First give your reason in one short sentence, written to the user, then the agents."
)

SCHEMA = {
    "type": "object",
    "properties": {
        # First, so the model has to think about the task before it picks.
        "reason": {"type": "string"},
        "agents": {"type": "array", "items": {"type": "string", "enum": list(AGENTS)}},
    },
    "required": ["reason", "agents"],
    "additionalProperties": False,
}


def pick_agents(task: str) -> dict:
    # Only the task is sent, never the code: it's cheaper, and text hidden in the code can't change the plan.
    answer = llm.ask("supervisor", SYSTEM_PROMPT, f"<task>\n{task}\n</task>", max_tokens=1000, schema=SCHEMA)
    # The model says which agents, our code decides the order. This also drops duplicates.
    return {"agents": [name for name in AGENTS if name in answer["agents"]], "reason": answer["reason"]}


def supervisor(state: State):
    update = {}
    plan = state.get("plan")
    if plan is None:  # only the first time: the plan is saved with the run, so it's never paid for twice
        picked = pick_agents(state["task"])
        plan = picked["agents"]
        reason = picked["reason"]
        if state.get("error_log") and "debug" not in plan:  # a fixed rule: nobody sends an error without wanting its cause
            plan = [name for name in AGENTS if name in [*plan, "debug"]]
            reason += " You sent an error, so the debugging agent looks for its cause."
        if plan and state.get("project"):
            plan = ["retrieval", *plan]  # a fixed rule: the other agents need what it finds
        update = {"plan": plan, "plan_reason": reason}
    left = [agent for agent in plan if agent not in state["done"]]
    return update | {"next": left[0] if left else "finish"}
