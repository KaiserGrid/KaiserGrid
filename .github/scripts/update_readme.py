import json
import os
import re
import urllib.request
from datetime import datetime

USER = os.getenv("GITHUB_REPOSITORY_OWNER", "KaiserGrid")
TOKEN = os.getenv("GITHUB_TOKEN", "")
README_PATH = "README.md"
TOP_VISIBLE = 10  # Set to None to show all repos in one uncollapsed table


def fetch_repos(username: str) -> list[dict]:
    repos = []
    page = 1
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{username}-readme-updater",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"

    while True:
        url = (
            f"https://api.github.com/users/{username}/repos"
            f"?per_page=100&sort=pushed&page={page}"
        )
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=20) as resp:
            batch = json.loads(resp.read().decode("utf-8"))
        if not batch:
            break
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1

    # Keep only original repositories created & committed by you
    original = [
        r for r in repos
        if not r.get("fork")
        and not r.get("disabled")
        and r["name"].lower() != username.lower()
        and (r.get("size", 0) > 0 or r.get("pushed_at") != r.get("created_at"))
    ]
    original.sort(key=lambda r: r.get("pushed_at", ""), reverse=True)
    return original


def clean_md_cell(text: str, max_len: int = 120) -> str:
    if not text:
        return "_No description added yet._"
    cleaned = " ".join(text.split()).replace("|", "\\|")
    if len(cleaned) > max_len:
        cleaned = cleaned[: max_len - 1].rstrip() + "…"
    return cleaned


def format_stack(repo: dict) -> str:
    items = []
    if repo.get("language"):
        items.append(repo["language"])
    for topic in repo.get("topics", [])[:2]:
        if topic.lower() != (repo.get("language") or "").lower():
            items.append(topic)
    if not items:
        return "`Source`"
    return " ".join(f"`{item}`" for item in items[:3])


def format_date(iso_str: str) -> str:
    if not iso_str:
        return "—"
    dt = datetime.strptime(iso_str[:10], "%Y-%m-%d")
    return dt.strftime("%b %d, %Y")


def build_table(repos: list[dict]) -> str:
    lines = [
        "| Repository | Summary | Stack | Stars | Updated |",
        "| :--- | :--- | :--- | :---: | :---: |",
    ]
    for r in repos:
        name = f"[**{r['name']}**]({r['html_url']})"
        summary = clean_md_cell(r.get("description") or "")
        stack = format_stack(r)
        stars = r.get("stargazers_count", 0)
        updated = format_date(r.get("pushed_at", ""))
        lines.append(f"| {name} | {summary} | {stack} | {stars} | {updated} |")
    return "\n".join(lines)


def render_section(repos: list[dict]) -> str:
    total = len(repos)
    if TOP_VISIBLE and total > TOP_VISIBLE:
        primary = build_table(repos[:TOP_VISIBLE])
        remaining = build_table(repos[TOP_VISIBLE:])
        extra_count = total - TOP_VISIBLE
        body = (
            f"Showing **{total}** original committed repositories *(sorted by latest push)*.\n\n"
            f"{primary}\n\n"
            f"<details>\n"
            f"<summary>View all {extra_count} remaining original repositories</summary>\n\n"
            f"{remaining}\n\n"
            f"</details>"
        )
    else:
        primary = build_table(repos)
        body = (
            f"Showing **{total}** original committed repositories *(sorted by latest push)*.\n\n"
            f"{primary}"
        )
    return f"<!-- REPOS:START -->\n{body}\n<!-- REPOS:END -->"


def main() -> None:
    repos = fetch_repos(USER)
    new_block = render_section(repos)

    with open(README_PATH, "r", encoding="utf-8") as f:
        content = f.read()

    pattern = r"<!-- REPOS:START -->.*?<!-- REPOS:END -->"
    if not re.search(pattern, content, flags=re.DOTALL):
        raise ValueError("REPOS markers not found in README.md")

    updated = re.sub(pattern, lambda _: new_block, content, flags=re.DOTALL)
    if updated != content:
        with open(README_PATH, "w", encoding="utf-8") as f:
            f.write(updated)
        print(f"Updated README.md with {len(repos)} original repositories.")
    else:
        print("README.md is already up to date.")


if __name__ == "__main__":
    main()
