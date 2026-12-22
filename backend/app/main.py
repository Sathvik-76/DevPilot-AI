from botocore.exceptions import BotoCoreError, ClientError
from fastapi import FastAPI, HTTPException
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
    try:
        final = graph.invoke({"task": request.task, "code": request.code, "done": [], "results": []})
    except (ClientError, BotoCoreError) as error:
        raise HTTPException(status_code=502, detail=f"Bedrock call failed: {error}") from error
    return RunResponse(agents_run=final["done"], results=final["results"])