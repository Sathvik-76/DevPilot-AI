from app.graph import graph


def run(task):
    return graph.invoke({"task": task, "code": "class A {}", "done": [], "results": []})


def test_review_only():
    assert run("review this code")["done"] == ["review"]


def test_review_and_tests():
    assert run("review and write tests")["done"] == ["review", "test_gen"]


def test_unknown_task_runs_nothing():
    assert run("say hello")["done"] == []