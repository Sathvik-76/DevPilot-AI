# Runs inside the sandbox Lambda function: writes the files, runs the script, returns its exit code and output.
import os
import signal
import subprocess
import tempfile
from pathlib import Path


def handler(event, context):
    with tempfile.TemporaryDirectory() as folder:
        source, work = Path(folder, "src"), Path(folder, "work")
        work.mkdir()
        (source / "project").mkdir(parents=True)
        for name, java in event["files"].items():
            path = source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(java, encoding="utf-8")

        # Only these variables. Lambda's own environment holds AWS credentials.
        env = {"PATH": "/opt/jdk/bin:/usr/bin:/bin", "SRC": str(source), "WORK": str(work)}
        process = subprocess.Popen(
            ["sh", "-c", event["script"]], env=env, start_new_session=True,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
        )
        try:
            output, _ = process.communicate(timeout=event["timeout"])
            return {"exit_code": process.returncode, "output": output}
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)  # the shell and the Java process it started
            process.wait()
            return {"exit_code": None, "output": ""}
