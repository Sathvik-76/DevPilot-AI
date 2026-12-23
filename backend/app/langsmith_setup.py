# Sends every step of a run to LangSmith, so you can see what each agent got, answered and cost.
# LangSmith is an outside service, and a trace holds the submitted code. So this is off unless LANGSMITH_API_KEY is set.
import os


def setup() -> bool:
    on = bool(os.getenv("LANGSMITH_API_KEY")) and os.getenv("LANGSMITH_TRACING", "").lower() != "false"
    # LangChain reads these two itself. The older V2 name wins over the other one, so we set both.
    os.environ["LANGSMITH_TRACING"] = os.environ["LANGSMITH_TRACING_V2"] = str(on).lower()
    os.environ.setdefault("LANGSMITH_PROJECT", "devpilot")
    return on
