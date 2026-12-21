from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_run_endpoint():
    response = client.post("/run", json={"task": "review and write tests", "code": "class A {}"})
    assert response.status_code == 200
    assert response.json()["agents_run"] == ["review", "test_gen"]