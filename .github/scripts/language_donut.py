#!/usr/bin/env python3
"""Replace the 3D contrib language donut with a filtered language breakdown.

github-profile-3d-contrib bakes a language pie into each SVG, built from the top
5 commit languages plus a lumped "other" slice. This rewrites that group using
real per-language code volume from the GitHub API, with HTML, CSS, SCSS, PHP,
JavaScript and TypeScript excluded, so the legend lists the other languages.
Languages in PINNED get a named slot regardless of their size.
"""

import json
import math
import os
import re
import sys
import urllib.request

EXCLUDED = {"html", "css", "scss", "php", "javascript", "typescript"}
# Languages given a named slot even when smaller than the rest of the tail.
PINNED = {"hack"}
TOP_N = 5
OTHER_COLOR = "#444444"
FALLBACK_COLORS = [
    "#3572A5", "#f1e05a", "#89e051", "#178600", "#701516", "#e34c26",
    "#563d7c", "#41b883", "#00ADD8", "#a97bff",
]

QUERY = """
query($login: String!, $cursor: String) {
  user(login: $login) {
    repositories(first: 100, after: $cursor, ownerAffiliations: OWNER,
                 isFork: false, privacy: PUBLIC) {
      pageInfo { hasNextPage endCursor }
      nodes {
        languages(first: 30) { edges { size node { name color } } }
      }
    }
  }
}
"""


def fetch(login, token):
    """Return {language: [bytes, color]} aggregated over all public repos."""
    totals = {}
    cursor = None
    while True:
        body = json.dumps({"query": QUERY, "variables": {"login": login, "cursor": cursor}})
        req = urllib.request.Request(
            "https://api.github.com/graphql",
            data=body.encode(),
            headers={
                "Authorization": f"bearer {token}",
                "Content-Type": "application/json",
                "User-Agent": "language-donut",
            },
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            payload = json.load(resp)
        if "errors" in payload:
            raise SystemExit(f"GraphQL error: {payload['errors']}")
        user = payload["data"]["user"]
        if user is None:
            raise SystemExit(f"Unknown user: {login}")
        repos = user["repositories"]
        for repo in repos["nodes"]:
            for edge in repo["languages"]["edges"]:
                name = edge["node"]["name"]
                entry = totals.setdefault(name, [0, edge["node"]["color"]])
                entry[0] += edge["size"]
        if not repos["pageInfo"]["hasNextPage"]:
            return totals
        cursor = repos["pageInfo"]["endCursor"]


def build_slices(totals):
    """Drop the excluded languages, keep the top N (plus pinned), lump the rest."""
    kept = [(name, size, color) for name, (size, color) in totals.items()
            if name.lower() not in EXCLUDED and size > 0]
    kept.sort(key=lambda row: row[1], reverse=True)
    if not kept:
        raise SystemExit("No languages left after exclusions")
    pinned = [row for row in kept if row[0].lower() in PINNED][:TOP_N]
    rest = [row for row in kept if row[0].lower() not in PINNED]
    head = pinned + rest[:TOP_N - len(pinned)]
    head.sort(key=lambda row: row[1], reverse=True)
    tail = rest[TOP_N - len(pinned):]
    rows = [(name, size, color or FALLBACK_COLORS[i % len(FALLBACK_COLORS)])
            for i, (name, size, color) in enumerate(head)]
    if tail:
        rows.append(("other", sum(row[1] for row in tail), OTHER_COLOR))
    return rows


def esc(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def arc_path(a0, a1, outer, inner):
    """One donut slice from angle a0 to a1 (radians, 0 = 12 o'clock, clockwise)."""
    x0o, y0o = outer * math.sin(a0), -outer * math.cos(a0)
    x1o, y1o = outer * math.sin(a1), -outer * math.cos(a1)
    x1i, y1i = inner * math.sin(a1), -inner * math.cos(a1)
    x0i, y0i = inner * math.sin(a0), -inner * math.cos(a0)
    large = 1 if (a1 - a0) > math.pi else 0
    return (
        f"M{x0o:.3f},{y0o:.3f}"
        f"A{outer},{outer},0,{large},1,{x1o:.3f},{y1o:.3f}"
        f"L{x1i:.3f},{y1i:.3f}"
        f"A{inner},{inner},0,{large},0,{x0i:.3f},{y0i:.3f}Z"
    )


def build_group(slices):
    """Return the donut group markup, matching the action's geometry and styles."""
    total = sum(size for _, size, _ in slices)
    radius, row = 130, 8
    outer, inner = radius - radius / 10, radius / 2
    fontSize = radius * 2 / row / 1.5
    offset = (row - len(slices)) / 2 + 0.5

    parts = ['<g transform="translate(40, 520)">', '<g transform="translate(273, 0)">']
    for i, (name, _, color) in enumerate(slices):
        y = (i + offset) * (radius * 2 / row)
        parts.append(
            f'<rect x="0" y="{y - fontSize / 2:.4f}" width="{fontSize:.4f}" '
            f'height="{fontSize:.4f}" fill="{color}" class="stroke-bg" stroke-width="1px"/>'
        )
        parts.append(
            f'<text dominant-baseline="middle" x="{fontSize * 1.2:.4f}" y="{y:.4f}" '
            f'class="fill-fg" font-size="{fontSize}px">{esc(name)}</text>'
        )
    parts.append("</g>")

    parts.append(f'<g transform="translate({radius}, {radius})">')
    angle = 0.0
    for name, size, color in slices:
        span = size / total * 2 * math.pi
        parts.append(
            f'<path d="{arc_path(angle, angle + span, outer, inner)}" '
            f'style="fill: {color};" class="stroke-bg" stroke-width="2px">'
            f"<title>{esc(name)} {size}</title></path>"
        )
        angle += span
    parts.append("</g></g>")
    return "".join(parts)


GROUP_RE = re.compile(r'<g transform="translate\(\s*40\s*,\s*520\s*\)">')
TAG = re.compile(r"<g[^>]*>|</g>")


def group_bounds(text):
    match = GROUP_RE.search(text)
    if not match:
        return None
    start = match.start()
    depth = 0
    for tag in TAG.finditer(text, start):
        if tag.group(0) == "</g>":
            depth -= 1
            if depth == 0:
                return start, tag.end()
        else:
            depth += 1
    raise SystemExit("Unbalanced <g> around the donut group")


def main():
    token = os.environ.get("GITHUB_TOKEN")
    login = os.environ.get("USERNAME") or (sys.argv[1] if len(sys.argv) > 1 else None)
    if not token or not login:
        raise SystemExit("GITHUB_TOKEN and USERNAME (or a username argument) are required")

    group = build_group(build_slices(fetch(login, token)))

    files = sorted(f for f in os.listdir("profile-3d-contrib") if f.endswith(".svg"))
    if not files:
        raise SystemExit("No SVGs found; run the 3D contrib action first")

    updated = 0
    for name in files:
        path = os.path.join("profile-3d-contrib", name)
        with open(path, encoding="utf-8", newline="") as fh:
            text = fh.read()
        bounds = group_bounds(text)
        if bounds is None:
            print(f"{path}: no donut found, skipped")
            continue
        start, end = bounds
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(text[:start] + group + text[end:])
        updated += 1
        print(f"{path}: donut rewritten")

    print(f"Updated {updated}/{len(files)} files")


if __name__ == "__main__":
    main()
