# The one place that talks to GitHub. Reading a public pull request needs no token, posting a review does.
import os
import re
from urllib.parse import quote

import httpx

TOKEN = "DEVPILOT_GITHUB_TOKEN"  # not GITHUB_TOKEN: Codespaces sets that one, and it can do more than we need
MAX_FILES = 10                   # one paid model call per file
MAX_BYTES = 60_000               # per file


def can_post() -> bool:
    return bool(os.getenv(TOKEN))


def client() -> httpx.Client:
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if can_post():
        headers["Authorization"] = f"Bearer {os.environ[TOKEN]}"
    # Our code picks the host. If the user's link did, someone could point our server at a private address.
    return httpx.Client(base_url="https://api.github.com", headers=headers, timeout=15, follow_redirects=True)


def parse_url(url: str) -> tuple[str, int] | None:
    match = re.fullmatch(r"https://github\.com/([\w-]+/[\w.-]+)/pull/([0-9]+)(?:[/?#].*)?", url.strip(), re.ASCII)
    return (match[1], int(match[2])) if match else None


def get_pull_request(repo: str, number: int) -> dict:
    with client() as http:
        pull = http.get(f"/repos/{repo}/pulls/{number}").raise_for_status().json()
    return {
        "repo": repo,
        "number": number,
        "title": pull["title"],
        "body": (pull["body"] or "")[:5000],
        # We review and comment on exactly this commit, even if someone pushes while a human is deciding.
        "commit": pull["head"]["sha"],
        "changed_files": pull["changed_files"],
    }


def read_file(http: httpx.Client, pull: dict, path: str) -> str | None:
    """The whole file as it is in the pull request, or None when it's too big."""
    data = b""
    options = {"params": {"ref": pull["commit"]}, "headers": {"Accept": "application/vnd.github.raw+json"}}
    with http.stream("GET", f"/repos/{pull['repo']}/contents/{quote(path)}", **options) as response:
        response.raise_for_status()
        for part in response.iter_bytes():
            data += part
            if len(data) > MAX_BYTES:
                return None
    return data.decode("utf-8", errors="replace")


def load_java_files(pull: dict) -> tuple[list[dict], list[str]]:
    """Returns the changed Java files, and what was left out and why."""
    files, skipped = [], []
    with client() as http:
        url = f"/repos/{pull['repo']}/pulls/{pull['number']}/files"
        changed = http.get(url, params={"per_page": 100}).raise_for_status().json()
        if pull["changed_files"] > len(changed):
            skipped.append(f"{pull['changed_files'] - len(changed)} files after the first {len(changed)}")
        for file in changed:
            path = file["filename"]
            if not path.endswith(".java") or file["status"] == "removed":
                continue
            if not file.get("patch"):  # only renamed, or a change too big for GitHub to show
                skipped.append(f"{path}: GitHub shows no changed lines")
            elif len(files) == MAX_FILES:
                skipped.append(f"{path}: over the limit of {MAX_FILES} files")
            elif (code := read_file(http, pull, path)) is None:
                skipped.append(f"{path}: too big")
            else:
                files.append({"path": path, "code": code, "patch": file["patch"]})
    return files, skipped


def find_review(http: httpx.Client, url: str, marker: str) -> str | None:
    page = 1
    while reviews := http.get(url, params={"per_page": 100, "page": page}).raise_for_status().json():
        for review in reviews:
            if marker in (review["body"] or ""):
                return review["html_url"]
        page += 1
    return None


def post_review(pull: dict, body: str, comments: list[dict], run_id: str) -> str:
    """Posts the review once, and returns its address."""
    url = f"/repos/{pull['repo']}/pulls/{pull['number']}/reviews"
    marker = f"<!-- devpilot-run {run_id} -->"
    with client() as http:
        # If we crashed right after posting, the resumed run finds its own review here and doesn't post a second one.
        posted = find_review(http, url, marker)
        if posted:
            return posted
        review = {
            "commit_id": pull["commit"],
            "event": "COMMENT",  # fixed in code: whatever the model says, DevPilot never approves a pull request
            "body": f"{body}\n\n{marker}",
            "comments": [{**comment, "side": "RIGHT"} for comment in comments],
        }
        return http.post(url, json=review).raise_for_status().json()["html_url"]
