# Makes the clients that talk to Bedrock.
import os
from functools import cache
from threading import Lock

import boto3
from botocore.config import Config

session = cache(boto3.Session)  # finds the AWS credentials once
making = Lock()                 # boto3 can't make two clients from one session at the same time


def new_client(read_timeout: float, attempts: int):
    """Use one client for one call, or for calls right after each other, and close it.

    A client keeps its connections open for the next call. But a network can drop an idle connection without telling
    either side. The next call then waits for an answer that never comes, until the timeout. That once took 5 minutes.
    boto3's own tcp_keepalive setting doesn't help: Linux waits 2 hours before it checks an idle connection.
    A new connection costs a fraction of a second, and next to an answer that takes seconds, nobody notices.
    """
    config = Config(
        connect_timeout=5, read_timeout=read_timeout, retries={"mode": "standard", "total_max_attempts": attempts},
    )
    with making:
        return session().client("bedrock-runtime", region_name=os.getenv("AWS_REGION", "us-east-1"), config=config)
