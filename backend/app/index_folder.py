# Indexes the Java files of a folder. Usage: python -m app.index_folder <project name> <folder>
import sys
from pathlib import Path

from app import code_index

project, folder = sys.argv[1], Path(sys.argv[2])
files = {path.relative_to(folder).as_posix(): path.read_text(encoding="utf-8") for path in folder.rglob("*.java")}
if not files:
    sys.exit(f"No .java files in {folder.resolve()}")
code_index.setup()
print(code_index.index_project(project, files))
