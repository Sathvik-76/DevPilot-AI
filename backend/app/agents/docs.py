# Documents Java code. The model only fills in a form with descriptions. Plain code reads the signatures from the
# code itself and puts the comments in, so the model can't invent a method or change the code.
import html
import re
import textwrap

from app import llm
from app.agents.retrieval import related_code
from app.chunker import Member, add_comments, public_members
from app.sandbox import class_name
from app.state import State
from app.untrusted import RULE, show_hidden, wrap

MAX_MEMBERS = 60  # more would not fit into one answer

SYSTEM_PROMPT = (
    "You write reference documentation for Java code, for developers who use it without reading it. "
    "You get the code and a numbered list of its types and methods. Describe each one of the list once, by its number. "
    "For a type, say in 'what' what it is for and how its methods are used together. "
    "For a method, say what it does, what happens at the limits, and which exceptions it throws and when. "
    "Describe what the code really does. When its name or comment promises something else, say so. "
    "Don't write what the signature already shows. Never guess about code you can't see. "
    "Leave 'params' empty for a type, and 'returns' empty when nothing is returned. "
    "Write short plain sentences, without Markdown and HTML. "
    + RULE
)

SCHEMA = {
    "type": "object",
    "properties": {
        "members": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "number": {"type": "integer"},
                    "what": {"type": "string"},
                    "params": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {"name": {"type": "string"}, "meaning": {"type": "string"}},
                            "required": ["name", "meaning"],
                            "additionalProperties": False,
                        },
                    },
                    "returns": {"type": "string"},
                },
                "required": ["number", "what", "params", "returns"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["members"],
    "additionalProperties": False,
}


def write_docs(state: State):
    members = public_members(state["code"])
    if not members:
        return {"results": ["docs: no Java class was found in the code"], "done": ["docs"]}
    listed = "\n".join(f"{n}. {member.signature}" for n, member in enumerate(members[:MAX_MEMBERS], start=1))
    prompt = (
        f"{wrap('code', state['code'])}" + related_code(state) + f"\n\nDescribe these:\n{wrap('list', listed)}"
    )
    answer = llm.ask("docs", SYSTEM_PROMPT, prompt, max_tokens=12000, schema=SCHEMA)
    texts = {}
    for text in answer["members"]:
        if 0 < text["number"] <= len(members) and text["what"].strip():
            texts.setdefault(text["number"] - 1, text)
    docs = {
        "name": class_name(state["code"]),
        "markdown": to_markdown(members, texts),
        # A comment somebody already wrote stays as it is.
        "code": add_comments(state["code"], {
            members[n].start: to_javadoc(members[n], text) for n, text in texts.items() if not members[n].documented
        }),
        "missing": [member.signature for n, member in enumerate(members) if n not in texts],
    }
    return {"docs": docs, "results": ["docs: " + docs["markdown"]], "done": ["docs"]}


def details(member: Member, text: dict) -> tuple[list[tuple[str, str]], str]:
    meanings = {param["name"]: param["meaning"] for param in text["params"]}
    params = [(name, meanings[name]) for name in member.params if meanings.get(name)]  # only parameters that exist
    returns = member.kind == "method" and "void" not in member.signature.split("(")[0].split()
    return params, text["returns"] if returns else ""


def for_markdown(text: str) -> str:
    return re.sub(r"([\\`*_\[\]<>|#])", r"\\\1", " ".join(show_hidden(text).split()))


def to_markdown(members: list[Member], texts: dict[int, dict]) -> str:
    parts = []
    for n, member in enumerate(members):
        parts.append(f"## {member.name}\n\n`{member.signature}`" if member.kind == "type" else f"### `{member.signature}`")
        if n not in texts:
            parts.append("*Not documented.*")
            continue
        params, returns = details(member, texts[n])
        parts.append(for_markdown(texts[n]["what"]))
        if params:
            parts.append("\n".join(f"- `{name}`: {for_markdown(meaning)}" for name, meaning in params))
        if returns:
            parts.append(f"Returns: {for_markdown(returns)}")
    return "\n\n".join(parts)


def for_javadoc(text: str) -> str:
    # A */ would end the comment, and Java reads \u002a\u002f as */ too. What follows would be real code.
    text = html.escape(" ".join(show_hidden(text).split()), quote=False)
    return text.replace("\\", "&#92;").replace("*/", "*&#47;").replace("@", "&#64;")


def to_javadoc(member: Member, text: dict) -> list[str]:
    params, returns = details(member, text)
    lines = textwrap.wrap(for_javadoc(text["what"]), 100)
    tags = [f"@param {name} {for_javadoc(meaning)}" for name, meaning in params]
    tags += [f"@return {for_javadoc(returns)}"] if returns else []
    if tags:
        lines.append("")
    for tag in tags:
        lines += textwrap.wrap(tag, 100, subsequent_indent="    ")
    return lines
