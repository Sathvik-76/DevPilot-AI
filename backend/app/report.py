# The last step of every run: writes everything into one Markdown file and stores it.
from langchain_core.runnables import RunnableConfig

from app import storage
from app.state import State


def report(state: State) -> str:
    parts = [f"# {state['task']}", "\n\n".join(state["results"]) or "No agent was needed."]
    if state["code"]:
        parts.append(f"## The submitted code\n\n```java\n{state['code']}\n```")
    if state.get("error_log"):
        parts.append(f"## The error\n\n```\n{state['error_log']}\n```")
    return "\n\n".join(parts) + "\n"


def save_report(state: State, config: RunnableConfig):
    # A step like the others: if storing fails, the run can be resumed, and only this step runs again.
    # The same run always writes the same file, so doing it twice changes nothing.
    storage.write(storage.report_key(config["configurable"]["thread_id"]), report(state))
