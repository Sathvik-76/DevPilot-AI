from fastapi import FastAPI
from pydantic import BaseModel

from app.graph import graph

app = FastAPI(title="DevPilot AI")


class RunRequest(BaseModel):
    task: str
    code: str


class RunResponse(BaseModel):
    agents_run: list[str]
    results: list[str]


@app.post("/run", response_model=RunResponse)
def run(request: RunRequest):
    final = graph.invoke({"task": request.task, "code": request.code, "done": [], "results": []})
    return RunResponse(agents_run=final["done"], results=final["results"])