# Cuts Java files into pieces that make sense on their own: one per method, plus one overview per class.
from dataclasses import dataclass

import tree_sitter_java
from tree_sitter import Language, Node, Parser

JAVA = Language(tree_sitter_java.language())
TYPES = {"class_declaration", "interface_declaration", "enum_declaration", "record_declaration"}
METHODS = {"method_declaration", "constructor_declaration", "compact_constructor_declaration"}


@dataclass
class Chunk:
    path: str
    class_name: str
    name: str    # the method name, or the class name for an overview
    kind: str    # "class" or "method"
    line: int    # where it starts in the file
    text: str

    @property
    def embed_text(self) -> str:
        # A method alone doesn't say which class it belongs to, so we add that before embedding it.
        return f"// {self.path}, {self.kind} {self.class_name}.{self.name}\n{self.text}"


def parse(code: str) -> Node:
    return Parser(JAVA).parse(code.encode()).root_node


def text_of(node: Node) -> str:
    return node.text.decode(errors="replace")


def walk(node: Node):
    yield node
    for child in node.children:
        yield from walk(child)


def members(type_node: Node) -> list[Node]:
    body = type_node.child_by_field_name("body")
    found = []
    for child in body.named_children if body else []:
        # Enums keep their methods one level deeper.
        found += child.named_children if child.type == "enum_body_declarations" else [child]
    return found


def with_comment(node: Node) -> tuple[str, int]:
    # The Javadoc says what the code is for, which is what searches are about.
    comment = node.prev_named_sibling
    if comment and comment.type == "block_comment":
        return f"{text_of(comment)}\n{text_of(node)}", comment.start_point[0] + 1
    return text_of(node), node.start_point[0] + 1


def overview(type_node: Node) -> str:
    # The whole class without method bodies and without nested types, which get their own chunks.
    source, start = type_node.text, type_node.start_byte
    parts, position = [], 0
    for member in members(type_node):
        cut = member if member.type in TYPES else None
        if member.type in METHODS:
            cut = member.child_by_field_name("body")
        if cut:
            parts += [source[position:cut.start_byte - start].rstrip(), b";" if cut is not member else b""]
            position = cut.end_byte - start
    return b"".join([*parts, source[position:]]).decode(errors="replace")


def chunk_file(path: str, code: str) -> list[Chunk]:
    chunks = []
    for node in walk(parse(code)):
        if node.type not in TYPES:
            continue
        class_name = text_of(node.child_by_field_name("name"))
        full_text, line = with_comment(node)
        comment = full_text.removesuffix(text_of(node))
        chunks.append(Chunk(path, class_name, class_name, "class", line, comment + overview(node)))
        for member in members(node):
            if member.type in METHODS:
                name = text_of(member.child_by_field_name("name"))
                text, line = with_comment(member)
                chunks.append(Chunk(path, class_name, name, "method", line, text))
    return chunks


@dataclass
class Names:
    declared: set[str]  # classes this code defines itself
    types: set[str]     # other classes it mentions
    calls: set[str]     # methods it calls


def names_in(code: str) -> Names:
    declared, types, calls = set(), set(), set()
    for node in walk(parse(code)):
        if node.type in TYPES:
            declared.add(text_of(node.child_by_field_name("name")))
        elif node.type == "type_identifier":
            types.add(text_of(node))
        elif node.type == "method_invocation":
            calls.add(text_of(node.child_by_field_name("name")))
        elif node.type == "identifier" and text_of(node)[:1].isupper():
            types.add(text_of(node))  # static use, like Money.of(...)
    return Names(declared, types - declared, calls)


def class_lines(code: str) -> set[int]:
    """The lines with the word class, enum and so on. Java uses that line for code it adds to a class itself."""
    types = [node for node in walk(parse(code)) if node.type in TYPES]
    return {next(c for c in node.children if c.type != "modifiers").start_point[0] + 1 for node in types}


def package_line(code: str) -> str:
    return next((text_of(n) for n in parse(code).children if n.type == "package_declaration"), "")


def same_package(test_code: str, code: str) -> str:
    """Puts the tests in the package of the code. Models like to invent one, and then nothing compiles."""
    package = package_line(code)
    invented = package_line(test_code)
    if invented:
        return test_code.replace(invented, package, 1)
    return f"{package}\n{test_code}" if package else test_code


def add_tests(test_code: str, more: str, name: str) -> str:
    """Adds the tests of a second class to the first one, as a class inside it.
    Nothing in the first class changes, and tests with the same name can't clash."""
    old, new = parse(test_code), parse(more)
    old_class = next((n for n in old.children if n.type == "class_declaration"), None)
    new_class = next((n for n in new.children if n.type == "class_declaration"), None)
    if not old_class or not new_class:
        return test_code
    source = test_code.encode()
    has = {text_of(n) for n in old.children if n.type == "import_declaration"}
    imports = [text_of(n) for n in new.children if n.type == "import_declaration" and text_of(n) not in has]
    # Imports go after the package line, or at the very top.
    top = max((n.end_byte for n in old.children if n.type == "package_declaration"), default=0)
    end = old_class.child_by_field_name("body").end_byte - 1  # just before the last }
    body = text_of(new_class.child_by_field_name("body"))
    return "".join([
        source[:top].decode(), "".join(f"\n{line}" for line in imports),
        source[top:end].decode(), f"\n    @org.junit.jupiter.api.Nested\n    class {name} {body}\n",
        source[end:].decode(),
    ])


def cut_tests(test_code: str, class_name: str, names: set[str]) -> tuple[str, list[str]]:
    """Takes the named methods out of one class. Returns the rest, and the methods it took out."""
    source, cut = test_code.encode(), []
    for node in walk(parse(test_code)):
        if node.type == "class_declaration" and text_of(node.child_by_field_name("name")) == class_name:
            cut = [m for m in members(node) if m.type in METHODS and text_of(m.child_by_field_name("name")) in names]
    for method in reversed(cut):  # from the end, so the positions of the others stay right
        source = source[:method.start_byte].rstrip() + source[method.end_byte:]
    return source.decode(), [text_of(method) for method in cut]


def qualified_path(code: str) -> str | None:
    # com/shop/Money.java: the only place javac looks for the class com.shop.Money.
    root = parse(code)
    package = next((n for n in root.children if n.type == "package_declaration"), None)
    types = [n for n in root.children if n.type in TYPES]
    if not types:
        return None
    public = [n for n in types if any(c.type == "modifiers" and "public" in text_of(c).split() for c in n.children)]
    name = text_of((public or types)[0].child_by_field_name("name"))
    names = [text_of(n) for n in walk(package) if n.type == "identifier"] if package else []
    return "/".join([*names, name]) + ".java"
