import json
import os
import re
import urllib.request
from datetime import datetime, timezone

USER = os.getenv("GITHUB_REPOSITORY_OWNER", "KaiserGrid")
TOKEN = os.getenv("GITHUB_TOKEN", "")
README_PATH = "README.md"
TELEMETRY_DARK_PATH = "assets/telemetry-dark.svg"
TELEMETRY_LIGHT_PATH = "assets/telemetry-light.svg"
TOP_VISIBLE = 10  # Set to None to show all repos in one uncollapsed table

# Exclude bundled/vendored runtimes from authored-language telemetry mix
VENDORED_EXCLUDES = {"portable-python-3.9.13"}

SANS = "-apple-system, BlinkMacSystemFont, 'SF Pro Display', 'Segoe UI', Inter, Helvetica, Arial, sans-serif"
MONO = "'JetBrains Mono', 'SF Mono', 'Fira Code', ui-monospace, 'Cascadia Mono', Consolas, monospace"

THEMES = {
    "dark": {
        "bg0": "#070A10", "bg1": "#0C1220", "card": "#0D1320", "card2": "#11192A",
        "border": "#223047", "spec_top": "rgba(255,255,255,0.22)", "spec_bot": "rgba(255,255,255,0.03)",
        "grid_maj": "#1A2538", "text": "#F4F7FB", "text2": "#9BA8BC", "muted": "#5E6E85",
        "blue": "#0A84FF", "green": "#30D158", "amber": "#F59E0B", "violet": "#8B5CF6",
        "coral": "#F97316", "wire": "#1F304A",
    },
    "light": {
        "bg0": "#F3F7FC", "bg1": "#E6EEF8", "card": "#FFFFFF", "card2": "#F6F9FD",
        "border": "#CBD5E1", "spec_top": "rgba(255,255,255,0.95)", "spec_bot": "rgba(15,23,42,0.04)",
        "grid_maj": "#D5DFEC", "text": "#0F172A", "text2": "#475569", "muted": "#64748B",
        "blue": "#0066CC", "green": "#15803D", "amber": "#B45309", "violet": "#6D28D9",
        "coral": "#C2410C", "wire": "#C5D4E6",
    },
}


