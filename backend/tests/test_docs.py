from app import llm
from app.agents.docs import write_docs
from app.chunker import public_members, text_of, walk, parse
from app.sandbox import run_tests
from tests.test_sandbox import junit, needs_docker

CODE = """package com.shop;

import java.util.List;

public class Order {
    private int total;

    /** Written by a human. */
    public Order(int total) { this.total = total; }

    @Deprecated
    public <T> int add(List<T> items, int... prices) {
        return total;
    }

    void clear() {}
    private void hidden() {}

    public record Line(String name, int cents) {}
    interface Sink { void put(Line line); }
}
"""

# Tries to leave the comment in every way Java knows, and to put a link into the page.
NASTY = "ends */ public static int evil = 1; /* \\u002a\\u002f int evil2; @param x <img src=x> [link](http://x)"


def fill_in(monkeypatch, **changes):
    def ask(job, system_prompt, prompt, **options):
        member = {"what": "Does it.", "params": [], "returns": "a number"} | changes
        return {"members": [{"number": n} | member for n in range(0, 12)]}
    monkeypatch.setattr(llm, "ask", ask)
    return write_docs({"task": "document", "code": CODE, "results": [], "done": []})["docs"]


def tokens(code):
    return [text_of(n) for n in walk(parse(code)) if not n.children and "comment" not in n.type]


def test_finds_what_others_can_use():
    members = {m.name: m for m in public_members(CODE)}
    assert [(m.kind, m.signature) for m in public_members(CODE)] == [
        ("type", "public class Order"),
        ("constructor", "public Order(int total)"),
        ("method", "public <T> int add(List<T> items, int... prices)"),
        ("method", "void clear()"),
        ("type", "public record Line(String name, int cents)"),
        ("type", "interface Sink"),
        ("method", "void put(Line line)"),
    ]
    assert members["add"].params == ["items", "prices"]
    assert members["Line"].params == ["name", "cents"]


def test_only_comments_are_added(monkeypatch):
    docs = fill_in(monkeypatch, what=NASTY, returns=NASTY, params=[{"name": "items", "meaning": NASTY}])
    assert tokens(docs["code"]) == tokens(CODE)
    assert "\\u002a" not in docs["code"]
    assert docs["code"].count("/**") == 7  # six new ones, and the one a human wrote
    assert "<img" not in docs["markdown"].replace("\\<", "")
    assert "[link]" not in docs["markdown"].replace("\\[", "")


def test_made_up_parameters_and_results_are_dropped(monkeypatch):
    docs = fill_in(monkeypatch, params=[{"name": "invented", "meaning": "x"}, {"name": "line", "meaning": "the line"}])
    assert "invented" not in docs["markdown"] + docs["code"]
    assert "        /**\n         * Does it.\n         *\n         * @param line the line\n" not in docs["code"]
    assert "@param line the line" in docs["code"]
    assert docs["code"].count("@return") == 1  # only add() returns something


def test_what_the_model_leaves_out_is_shown(monkeypatch):
    docs = fill_in(monkeypatch, what=" ")
    assert len(docs["missing"]) == 7
    assert "Not documented" in docs["markdown"]
    assert docs["code"] == CODE


def test_no_class_means_no_model_call(monkeypatch):
    monkeypatch.setattr(llm, "ask", None)
    assert write_docs({"task": "", "code": "int x = 1;", "results": []})["done"] == ["docs"]


def test_docs_do_not_wait_for_the_approval_of_the_tests(graph, monkeypatch):
    replies = {"docs": {"members": []}, "test_gen": "class T {}"}
    monkeypatch.setattr(llm, "ask", lambda job, *args, **options: replies[job])
    state = graph.invoke({"task": "document and write tests", "code": CODE, "done": [], "results": []},
                         {"configurable": {"thread_id": "1"}})
    assert (state["plan"], state["done"]) == (["docs", "test_gen"], ["docs"])


@needs_docker
def test_the_documented_code_still_compiles(monkeypatch):
    docs = fill_in(monkeypatch, what=NASTY)
    test = "package com.shop;" + junit("assertEquals(1, new Order(1).add(null));")
    assert run_tests(docs["code"], test).status == "passed"
