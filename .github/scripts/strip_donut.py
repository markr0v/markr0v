#!/usr/bin/env python3
"""Remove the language donut (and its legend) from the 3D contribution SVGs.

github-profile-3d-contrib draws a language pie next to the 3D bar chart, inside
`<g transform="translate(40, 520)">`. That group is stripped here so the image
shows only the contribution graph. Run after the action, before committing.
"""

import glob
import re

TARGET = re.compile(r'<g transform="translate\(\s*40\s*,\s*520\s*\)">')
TAG = re.compile(r"<g[^>]*>|</g>")


def strip_group(text):
    """Return text with the donut group removed, plus whether it was found."""
    match = TARGET.search(text)
    if not match:
        return text, False

    start = match.start()
    depth = 0
    end = None
    for tag in TAG.finditer(text, start):
        if tag.group(0) == "</g>":
            depth -= 1
            if depth == 0:
                end = tag.end()
                break
        else:
            depth += 1
    if end is None:
        raise SystemExit("Unbalanced <g> around the donut group")

    return text[:start] + text[end:], True


def main():
    files = sorted(glob.glob("profile-3d-contrib/*.svg"))
    if not files:
        raise SystemExit("No SVGs found; run the 3D contrib action first")

    stripped = 0
    for path in files:
        with open(path, encoding="utf-8", newline="") as fh:
            text = fh.read()
        out, found = strip_group(text)
        if found:
            with open(path, "w", encoding="utf-8", newline="") as fh:
                fh.write(out)
            stripped += 1
        print(f"{path}: {'removed' if found else 'no donut'}")

    print(f"Removed the donut from {stripped}/{len(files)} files")


if __name__ == "__main__":
    main()
