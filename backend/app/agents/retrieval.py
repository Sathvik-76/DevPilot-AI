from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever

from app import code_index
from app.state import State
from app.untrusted import wrap

MAX_CHARS = 12_000  # keeps one huge method from filling the prompt


class CodeRetriever(BaseRetriever):
    """Our own hybrid search behind LangChain's standard interface, so LangSmith shows what each search found."""
    project: str

    def _get_relevant_documents(self, query: str, *, run_manager=None) -> list[Document]:
        chunks = code_index.search(self.project, query)
        return [Document(chunk["text"], metadata={k: v for k, v in chunk.items() if k != "text"}) for chunk in chunks]


def find_related(project: str, code: str) -> tuple[str, str]:
    """Returns the related code itself, and a short list of what was found."""
    documents = CodeRetriever(project=project).invoke(code)
    related = "\n\n".join(
        f"// {d.metadata['path']} line {d.metadata['line']}, class {d.metadata['class_name']}\n{d.page_content}"
        for d in documents
    )
    names = [(d.metadata["kind"], d.metadata["class_name"], d.metadata["name"]) for d in documents]
    found = ", ".join(f"{owner}.{name}" if kind == "method" else owner for kind, owner, name in names)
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
