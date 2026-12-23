# Keeps whole files: the projects people upload and the report of every finished run.
# In S3 when FILES_BUCKET is set, else in a folder on this machine, so local work needs no bucket.
# Postgres still holds what we search. If its data is gone, a project's index can be made again from here.
import json
import os
from functools import cache
from pathlib import Path
from urllib.parse import quote

import boto3
from botocore.config import Config

FOLDER = Path(__file__).resolve().parents[1] / ".files"


@cache
def client():
    # A network can drop an idle connection without telling us (see bedrock.py). So give up early and try again.
    # Our files are small, and writing one twice changes nothing.
    config = Config(connect_timeout=5, read_timeout=10, retries={"mode": "standard", "total_max_attempts": 3})
    # Not AWS_REGION: that's where Bedrock is. Its own session, because two threads can't share one to make clients.
    return boto3.Session().client("s3", region_name=os.environ["FILES_REGION"], config=config)


def write(key: str, text: str):
    bucket = os.getenv("FILES_BUCKET")
    if bucket:
        client().put_object(Bucket=bucket, Key=key, Body=text.encode())
    else:
        file = FOLDER / key
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(text.encode())


def read(key: str) -> str | None:
    """The file's text, or None when there is no such file."""
    bucket = os.getenv("FILES_BUCKET")
    if bucket:
        try:
            return client().get_object(Bucket=bucket, Key=key)["Body"].read().decode()
        except client().exceptions.NoSuchKey:
            return None
    file = FOLDER / key
    return file.read_bytes().decode() if file.is_file() else None


def project_key(name: str) -> str:
    # The name comes from the user. Quoted, it has no "/", so it can't point at another folder.
    return f"projects/{quote(name, safe='')}.json"


def save_project(name: str, files: dict[str, str]):
    # One file for the whole project: it's replaced in one step, never half.
    write(project_key(name), json.dumps(files))


def load_project(name: str) -> dict[str, str] | None:
    text = read(project_key(name))
    return json.loads(text) if text else None


def report_key(run_id: str) -> str:
    return f"runs/{run_id}/report.md"
