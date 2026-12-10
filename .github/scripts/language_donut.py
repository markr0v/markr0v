#!/usr/bin/env python3
"""Render a donut chart of the languages used across a user's public repos.

Reads GITHUB_TOKEN and USERNAME from the environment and writes the SVG to
assets/language-donut.svg. HTML, TypeScript and JavaScript are excluded so the
chart shows the remaining languages.
"""

import json
import math
import os
import sys
import urllib.request

EXCLUDED = {"html", "typescript", "javascript"}
TOP_N = 8
OUTPUT = "assets/language-donut.svg"
FALLBACK_COLORS = [
    "#3572A5", "#f1e05a", "#89e051", "#178600", "#701516", "#e34c26",
    "#563d7c", "#41b883", "#00ADD8", "#a97bff",
]

QUERY = """
query($login: String!, $cursor: String) {
  user(login: $login) {
    repositories(first: 100, after: $cursor, ownerAffiliations: OWNER,
                 isFork: false, privacy: PUBLIC, orderBy: {field: UPDATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        languages(first: 30, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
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


def build_rows(totals):
    """Filter excluded languages, keep the top N, fold the rest into Other."""
    kept = [(name, size, color) for name, (size, color) in totals.items()
            if name.lower() not in EXCLUDED and size > 0]
    kept.sort(key=lambda row: row[1], reverse=True)
    if not kept:
        raise SystemExit("No languages left after exclusions")
    head, tail = kept[:TOP_N], kept[TOP_N:]
    rows = [(name, size, color or FALLBACK_COLORS[i % len(FALLBACK_COLORS)])
            for i, (name, size, color) in enumerate(head)]
    if tail:
        rows.append(("Other", sum(row[1] for row in tail), "#8b949e"))
    return rows


def esc(text):
    return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def render(rows):
    total = sum(row[1] for row in rows)
    radius, stroke = 90, 30
    circumference = 2 * math.pi * radius
    cx, cy = 150, 160
    height = max(320, 80 + 26 * len(rows) + 20)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="640" height="{height}" '
        f'viewBox="0 0 640 {height}" role="img" '
        f'aria-label="Language breakdown excluding HTML, TypeScript and JavaScript">',
        '<style>'
        'text { font-family: "Segoe UI", Ubuntu, Helvetica, Arial, sans-serif; }'
        '.title { fill: #c9d1d9; font-size: 16px; font-weight: 600; }'
        '.lang { fill: #c9d1d9; font-size: 13px; }'
        '.pct { fill: #8b949e; font-size: 12px; }'
        '.note { fill: #6e7681; font-size: 11px; }'
        '</style>',
        '<rect width="640" height="{h}" fill="#0d1117"/>'.format(h=height),
        '<text class="title" x="24" y="34">Top languages</text>',
        '<text class="note" x="24" y="52">HTML, TypeScript and JavaScript excluded</text>',
        f'<g transform="rotate(-90 {cx} {cy})">',
        f'<circle cx="{cx}" cy="{cy}" r="{radius}" fill="none" '
        f'stroke="#21262d" stroke-width="{stroke}"/>',
    ]

    offset = 0.0
    for name, size, color in rows:
        fraction = size / total
        dash = max(fraction * circumference - 1.5, 0.8)
        parts.append(
            f'<circle cx="{cx}" cy="{cy}" r="{radius}" fill="none" stroke="{color}" '
            f'stroke-width="{stroke}" stroke-dasharray="{dash:.2f} {circumference - dash:.2f}" '
            f'stroke-dashoffset="{-offset:.2f}"/>'
        )
        offset += fraction * circumference

    parts.append('</g>')

    legend_x, legend_y = 300, 110
    for i, (name, size, color) in enumerate(rows):
        y = legend_y + i * 26
        pct = size / total * 100
        parts.append(f'<rect x="{legend_x}" y="{y - 9}" width="12" height="12" rx="2" fill="{color}"/>')
        parts.append(f'<text class="lang" x="{legend_x + 20}" y="{y}">{esc(name)}</text>')
        parts.append(f'<text class="pct" x="600" y="{y}" text-anchor="end">{pct:.1f}%</text>')

    parts.append('</svg>')
    return "\n".join(parts) + "\n"


def main():
    token = os.environ.get("GITHUB_TOKEN")
    login = os.environ.get("USERNAME") or (sys.argv[1] if len(sys.argv) > 1 else None)
    if not token or not login:
        raise SystemExit("GITHUB_TOKEN and USERNAME (or a username argument) are required")

    rows = build_rows(fetch(login, token))
    svg = render(rows)

    os.makedirs(os.path.dirname(OUTPUT), exist_ok=True)
    tmp = OUTPUT + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(svg)
    os.replace(tmp, OUTPUT)

    total = sum(row[1] for row in rows)
    for name, size, _ in rows:
        print(f"{name}: {size / total * 100:.1f}%")
    print(f"Wrote {OUTPUT}")


if __name__ == "__main__":
    main()
