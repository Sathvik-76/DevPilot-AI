# Compiles and runs untrusted Java. On your machine in a locked-down Docker container, on AWS in a Lambda function.
import hashlib
import json
import os
import re
import subprocess
import tempfile
import uuid
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import boto3
from botocore.config import Config

from app.chunker import qualified_path

IMAGE = "devpilot-sandbox"
TIMEOUT_SECONDS = 60

# The same script runs in both places. $SRC holds the Java files, $WORK is for output. Each stage has its own exit code,
# so we know what failed without parsing compiler output.
# -sourcepath: javac compiles a project file only when the code really uses it.
SCRIPT = """
javac -sourcepath $SRC/project -d $WORK/out $SRC/main/*.java > $WORK/log 2>&1 || { tail -c 4000 $WORK/log; exit 10; }
javac -cp $WORK/out:/opt/junit.jar -d $WORK/out $SRC/test/*.java > $WORK/log 2>&1 || { tail -c 4000 $WORK/log; exit 11; }
java -jar /opt/junit.jar execute -cp $WORK/out --scan-classpath --fail-if-no-tests \
  --disable-banner --disable-ansi-colors --details=tree > $WORK/log 2>&1
code=$?
tail -c 4000 $WORK/log
[ $code -eq 0 ] && grep -q " 0 tests failed" $WORK/log || exit 12
"""

STATUS = {0: "passed", 10: "code_error", 11: "test_compile_error", 12: "test_failure"}


@dataclass
class SandboxResult:
    status: str
    output: str


def class_name(java: str) -> str:
    # Java needs the file name to match the public class name.
    match = re.search(r"\bpublic\s+(?:\w+\s+)*?(?:class|interface|enum|record)\s+(\w+)", java)
    match = match or re.search(r"\b(?:class|interface|enum|record)\s+(\w+)", java)
    return match.group(1) if match else "Main"


def source_files(code: str, test_code: str, project_files: list[str]) -> dict[str, str]:
    files = {f"main/{class_name(code)}.java": code, f"test/{class_name(test_code)}.java": test_code}
    for java in project_files:
        # The path comes from the package and class name, never from the user, so it can't leave the folder.
        name = qualified_path(java)
        if name:
            files[f"project/{name}"] = java
    return files


def run_tests(code: str, test_code: str, project_files: list[str] = ()) -> SandboxResult:
    files = source_files(code, test_code, project_files)
    function = os.getenv("SANDBOX_FUNCTION")
    if function:
        # Lambda never shares an environment between tenants. One tenant per submitted code means
        # that code can't touch anyone else's run, while its own retries still start fast.
        return run_in_lambda(function, files, tenant=hashlib.sha256(code.encode()).hexdigest())
    return run_in_docker(files)


@cache
def lambda_client():
    # No automatic retry: it would run the same tests twice.
    config = Config(read_timeout=TIMEOUT_SECONDS + 60, retries={"total_max_attempts": 1})
    # Not AWS_REGION: that's where Bedrock is, and the sandbox runs next to our API.
    return boto3.client("lambda", region_name=os.environ["SANDBOX_REGION"], config=config)


def run_in_lambda(function: str, files: dict[str, str], tenant: str) -> SandboxResult:
    payload = {"script": SCRIPT, "files": files, "timeout": TIMEOUT_SECONDS}
    response = lambda_client().invoke(FunctionName=function, TenantId=tenant, Payload=json.dumps(payload))
    answer = json.loads(response["Payload"].read())
    if "FunctionError" in response:  # it ran out of memory, or the tests killed it
        return SandboxResult("sandbox_error", answer.get("errorMessage", "The sandbox crashed."))
    return to_result(answer["exit_code"], answer["output"])


def to_result(exit_code: int | None, output: str) -> SandboxResult:
    if exit_code is None:
        return SandboxResult("timeout", f"Stopped after {TIMEOUT_SECONDS} seconds.")
    return SandboxResult(STATUS.get(exit_code, "sandbox_error"), output)


def run_in_docker(files: dict[str, str]) -> SandboxResult:
    name = f"devpilot-{uuid.uuid4().hex[:8]}"
    with tempfile.TemporaryDirectory() as folder:
        Path(folder).chmod(0o755)  # Linux: lets the container's non-root user read it
        Path(folder, "project").mkdir()
        for path, java in files.items():
            file = Path(folder, path)
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(java, encoding="utf-8")

        command = [
            "docker", "run", "--rm", "--name", name,
            "--network", "none",
            "--memory", "512m", "--cpus", "1", "--pids-limit", "128",
            "--read-only", "--tmpfs", "/work:mode=1777,size=64m", "--tmpfs", "/tmp:size=64m",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "-v", f"{folder}:/src:ro", "-e", "SRC=/src", "-e", "WORK=/work",
            IMAGE, "sh", "-c", SCRIPT,
        ]
        try:
            done = subprocess.run(
                command, capture_output=True, encoding="utf-8", errors="replace", timeout=TIMEOUT_SECONDS
            )
        except subprocess.TimeoutExpired:
            # The timeout only kills the docker command, not the container.
            subprocess.run(["docker", "rm", "-f", name], capture_output=True)
            return to_result(None, "")
    return to_result(done.returncode, done.stdout or done.stderr)
