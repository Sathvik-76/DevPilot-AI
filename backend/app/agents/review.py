from app import llm
from app.agents.pr_review import numbered
from app.agents.retrieval import related_code
from app.state import State
from app.untrusted import RULE, wrap

SYSTEM_PROMPT = (
    "You are a senior Java code reviewer. List real bugs first, then risky code, "
    "then style. Each line of the code to review starts with its number and a |, which are not part of the code. "
    "Start each issue with 'Line' and the number of the one line to change, not of a comment about it. "
    "Then give the problem and a fix. When you quote code, leave the numbers out. "
    "A real bug is code that breaks what its own names or comments promise. "
    "Missing null checks or input validation that nothing promises are risky code, not real bugs. "
    + RULE
)


def review(state: State):
    prompt = f"Task: {state['task']}\n\n{wrap('code', numbered(state['code']))}" + related_code(state)
    # The task can also ask for tests. Said last and as somebody else's job, because the model ignored it in the rules.
    prompt += (
        "\n\nYour part of this task is only the review. Another agent does the rest, for example the tests. "
        "Reply with the review alone: no tests, no test ideas, and nothing about the other parts."
    )
    return {"results": ["review: " + llm.ask("review", SYSTEM_PROMPT, prompt, max_tokens=8000)], "done": ["review"]}
