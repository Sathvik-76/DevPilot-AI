from app import code_index
from app.state import State
from app.untrusted import wrap

MAX_CHARS = 12_000  # keeps one huge method from filling the prompt


def find_related(project: str, code: str) -> tuple[str, str]:
    """Returns the related code itself, and a short list of what was found."""
    chunks = code_index.search(project, code)
    related = "\n\n".join(f"// {c['path']} line {c['line']}, class {c['class_name']}\n{c['text']}" for c in chunks)
    found = ", ".join(f"{c['class_name']}.{c['name']}" if c["kind"] == "method" else c["class_name"] for c in chunks)
    return related[:MAX_CHARS], found or "nothing related found"


def retrieve(state: State):
    related, found = find_related(state["project"], state["code"])
    return {"related_code": related, "results": [f"retrieval: {found}"], "done": ["retrieval"]}


def related_code(state: State) -> str:
    # What the other agents add to their prompt. Empty when the run has no project.
    if not state.get("related_code"):
        return ""
    return (
        f"\n\n{wrap('related-code', state['related_code'])}\n"
        "The related code comes from the same project and was found by a search, so some of it may not matter. "
        "Use it to check how the code above uses other classes."
    )