def esc(value: object) -> str:
    return (
        str(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def api_get_json(url: str):
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{USER}-readme-updater",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_repos(username: str) -> list[dict]:
    repos: list[dict] = []
    page = 1
    while True:
        url = f"https://api.github.com/users/{username}/repos?per_page=100&sort=pushed&page={page}"
        batch = api_get_json(url)
        if not batch:
            break
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1

    original = [
        r for r in repos
        if not r.get("fork")
        and not r.get("disabled")
        and r["name"].lower() != username.lower()
        and (r.get("size", 0) > 0 or r.get("pushed_at") != r.get("created_at"))
    ]
    original.sort(key=lambda r: r.get("pushed_at", ""), reverse=True)
    return original


def fetch_language_totals(username: str, repos: list[dict]) -> dict[str, int]:
    totals: dict[str, int] = {}
    for r in repos:
        if r["name"].lower() in VENDORED_EXCLUDES:
            continue
        try:
            langs = api_get_json(f"https://api.github.com/repos/{username}/{r['name']}/languages")
            for k, v in langs.items():
                totals[k] = totals.get(k, 0) + int(v)
        except Exception:
            fallback = r.get("language")
            if fallback:
                totals[fallback] = totals.get(fallback, 0) + 1
    return totals


def render_telemetry_svg(mode: str, repos: list[dict], lang_bytes: dict[str, int], synced_utc: str) -> str:
    c = THEMES[mode]
    total_orig = len(repos)
    total_stars = sum(r.get("stargazers_count", 0) for r in repos)
    now_dt = datetime.fromisoformat(synced_utc.replace("Z", "+00:00"))
    active_90d = 0
    for r in repos:
        try:
            pdt = datetime.fromisoformat(r["pushed_at"].replace("Z", "+00:00"))
            if (now_dt - pdt).days <= 90:
                active_90d += 1
        except Exception:
            pass

    lang_colors = {
        "Kotlin": c["violet"],
        "Python": c["blue"],
        "JavaScript": c["amber"],
        "HTML": c["coral"],
        "CSS": c["green"],
    }
    total_b = sum(lang_bytes.values()) or 1
    sorted_langs = sorted(lang_bytes.items(), key=lambda kv: kv[1], reverse=True)
    top_langs = sorted_langs[:3]
    other_b = sum(v for _, v in sorted_langs[3:])
    if other_b > 0:
        top_langs.append(("Other", other_b))

    bar_x, bar_w, bar_y, bar_h = 36, 388, 174, 12
    segs, legends = [], []
    cur, lx = bar_x, bar_x
    for idx, (lname, b) in enumerate(top_langs):
        pct = b / total_b * 100
        sw = max(4, bar_w * (b / total_b)) if idx < len(top_langs) - 1 else (bar_x + bar_w - cur)
        col = lang_colors.get(lname, c["green"])
        segs.append(f'<rect x="{cur:.1f}" y="{bar_y}" width="{max(2, sw):.1f}" height="{bar_h}" fill="{col}"/>')
        label = f"{lname} {pct:.1f}%"
        legends.append(
            f'<circle cx="{lx+4}" cy="204" r="3.4" fill="{col}"/>'
            f'<text x="{lx+12}" y="207.4" font-family="{MONO}" font-size="8.4" fill="{c["text2"]}">{esc(label)}</text>'
        )
        cur += sw
        lx += int(14 + len(label) * 5.3 + 12)

    rows = []
    for i, r in enumerate(repos[:5]):
        ry = 76 + i * 31
        is_latest = i == 0
        dot_col = c["green"] if is_latest else c["blue"]
        date_str = (r.get("pushed_at") or "")[:10]
        rname = r["name"][:21] + "…" if len(r["name"]) > 22 else r["name"]
        rlang = r.get("language") or "Source"
        stars = r.get("stargazers_count", 0)
        star_txt = f"★ {stars}" if stars > 0 else "—"
        rows.append(
            f'<circle cx="484" cy="{ry}" r="{"4.2" if is_latest else "3"}" fill="{dot_col}"/>'
            f'<text x="500" y="{ry+3.6}" font-family="{MONO}" font-size="10.2" font-weight="{"700" if is_latest else "500"}" fill="{c["text"]}">{esc(rname)}</text>'
            f'<text x="720" y="{ry+3.6}" font-family="{MONO}" font-size="9.2" fill="{c["muted"]}" text-anchor="middle">{esc(rlang)}</text>'
            f'<text x="778" y="{ry+3.6}" font-family="{MONO}" font-size="9.2" fill="{c["amber"] if stars>0 else c["muted"]}" text-anchor="middle">{esc(star_txt)}</text>'
            f'<text x="884" y="{ry+3.6}" font-family="{MONO}" font-size="9.2" fill="{c["text2"]}" text-anchor="end">{esc(date_str)}</text>'
        )

    sync_label = synced_utc[:16].replace("T", " ") + " UTC"
    dot_x = 884 - int(len(f"SYNCED {sync_label}") * 6.0) - 10
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="920" height="248" viewBox="0 0 920 248" role="img" aria-label="Live GitHub Telemetry &amp; Recent Flight Log">
  <defs>
    <linearGradient id="tbg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{c["bg0"]}"/>
      <stop offset="100%" stop-color="{c["bg1"]}"/>
    </linearGradient>
    <linearGradient id="tspec" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{c["spec_top"]}"/>
      <stop offset="100%" stop-color="{c["spec_bot"]}"/>
    </linearGradient>
    <clipPath id="barClip"><rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="6"/></clipPath>
    <clipPath id="tclip"><rect x="8" y="8" width="904" height="232" rx="16"/></clipPath>
  </defs>
  <g clip-path="url(#tclip)">
    <rect x="8" y="8" width="904" height="232" rx="16" fill="url(#tbg)"/>
    <text x="36" y="38" font-family="{MONO}" font-size="9.5" font-weight="700" fill="{c["blue"]}" letter-spacing="1.8">03 / LIVE TELEMETRY</text>
    <circle cx="{dot_x}" cy="34.5" r="3.4" fill="{c["green"]}">
      <animate attributeName="opacity" values="1;0.3;1" dur="2.4s" repeatCount="indefinite"/>
    </circle>
    <text x="884" y="38" font-family="{MONO}" font-size="9" fill="{c["muted"]}" text-anchor="end" letter-spacing="0.9">SYNCED {esc(sync_label)}</text>
    <line x1="36" y1="48" x2="884" y2="48" stroke="{c["grid_maj"]}" stroke-width="0.9"/>
    <line x1="452" y1="62" x2="452" y2="214" stroke="{c["grid_maj"]}" stroke-width="1"/>
    <g>
      <rect x="36" y="64" width="120" height="72" rx="11" fill="{c["card"]}" stroke="{c["border"]}" stroke-width="1"/>
      <text x="50" y="84" font-family="{MONO}" font-size="8.2" fill="{c["muted"]}" letter-spacing="1">ORIG. REPOS</text>
      <text x="50" y="121" font-family="{SANS}" font-size="30" font-weight="800" fill="{c["text"]}">{total_orig}</text>
      <rect x="170" y="64" width="120" height="72" rx="11" fill="{c["card"]}" stroke="{c["border"]}" stroke-width="1"/>
      <text x="184" y="84" font-family="{MONO}" font-size="8.2" fill="{c["muted"]}" letter-spacing="1">PUBLIC STARS</text>
      <text x="184" y="121" font-family="{SANS}" font-size="30" font-weight="800" fill="{c["amber"]}">{total_stars}</text>
      <rect x="304" y="64" width="120" height="72" rx="11" fill="{c["card"]}" stroke="{c["border"]}" stroke-width="1"/>
      <text x="318" y="84" font-family="{MONO}" font-size="8.2" fill="{c["muted"]}" letter-spacing="1">ACTIVE (90D)</text>
      <text x="318" y="121" font-family="{SANS}" font-size="30" font-weight="800" fill="{c["green"]}">{active_90d}</text>
    </g>
    <text x="36" y="164" font-family="{MONO}" font-size="8.6" font-weight="700" fill="{c["text2"]}" letter-spacing="1.2">AUTHORED CODE MIX</text>
    <text x="424" y="164" font-family="{MONO}" font-size="7.8" fill="{c["muted"]}" text-anchor="end">EXCL. VENDORED RUNTIME</text>
    <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="6" fill="{c["card2"]}"/>
    <g clip-path="url(#barClip)">{"".join(segs)}</g>
    {"".join(legends)}
    <text x="480" y="61" font-family="{MONO}" font-size="8.6" font-weight="700" fill="{c["text2"]}" letter-spacing="1.2">RECENT FLIGHT LOG</text>
    <text x="884" y="61" font-family="{MONO}" font-size="8" fill="{c["muted"]}" text-anchor="end">PUSHED (UTC)</text>
    <line x1="484" y1="76" x2="484" y2="200" stroke="{c["wire"]}" stroke-width="1.4"/>
    {"".join(rows)}
    <text x="460" y="231" font-family="{MONO}" font-size="7.8" fill="{c["muted"]}" text-anchor="middle" letter-spacing="1.1">GENERATED NATIVELY BY GITHUB ACTIONS  ·  ZERO THIRD-PARTY STATS WIDGETS  ·  AUTO-REFRESH EVERY 6H</text>
  </g>
  <rect x="8.5" y="8.5" width="903" height="231" rx="16" fill="none" stroke="url(#tspec)" stroke-width="1.1"/>
</svg>"""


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


def build_table(repos: list[dict]) -> str:
    lines = [
        "| Repository | Summary | Stack |",
        "| :--- | :--- | :--- |",
    ]
    for r in repos:
        name = f"[**{r['name']}**]({r['html_url']})"
        summary = clean_md_cell(r.get("description") or "")
        stack = format_stack(r)
        lines.append(f"| {name} | {summary} | {stack} |")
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
    lang_bytes = fetch_language_totals(USER, repos)
    synced_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    os.makedirs("assets", exist_ok=True)
    for mode, path in (("dark", TELEMETRY_DARK_PATH), ("light", TELEMETRY_LIGHT_PATH)):
        svg = render_telemetry_svg(mode, repos, lang_bytes, synced_utc)
        with open(path, "w", encoding="utf-8") as f:
            f.write(svg)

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
        print(f"Updated README.md and telemetry SVGs with {len(repos)} original repositories.")
    else:
        print(f"Telemetry SVGs refreshed ({len(repos)} repos); README.md table unchanged.")


if __name__ == "__main__":
    main()
