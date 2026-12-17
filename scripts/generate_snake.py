#!/usr/bin/env python3
"""Generate contribution snake SVGs with month labels and a growing snake body.

Light and dark versions are written to assets/snake-{light,dark}.svg and are
updated by .github/workflows/snake.yml using the GitHub Actions token.

The snake starts with BASE_LENGTH segments. Every contribution cell is food:
when the head reaches it the cell disappears and the snake gains one segment.

Local usage:
    GITHUB_TOKEN=... python scripts/generate_snake.py --username ziji-yx
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.github.com/graphql"
DURATION_MS = 28000
BASE_LENGTH = 4
LEAD_IN = 8
LEAD_OUT = 8
CELL = 16
DOT = 12
GRID_X = 16
GRID_Y = 38
GRID_H = 7 * CELL
VIEW_H = 198
FONT_STACK = "'Segoe UI', 'PingFang SC', 'Microsoft YaHei', 'Noto Sans SC', sans-serif"

THEMES = {
    "light": {
        "snake": "#7C5CFF",
        "c0": "#EEE9FF",
        "c1": "#CFC7FF",
        "c2": "#A695FF",
        "c3": "#7C5CFF",
        "c4": "#22D3EE",
        "border": "#1B1F2314",
        "label": "#5D5A76",
        "legend": "#8B87A3",
    },
    "dark": {
        "snake": "#F472B6",
        "c0": "#151A35",
        "c1": "#1F2A58",
        "c2": "#3446A6",
        "c3": "#6D5EFC",
        "c4": "#22D3EE",
        "border": "#FFFFFF14",
        "label": "#9994B7",
        "legend": "#7D7998",
    },
}


def fetch_weeks(username: str, token: str) -> list[list[dict]]:
    query = """
    query ($login: String!) {
      user(login: $login) {
        contributionsCollection {
          contributionCalendar {
            weeks {
              contributionDays {
                contributionCount
                contributionLevel
                weekday
                date
              }
            }
          }
        }
      }
    }
    """
    payload = json.dumps({"query": query, "variables": {"login": username}}).encode("utf-8")
    headers = {
        "Authorization": f"bearer {token}",
        "Content-Type": "application/json",
        "User-Agent": "ziji-yx-profile-snake",
    }
    last_error: Exception | None = None
    for attempt in range(3):
        request = urllib.request.Request(API, data=payload, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                data = json.loads(response.read().decode("utf-8"))
            if data.get("errors"):
                raise RuntimeError(data["errors"][0].get("message", "GraphQL error"))
            weeks = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
            return [week["contributionDays"] for week in weeks]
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
    raise RuntimeError(f"GitHub GraphQL request failed: {last_error}")


def level_number(value: str) -> int:
    return {
        "FOURTH_QUARTILE": 4,
        "THIRD_QUARTILE": 3,
        "SECOND_QUARTILE": 2,
        "FIRST_QUARTILE": 1,
    }.get(value, 0)


def fmt_num(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def snake_sizes(length: int) -> list[float]:
    if length <= 1:
        return [14.0]
    sizes = []
    for i in range(length):
        t = i / (length - 1)
        sizes.append(round(14.0 - 5.8 * (t ** 0.85), 1))
    return sizes


def cell_center(col: int, row: int) -> tuple[int, int]:
    return GRID_X + col * CELL + DOT // 2, GRID_Y + row * CELL + DOT // 2


def serpentine_order(cols: int, rows: int) -> list[tuple[int, int]]:
    order: list[tuple[int, int]] = []
    for col in range(cols):
        rows_iter = range(rows) if col % 2 == 0 else range(rows - 1, -1, -1)
        for row in rows_iter:
            order.append((col, row))
    return order


def random_hamiltonian_order(
    cols: int, rows: int, seed: str
) -> list[tuple[int, int]]:
    """Build a randomized Hamiltonian path through the contribution grid.

    The path is generated with random backbite moves starting from the regular
    serpentine path.  A deterministic seed (derived from the calendar data in
    build_svg) keeps the generated SVG stable between upstream workflow runs.
    """
    order = serpentine_order(cols, rows)
    rng = random.Random(seed)
    neighbors = {
        cell: {
            (col + dc, row + dr)
            for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1))
            for col, row in (cell,)
            if 0 <= col + dc < cols and 0 <= row + dr < rows
        }
        for cell in order
    }

    def backbite(path: list[tuple[int, int]]) -> list[tuple[int, int]]:
        end = path[-1]
        candidates = [
            index
            for index in range(len(path) - 2)
            if path[index] in neighbors[end]
        ]
        if not candidates:
            return path
        index = rng.choice(candidates)
        return path[: index + 1] + [end] + path[index + 1 : -1][::-1]

    for _ in range(max(20000, len(order) * 80)):
        if rng.random() < 0.5:
            order.reverse()
        order = backbite(order)

    # Keep an endpoint on the left edge so the snake can enter from outside
    # the grid.  Usually this takes only a few extra moves.
    for _ in range(120000):
        if order[0][0] == 0:
            return order
        if order[-1][0] == 0:
            order.reverse()
            return order
        if rng.random() < 0.5:
            order.reverse()
        order = backbite(order)

    return serpentine_order(cols, rows)


def build_svg(weeks: list[list[dict]], theme_name: str) -> str:
    theme = THEMES[theme_name]
    cols = len(weeks)
    view_w = GRID_X + cols * CELL + GRID_X
    right = view_w - GRID_X
    grid: dict[tuple[int, int], dict] = {}
    labels: list[tuple[int, int]] = []

    for col, week in enumerate(weeks):
        rowmap: dict[int, dict] = {}
        for day in week:
            weekday = int(day["weekday"])
            rowmap[weekday] = day
            if day["date"][8:10] == "01":
                labels.append((col, int(day["date"][5:7])))
        for row in range(7):
            grid[(col, row)] = rowmap.get(row, {})

    # The 53-week window almost always contains 12 month starts (the partial
    # months at both ends do not add one). Keep the most recent 12 markers.
    labels = labels[-12:]

    food_cells = [
        (col, row)
        for col in range(cols)
        for row in range(7)
        if level_number(grid[(col, row)].get("contributionLevel", "NONE")) > 0
    ]
    food_count = len(food_cells)
    snake_length = BASE_LENGTH + food_count
    # Let every segment leave the grid before a loop restarts, so an extra
    # segment can never pop in or out while still visible inside the grid.
    lead_out = max(LEAD_OUT, snake_length)

    seed = ";".join(
        f"{day.get('date', '')}:{day.get('contributionLevel', 'NONE')}"
        for week in weeks
        for day in week
    )
    order = random_hamiltonian_order(cols, 7, seed)

    first_x, first_y = cell_center(*order[0])
    path_points: list[tuple[int, int]] = []
    for k in range(LEAD_IN, 0, -1):
        path_points.append((first_x - k * CELL, first_y))
    visit_step: dict[tuple[int, int], int] = {}
    for col, row in order:
        visit_step[(col, row)] = len(path_points)
        path_points.append(cell_center(col, row))
    exit_row = order[-1][1]
    for col in range(order[-1][0] + 1, cols):
        path_points.append(cell_center(col, exit_row))
    exit_x, exit_y = cell_center(cols - 1, exit_row)
    for k in range(1, lead_out + 1):
        path_points.append((exit_x + k * CELL, exit_y))

    n_points = len(path_points)
    food_steps = sorted(visit_step[cell] for cell in food_cells)

    def is_midpoint(a: tuple[int, int], b: tuple[int, int], c: tuple[int, int]) -> bool:
        return (a[0] + c[0]) / 2 == b[0] and (a[1] + c[1]) / 2 == b[1]

    keyframes: list[tuple[float, tuple[int, int]]] = []
    for idx, point in enumerate(path_points):
        if idx == 0 or idx == n_points - 1 or not is_midpoint(
            path_points[idx - 1], point, path_points[idx + 1]
        ):
            keyframes.append((idx / (n_points - 1) * 100, point))

    snake_css = []
    snake_elements = []
    for i, size in enumerate(snake_sizes(snake_length)):
        delay = i * DURATION_MS / (n_points - 1)
        rect = (
            f'<rect class="s" x="{-size / 2:.2f}" y="{-size / 2:.2f}" '
            f'width="{size}" height="{size}" rx="{size * 0.3:.2f}" '
            f'ry="{size * 0.3:.2f}" style="animation-delay:{delay:.2f}ms"/>'
        )
        if i < BASE_LENGTH:
            snake_elements.append(rect)
        else:
            food_index = i - BASE_LENGTH
            reveal_pct = food_steps[food_index] / (n_points - 1) * 100
            before = max(0.0, reveal_pct - 0.05)
            after = min(100.0, reveal_pct + 0.05)
            hidden_selector = "0%" if before <= 0.01 else f"0%,{before:.2f}%"
            visible_selector = "100%" if after >= 99.99 else f"{after:.2f}%,100%"
            snake_css.append(
                f"@keyframes grow{food_index}{{{hidden_selector}{{opacity:0}}"
                f"{visible_selector}{{opacity:1}}}}"
            )
            snake_css.append(
                f".grow{food_index}{{opacity:0;animation:grow{food_index} "
                f"{DURATION_MS}ms linear infinite}}"
            )
            snake_elements.append(f'<g class="grow{food_index}">{rect}</g>')

    css = [
        f":root{{--cs:{theme['snake']};--c0:{theme['c0']};--c1:{theme['c1']};"
        f"--c2:{theme['c2']};--c3:{theme['c3']};--c4:{theme['c4']};"
        f"--cb:{theme['border']};--cl:{theme['label']};--ct:{theme['legend']}}}",
        f".c{{fill:var(--c0);stroke:var(--cb);stroke-width:1px;shape-rendering:geometricPrecision}}",
        f".month{{font-family:{FONT_STACK};font-size:11.5px;fill:var(--cl);letter-spacing:.6px}}",
        ".tick{stroke:var(--cl);stroke-opacity:.45;stroke-width:1}",
        f".legend{{font-family:{FONT_STACK};font-size:10.5px;fill:var(--ct);letter-spacing:.8px}}",
        ".sw{stroke:var(--cb);stroke-width:1px}",
        f".s{{fill:var(--cs);shape-rendering:geometricPrecision;animation:snakeRun {DURATION_MS}ms linear infinite both}}",
    ]
    snake_frames = "".join(
        f"{pct:.3f}%{{transform:translate({x}px,{y}px)}}" for pct, (x, y) in keyframes
    )
    css.append("@keyframes snakeRun{" + snake_frames + "}")
    css.extend(snake_css)

    cell_elements = []
    cell_anim_id = 0
    for col in range(cols):
        for row in range(7):
            day = grid.get((col, row), {})
            level = level_number(day.get("contributionLevel", "NONE"))
            x = GRID_X + col * CELL
            y = GRID_Y + row * CELL
            if level > 0:
                anim = f"k{cell_anim_id}"
                cell_anim_id += 1
                visit_pct = visit_step[(col, row)] / (n_points - 1) * 100
                before = max(0.0, visit_pct - 0.05)
                after = min(100.0, visit_pct + 0.05)
                pre_selector = "0%" if before <= 0.01 else f"0%,{before:.2f}%"
                post_selector = "100%" if after >= 99.99 else f"{after:.2f}%,100%"
                css.append(
                    f"@keyframes {anim}{{{pre_selector}{{fill:var(--c{level})}}"
                    f"{post_selector}{{fill:var(--c0)}}}}"
                )
                css.append(
                    f".c.{anim}{{fill:var(--c{level});animation:{anim} "
                    f"{DURATION_MS}ms linear infinite}}"
                )
                cell_elements.append(
                    f'<rect class="c {anim}" x="{x}" y="{y}" width="{DOT}" height="{DOT}" rx="2" ry="2"/>'
                )
            else:
                cell_elements.append(
                    f'<rect class="c" x="{x}" y="{y}" width="{DOT}" height="{DOT}" rx="2" ry="2"/>'
                )

    label_elements = []
    for col, month in labels:
        center_x = GRID_X + col * CELL + DOT // 2
        label_elements.append(
            f'<line class="tick" x1="{center_x}" y1="22" x2="{center_x}" y2="28"/>'
            f'<text class="month" x="{center_x}" y="17" text-anchor="middle" '
            f'fill="{theme["label"]}">{month}月</text>'
        )

    legend_boxes = []
    box_size = 9
    box_gap = 4
    boxes_w = 5 * box_size + 4 * box_gap
    boxes_x = right - 16 - 11 - boxes_w
    for i in range(5):
        x = boxes_x + i * (box_size + box_gap)
        legend_boxes.append(
            f'<rect class="sw" x="{x}" y="171" width="{box_size}" height="{box_size}" '
            f'rx="2" ry="2" fill="var(--c{i})"/>'
        )
    legend = (
        f'<text class="legend" x="{GRID_X}" y="182" fill="{theme["legend"]}">贡献强度</text>'
        f'<text class="legend" x="{boxes_x - 8}" y="182" text-anchor="end" '
        f'fill="{theme["legend"]}">少</text>'
        + "".join(legend_boxes)
        + f'<text class="legend" x="{boxes_x + boxes_w + 8}" y="182" '
        f'fill="{theme["legend"]}">多</text>'
    )

    return (
        f'<svg viewBox="0 0 {view_w} {VIEW_H}" width="{view_w}" height="{VIEW_H}" '
        'xmlns="http://www.w3.org/2000/svg" role="img" aria-label="GitHub 贡献热力图贪吃蛇动画，吃到贡献格后蛇身变长">'
        "<title>GitHub 贡献贪吃蛇</title>"
        "<desc>最近 12 个月的 GitHub 贡献热力图，上方标注月份；蛇吃到贡献格后，身体会一节一节变长。</desc>"
        "<style>" + "".join(css) + "</style>"
        + "".join(label_elements)
        + "".join(cell_elements)
        + legend
        + "".join(snake_elements)
        + "</svg>"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate contribution snake SVGs")
    parser.add_argument("--username", default=os.environ.get("GITHUB_USERNAME", "ziji-yx"))
    parser.add_argument(
        "--out-dir",
        default=str(Path(__file__).resolve().parent.parent / "assets"),
    )
    args = parser.parse_args()

    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        print("Set GITHUB_TOKEN or GH_TOKEN first.", file=sys.stderr)
        return 1

    try:
        weeks = fetch_weeks(args.username, token)
    except Exception as exc:
        print(f"Failed to fetch contributions: {exc}", file=sys.stderr)
        return 1

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for theme_name in ("light", "dark"):
        svg = build_svg(weeks, theme_name)
        target = out_dir / f"snake-{theme_name}.svg"
        temp = target.with_suffix(target.suffix + ".tmp")
        temp.write_text(svg, encoding="utf-8")
        temp.replace(target)
        print(f"Wrote {target} ({len(svg)} bytes)")

    food_count = sum(
        1
        for week in weeks
        for day in week
        if level_number(day.get("contributionLevel", "NONE")) > 0
    )
    print(
        f"weeks={len(weeks)}, cells={sum(len(w) for w in weeks)}, food={food_count}, "
        f"snake={BASE_LENGTH}+{food_count}={BASE_LENGTH + food_count} segments, "
        f"duration={DURATION_MS}ms"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
