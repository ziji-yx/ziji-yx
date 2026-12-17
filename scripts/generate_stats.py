#!/usr/bin/env python3
"""Generate theme-aware GitHub stats cards for the ziji-yx profile README.

Used by .github/workflows/stats.yml (daily) and can be run locally:

    GITHUB_TOKEN=... python scripts/generate_stats.py --username ziji-yx

Outputs stats-light.svg and stats-dark.svg next to this repository's assets/.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from xml.sax.saxutils import escape

API = "https://api.github.com"

SERIF = "'Source Serif 4', 'Noto Serif', Georgia, 'Times New Roman', serif"
SANS = "'Segoe UI', 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', 'Noto Sans SC', 'Helvetica Neue', Arial, sans-serif"
MONO = "'Cascadia Code', 'JetBrains Mono', 'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace"

THEMES = {
    "light": {
        "bg": "#F5F1E8",
        "ink": "#211F1B",
        "soft": "#5C574E",
        "muted": "#81796D",
        "rule": "#D8D0C1",
        "border": "#D8D0C1",
        "accent": "#B24A2C",
        "languages": {
            "Python": "#607F91",
            "JavaScript": "#B28A45",
            "Rust": "#A96345",
            "C": "#7F8378",
            "Other": "#B8AD9A",
        },
    },
    "dark": {
        "bg": "#1A1814",
        "ink": "#F0EBE0",
        "soft": "#B9B1A2",
        "muted": "#8A8274",
        "rule": "#38332B",
        "border": "#38332B",
        "accent": "#D47A56",
        "languages": {
            "Python": "#8FB0C2",
            "JavaScript": "#D2AF6C",
            "Rust": "#C98765",
            "C": "#A7AA9D",
            "Other": "#7C7467",
        },
    },
}


def api_get(url: str, token: str | None) -> object:
    headers = {
        "User-Agent": "ziji-yx-profile-readme",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code in (403, 429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(2 * (attempt + 1))
                continue
            raise
        except (urllib.error.URLError, TimeoutError) as exc:
            last_error = exc
            if attempt < 2:
                time.sleep(2 * (attempt + 1))
                continue
            raise
    raise RuntimeError(f"GitHub API request failed: {last_error}")


def fetch_repositories(username: str, token: str | None) -> list[dict]:
    repos: list[dict] = []
    page = 1
    while True:
        url = f"{API}/users/{username}/repos?per_page=100&type=owner&sort=updated&page={page}"
        batch = api_get(url, token)
        if not isinstance(batch, list):
            raise RuntimeError("Unexpected repositories response")
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return [
        repo
        for repo in repos
        if not repo.get("fork")
        and not repo.get("private")
        and repo.get("name", "").lower() != username.lower()
    ]


def collect_languages(repos: list[dict], token: str | None) -> dict[str, int]:
    totals: dict[str, int] = {}
    for repo in repos:
        data = api_get(f"{API}/repos/{repo['full_name']}/languages", token)
        if not isinstance(data, dict):
            continue
        for language, size in data.items():
            totals[language] = totals.get(language, 0) + int(size)
    return totals


def language_slices(totals: dict[str, int], limit: int = 4) -> list[tuple[str, int, float]]:
    grand_total = sum(totals.values()) or 1
    ordered = sorted(totals.items(), key=lambda item: item[1], reverse=True)
    top = ordered[:limit]
    other_size = sum(size for _, size in ordered[limit:])
    slices = [(name, size, size / grand_total) for name, size in top]
    if other_size > 0:
        slices.append(("Other", other_size, other_size / grand_total))
    return slices


def build_svg(
    profile: dict,
    original_repos: list[dict],
    slices: list[tuple[str, int, float]],
    total_languages: int,
    date_label: str,
    theme: str,
) -> str:
    p = THEMES[theme]
    public_repos = int(profile.get("public_repos") or 0)
    followers = int(profile.get("followers") or 0)
    total_stars = sum(int(repo.get("stargazers_count") or 0) for repo in original_repos)

    stats = [
        ("公开仓库", public_repos),
        ("原创项目", len(original_repos)),
        ("累计 Star", total_stars),
        ("关注者", followers),
    ]
    columns = [44, 264, 484, 704]

    metrics = []
    for i, ((label, value), x) in enumerate(zip(stats, columns)):
        if i:
            metrics.append(
                f'<line x1="{x - 20}" y1="86" x2="{x - 20}" y2="158" stroke="{p["rule"]}" stroke-width="1"/>'
            )
        metrics.append(
            f'<text x="{x}" y="103" font-family="{SANS}" font-size="14.5" fill="{p["soft"]}">{escape(label)}</text>'
            f'<text x="{x}" y="151" font-family="{SERIF}" font-size="42" font-weight="700" fill="{p["ink"]}">{value:,}</text>'
        )
    metrics_svg = "\n    ".join(metrics)

    # Stacked language bar (top 4 + Other), animated on load.
    bar_x, bar_y, bar_w, bar_h = 44, 218, 872, 12
    segments = []
    cursor = 0.0
    for name, _size, fraction in slices:
        color = p["languages"].get(name, p["languages"]["Other"])
        width = max(fraction * bar_w, 1.0)
        segments.append(
            f'<rect x="{bar_x + cursor:.2f}" y="{bar_y}" width="{width:.2f}" height="{bar_h}" fill="{color}"/>'
        )
        cursor += width
    segments_svg = "\n      ".join(segments)

    legend = []
    slot = bar_w / max(len(slices), 1)
    for i, (name, _size, fraction) in enumerate(slices):
        color = p["languages"].get(name, p["languages"]["Other"])
        x = bar_x + i * slot
        legend.append(
            f'<circle cx="{x:.2f}" cy="256" r="4.5" fill="{color}"/>'
            f'<text x="{x + 13:.2f}" y="261" font-family="{SANS}" font-size="14" fill="{p["ink"]}">{escape(name)}</text>'
            f'<text x="{x + slot - 12:.2f}" y="261" text-anchor="end" font-family="{MONO}" font-size="13" fill="{p["muted"]}">{fraction * 100:.1f}%</text>'
        )
    legend_svg = "\n    ".join(legend)

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="960" height="288" viewBox="0 0 960 288" role="img" aria-label="GitHub 数据：公开仓库、原创项目、Star、关注者和主要语言">
  <defs>
    <clipPath id="barClip">
      <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="6">
        <animate attributeName="width" from="0" to="{bar_w}" dur="0.95s" fill="freeze"/>
      </rect>
    </clipPath>
  </defs>

  <rect x=".5" y=".5" width="959" height="287" rx="18" fill="{p['bg']}" stroke="{p['border']}"/>

  <rect x="44" y="40" width="7" height="7" fill="{p['accent']}"/>
  <text x="61" y="49" font-family="{SANS}" font-size="13.5" letter-spacing="1.5" fill="{p['muted']}">GitHub 数据</text>
  <text x="916" y="49" text-anchor="end" font-family="{MONO}" font-size="13" fill="{p['muted']}">更新于 {escape(date_label)}</text>
  <line x1="44" y1="68" x2="916" y2="68" stroke="{p['rule']}" stroke-width="1"/>

  <g>
    {metrics_svg}
  </g>
  <line x1="44" y1="176" x2="916" y2="176" stroke="{p['rule']}" stroke-width="1"/>

  <text x="44" y="207" font-family="{SANS}" font-size="14.5" fill="{p['soft']}">主要语言</text>
  <text x="916" y="207" text-anchor="end" font-family="{MONO}" font-size="13" fill="{p['muted']}">共 {total_languages} 种</text>

  <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="6" fill="{p['rule']}" opacity=".45"/>
  <g clip-path="url(#barClip)">
      {segments_svg}
  </g>

  <g>
    {legend_svg}
  </g>
</svg>'''


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate GitHub profile stats SVGs")
    parser.add_argument("--username", default=os.environ.get("GITHUB_USERNAME", "ziji-yx"))
    parser.add_argument(
        "--out-dir",
        default=str(Path(__file__).resolve().parent.parent / "assets"),
    )
    args = parser.parse_args()

    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    username = args.username

    try:
        profile = api_get(f"{API}/users/{username}", token)
        if not isinstance(profile, dict):
            raise RuntimeError("Unexpected profile response")
        repos = fetch_repositories(username, token)
        languages = collect_languages(repos, token)
        slices = language_slices(languages)
    except Exception as exc:  # keep the previous SVGs intact on failure
        print(f"Failed to generate stats: {exc}", file=sys.stderr)
        return 1

    date_label = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for theme in ("light", "dark"):
        svg = build_svg(profile, repos, slices, len(languages), date_label, theme)
        output = out_dir / f"stats-{theme}.svg"
        temp = output.with_suffix(output.suffix + ".tmp")
        temp.write_text(svg.strip() + "\n", encoding="utf-8")
        temp.replace(output)
        print(f"Wrote {output}")
    print(
        f"repos={len(repos)}, stars={sum(int(r.get('stargazers_count') or 0) for r in repos)}, "
        f"languages={len(languages)}, date={date_label}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
