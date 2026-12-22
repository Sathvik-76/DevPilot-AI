import re
import subprocess
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

from app.chunker import qualified_path

IMAGE = "devpilot-sandbox"
TIMEOUT_SECONDS = 60

# Runs inside the container. Each stage has its own exit code,
# so we know what failed without parsing compiler output.
# -sourcepath: javac compiles a project file only when the code really uses it.
SCRIPT = """
javac -sourcepath /src/project -d /work/out /src/main/*.java > /work/log 2>&1 || { tail -c 4000 /work/log; exit 10; }
javac -cp /work/out:/opt/junit.jar -d /work/out /src/test/*.java > /work/log 2>&1 || { tail -c 4000 /work/log; exit 11; }
java -jar /opt/junit.jar execute -cp /work/out --scan-classpath --fail-if-no-tests \
  --disable-banner --disable-ansi-colors --details=tree > /work/log 2>&1
code=$?
tail -c 4000 /work/log
[ $code -eq 0 ] && grep -q " 0 tests failed" /work/log || exit 12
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


def write_project(folder: Path, files: list[str]):
    folder.mkdir()
    for java in files:
        # The path comes from the package and class name, never from the user, so it can't leave the folder.
        name = qualified_path(java)
        if name:
            path = folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(java, encoding="utf-8")


def run_tests(code: str, test_code: str, project_files: list[str] = ()) -> SandboxResult:
    name = f"devpilot-{uuid.uuid4().hex[:8]}"
    with tempfile.TemporaryDirectory() as folder:
        Path(folder).chmod(0o755)  # Linux: lets the container's non-root user read it
        for part, java in (("main", code), ("test", test_code)):
            path = Path(folder, part, f"{class_name(java)}.java")
            path.parent.mkdir()
            path.write_text(java, encoding="utf-8")
        write_project(Path(folder, "project"), project_files)

        command = [
            "docker", "run", "--rm", "--name", name,
            "--network", "none",
            "--memory", "512m", "--cpus", "1", "--pids-limit", "128",
            "--read-only", "--tmpfs", "/work:mode=1777,size=64m", "--tmpfs", "/tmp:size=64m",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "-v", f"{folder}:/src:ro",
            IMAGE, "sh", "-c", SCRIPT,
        ]
        try:
            done = subprocess.run(
                command, capture_output=True, encoding="utf-8", errors="replace", timeout=TIMEOUT_SECONDS
            )
        except subprocess.TimeoutExpired:
            # The timeout only kills the docker command, not the container.
            subprocess.run(["docker", "rm", "-f", name], capture_output=True)
            return SandboxResult("timeout", f"Stopped after {TIMEOUT_SECONDS} seconds.")

    if done.returncode not in STATUS:
        return SandboxResult("sandbox_error", done.stderr or done.stdout)
    return SandboxResult(STATUS[done.returncode], done.stdout)
