# Runs inside the sandbox Lambda function: writes the files, runs the script, returns its exit code and output.
import ctypes
import os
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path


ON_LAMBDA = "AWS_LAMBDA_FUNCTION_NAME" in os.environ
if ON_LAMBDA:
    # A process whose parent has ended normally moves to process 1. With this setting (PR_SET_CHILD_SUBREAPER)
    # it moves to us instead, so clean_up can find processes that try to outlive their run.
    ctypes.CDLL(None).prctl(36, 1, 0, 0, 0)


def our_children() -> list[int]:
    found = []
    for stat in Path("/proc").glob("[0-9]*/stat"):
        try:
            parent = stat.read_text(errors="replace").rpartition(")")[2].split()[1]
        except OSError:  # it ended while we were looking
            continue
        if int(parent) == os.getpid():
            found.append(int(stat.parent.name))
    return found


def clean_up():
    """Lambda may use this machine for the next run, so nothing of this one may stay: no process and no file."""
    while True:
        for child in our_children():
            os.kill(child, signal.SIGKILL)
        try:
            os.waitpid(-1, 0)  # its own children now belong to us, so look again
        except ChildProcessError:
            break
    for path in Path("/tmp").iterdir():  # the only folder on Lambda that can be written to
        if path.is_dir() and not path.is_symlink():
            subprocess.run(["chmod", "-R", "u+rwx", str(path)])  # it may have locked its folders
            shutil.rmtree(path)
        else:
            path.unlink()


def handler(event, context):
    try:
        return run(event)
    finally:
        if ON_LAMBDA:  # never on your own machine, where /tmp holds other files
            clean_up()


def run(event):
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
