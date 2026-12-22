import pytest

from app import llm
from app.agents import supervisor
from app.agents.supervisor import AGENTS, SCHEMA
from evals.routing import by_keywords
from evals.routing_cases import CASES

pick_agents = supervisor.pick_agents  # the real one: conftest replaces it in every test


@pytest.fixture
def model(monkeypatch):
    # Answers like the model would, and keeps what it was asked.
    asked = []

    def answer(agents):
        def ask(job, system_prompt, prompt, **options):
            asked.append({"job": job, "prompt": prompt, **options})
            return {"reason": "because", "agents": agents} if job == "supervisor" else "a reply"
        monkeypatch.setattr(llm, "ask", ask)
        monkeypatch.setattr(supervisor, "pick_agents", pick_agents)
        return asked
    return answer


def run(graph, task, **extra):
    state = {"task": task, "code": "class SecretCode {}", "done": [], "results": [], **extra}
    return graph.invoke(state, {"configurable": {"thread_id": "1"}})


def test_latest_does_not_mean_test(graph, model):
    # The old keyword rules started the test agent here, because "latest" contains "test".
    assert by_keywords("check the latest changes") == {"test_gen"}
    asked = model(["review"])
    final = run(graph, "check the latest changes")
    assert final["done"] == ["review"]
    assert "check the latest changes" in asked[0]["prompt"]


def test_our_code_decides_the_order(model):
    model(["test_gen", "review", "review"])
    assert pick_agents("anything")["agents"] == ["review", "test_gen"]


def test_plans_once_and_never_sees_the_code(graph, model):
    asked = model(["review", "test_gen"])
    run(graph, "review and write tests")
    assert [call["job"] for call in asked] == ["supervisor", "review", "test_gen"]
    assert "SecretCode" not in asked[0]["prompt"]


def test_no_agents_needed(graph, model):
    asked = model([])
    final = run(graph, "say hello", project="shop")
    assert (final["plan"], final["done"], final["plan_reason"]) == ([], [], "because")
    assert len(asked) == 1


def test_retrieval_runs_first_when_there_is_a_project(graph, model, monkeypatch):
    monkeypatch.setattr("app.code_index.search", lambda project, code: [])
    model(["review"])
    assert run(graph, "review", project="shop")["done"] == ["retrieval", "review"]


def test_the_model_can_only_pick_agents_that_exist():
    assert SCHEMA["properties"]["agents"]["items"]["enum"] == list(AGENTS)
    assert all(expected <= set(AGENTS) for _, expected in CASES)
