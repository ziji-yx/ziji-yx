#!/usr/bin/env python3
"""Generate the neon GitHub stats card for the ziji-yx profile README.

Used by .github/workflows/stats.yml (daily) and can be run locally:

    GITHUB_TOKEN=... python scripts/generate_stats.py --username ziji-yx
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

SANS = "'Segoe UI', 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', 'Noto Sans SC', 'Helvetica Neue', Arial, sans-serif"
MONO = "'Cascadia Code', 'JetBrains Mono', 'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace"

LANG_COLORS = {
    "Python": "#5BA7E8",
    "JavaScript": "#F7DF1E",
    "Rust": "#E5A17B",
    "C": "#A8B3C7",
    "CSS": "#A78BFA",
    "HTML": "#F97316",
    "Dockerfile": "#38BDF8",
    "PowerShell": "#60A5FA",
    "Shell": "#4ADE80",
    "Makefile": "#86EFAC",
    "Batchfile": "#BEF264",
    "TypeScript": "#3178C6",
    "Vue": "#41B883",
    "Go": "#00ADD8",
    "Java": "#F89820",
    "C++": "#F34B7D",
}
OTHER_COLOR = "#7C5CFF"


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
) -> str:
    public_repos = int(profile.get("public_repos") or 0)
    followers = int(profile.get("followers") or 0)
    total_stars = sum(int(repo.get("stargazers_count") or 0) for repo in original_repos)

    stats = [
        ("公开仓库", "REPOSITORIES", public_repos),
        ("原创项目", "ORIGINAL PROJECTS", len(original_repos)),
        ("累计 Star", "TOTAL STARS", total_stars),
        ("关注者", "FOLLOWERS", followers),
    ]

    tiles = []
    for i, (label_cn, label_en, value) in enumerate(stats):
        col = i % 2
        row = i // 2
        x = 44 + col * 252
        y = 132 + row * 100
        tiles.append(f'''
    <g>
      <rect x="{x}" y="{y}" width="236" height="84" rx="18" fill="#101636" stroke="#FFFFFF" stroke-opacity=".07"/>
      <text x="{x + 18}" y="{y + 27}" font-family="{SANS}" font-size="12.5" letter-spacing="1" fill="#8A95BC">{escape(label_cn)} <tspan font-family="{MONO}" font-size="10" letter-spacing="1.3" fill="#5F6B90">/ {escape(label_en)}</tspan></text>
      <text x="{x + 18}" y="{y + 67}" font-family="{SANS}" font-size="32" font-weight="800" fill="#F2F6FF">{value:,}</text>
      <text x="{x + 218}" y="{y + 44}" text-anchor="end" font-family="{SANS}" font-size="34" font-weight="800" fill="#8B9BFF" opacity=".08">{i + 1:02d}</text>
    </g>''')
    tiles_svg = "".join(tiles)

    radius = 60
    circumference = 2 * 3.141592653589793 * radius
    cx, cy = 688, 242
    segments = []
    offset = 0.0
    for name, _size, fraction in slices:
        color = LANG_COLORS.get(name, OTHER_COLOR)
        seg_len = max(fraction * circumference - 3.0, 0.5)
        gap_len = max(circumference - seg_len, 0.0)
        dash_offset = -offset * circumference
        segments.append(
            f'<circle cx="{cx}" cy="{cy}" r="{radius}" fill="none" stroke="{color}" stroke-width="22" '
            f'stroke-linecap="butt" stroke-dasharray="0 {circumference:.2f}" stroke-dashoffset="{dash_offset:.2f}" '
            f'transform="rotate(-90 {cx} {cy})">'
            f'<animate attributeName="stroke-dasharray" from="0 {circumference:.2f}" '
            f'to="{seg_len:.2f} {gap_len:.2f}" dur="1.1s" fill="freeze"/></circle>'
        )
        offset += fraction
    segments_svg = "\n    ".join(segments)

    legend = []
    for i, (name, _size, fraction) in enumerate(slices):
        color = LANG_COLORS.get(name, OTHER_COLOR)
        y = 180 + i * 27
        legend.append(
            f'<circle cx="798" cy="{y - 4}" r="4" fill="{color}"/>'
            f'<text x="812" y="{y}" font-family="{SANS}" font-size="14" fill="#DCE5FF">{escape(name)}</text>'
            f'<text x="1128" y="{y}" text-anchor="end" font-family="{MONO}" font-size="12" fill="#AEB9DB">{fraction * 100:.1f}%</text>'
        )
    legend_svg = "\n    ".join(legend)

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="360" viewBox="0 0 1200 360" role="img" aria-label="GitHub 数据：仓库、Star、关注者与语言分布">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#070A18"/>
      <stop offset="1" stop-color="#0C0A24"/>
    </linearGradient>
    <linearGradient id="edge" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#7C5CFF" stop-opacity=".75"/>
      <stop offset=".5" stop-color="#22D3EE" stop-opacity=".3"/>
      <stop offset="1" stop-color="#F472B6" stop-opacity=".45"/>
    </linearGradient>
    <linearGradient id="beam" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0" stop-color="#22D3EE" stop-opacity="0"/>
      <stop offset=".5" stop-color="#7DD3FC" stop-opacity=".9"/>
      <stop offset="1" stop-color="#22D3EE" stop-opacity="0"/>
    </linearGradient>
    <radialGradient id="glow" cx="50%" cy="50%" r="50%">
      <stop offset="0" stop-color="#7C5CFF" stop-opacity=".35"/>
      <stop offset="1" stop-color="#7C5CFF" stop-opacity="0"/>
    </radialGradient>
    <clipPath id="round"><rect width="1200" height="360" rx="28"/></clipPath>
    <filter id="blur50" x="-40%" y="-60%" width="180%" height="220%">
      <feGaussianBlur stdDeviation="50"/>
    </filter>
  </defs>

  <rect width="1200" height="360" rx="28" fill="url(#bg)"/>
  <g clip-path="url(#round)">
    <g filter="url(#blur50)">
      <circle cx="130" cy="20" r="200" fill="url(#glow)"/>
      <circle cx="1090" cy="330" r="220" fill="#22D3EE" opacity=".10"/>
    </g>
    <rect x="-180" y="0" width="180" height="2" fill="url(#beam)">
      <animate attributeName="x" values="-180; 1300; 1300" keyTimes="0; 0.6; 1" dur="7s" repeatCount="indefinite"/>
    </rect>

    <text x="44" y="50" font-family="{MONO}" font-size="11" letter-spacing="2.4" fill="#7C88B0">OPEN SOURCE METRICS</text>
    <text x="44" y="86" font-family="{SANS}" font-size="27" font-weight="700" fill="#F2F6FF">开源足迹</text>
    <text x="166" y="86" font-family="{SANS}" font-size="13" fill="#7C88B0">/ 自动同步 · 更新于 {escape(date_label)}</text>

    <g>
      <rect x="926" y="38" width="230" height="32" rx="16" fill="#0C1026" fill-opacity=".7" stroke="#FFFFFF" stroke-opacity=".12"/>
      <circle cx="948" cy="54" r="4" fill="#34D399"/>
      <circle cx="948" cy="54" r="4" fill="none" stroke="#34D399" opacity=".6">
        <animate attributeName="r" values="4; 9" dur="2.2s" repeatCount="indefinite"/>
        <animate attributeName="opacity" values=".6; 0" dur="2.2s" repeatCount="indefinite"/>
      </circle>
      <text x="962" y="58" font-family="{MONO}" font-size="10.5" letter-spacing="1.8" fill="#C7D2FE">LIVE · AUTO-UPDATED</text>
    </g>

    <line x1="44" y1="108" x2="1156" y2="108" stroke="#FFFFFF" stroke-opacity=".08"/>

    {tiles_svg}

    <rect x="566" y="132" width="590" height="184" rx="20" fill="#0E1329" stroke="#FFFFFF" stroke-opacity=".07"/>
    <text x="590" y="158" font-family="{MONO}" font-size="11" letter-spacing="2.2" fill="#7C88B0">TOP LANGUAGES</text>

    <circle cx="{cx}" cy="{cy}" r="{radius}" fill="none" stroke="#1B2447" stroke-width="22"/>
    {segments_svg}
    <text x="{cx}" y="{cy + 1}" text-anchor="middle" font-family="{SANS}" font-size="30" font-weight="800" fill="#F2F6FF">{total_languages}</text>
    <text x="{cx}" y="{cy + 22}" text-anchor="middle" font-family="{MONO}" font-size="9" letter-spacing="2" fill="#7C88B0">LANGUAGES</text>

    {legend_svg}

    <rect x="1" y="1" width="1198" height="358" rx="27" fill="none" stroke="url(#edge)" stroke-width="2" opacity=".8"/>
  </g>
</svg>'''


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate the GitHub profile stats SVG")
    parser.add_argument("--username", default=os.environ.get("GITHUB_USERNAME", "ziji-yx"))
    parser.add_argument(
        "--output",
        default=str(Path(__file__).resolve().parent.parent / "assets" / "stats.svg"),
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
    except Exception as exc:  # keep the previous SVG intact on failure
        print(f"Failed to generate stats: {exc}", file=sys.stderr)
        return 1

    date_label = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")
    svg = build_svg(profile, repos, slices, len(languages), date_label)

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = output.with_suffix(output.suffix + ".tmp")
    temp.write_text(svg.strip() + "\n", encoding="utf-8")
    temp.replace(output)
    print(
        f"Wrote {output} (repos={len(repos)}, "
        f"stars={sum(int(r.get('stargazers_count') or 0) for r in repos)}, "
        f"languages={len(languages)}, date={date_label})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
