#!/usr/bin/env python3
"""Pre-render in-app documentation diagrams from Graphviz sources to theme-aware SVG.

Sources live in ``web/docs-content/diagrams/src/<name>.dot``; output goes to
``web/docs-content/diagrams/<name>.svg``. Docs reference a diagram with
``![Alt text](diagram:<name>)``. The Workbench inlines the SVG, so colours written as
``@token`` in the source (e.g. ``color="@accent"``) become ``var(--accent-text)`` and follow
the light/dark theme with zero runtime JavaScript libraries.

Run after editing any ``.dot`` file (requires Graphviz ``dot`` on PATH)::

    python3 scripts/build_doc_diagrams.py          # rebuild all
    python3 scripts/build_doc_diagrams.py --check  # exit 1 if any SVG is stale or missing

The SVG root carries ``data-source-sha256`` so tests can detect a stale build without Graphviz.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIAGRAM_DIR = ROOT / "web" / "docs-content" / "diagrams"
SRC_DIR = DIAGRAM_DIR / "src"
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")

# @token in .dot sources -> (unique placeholder hex Graphviz accepts, CSS value in the output SVG)
TOKENS = {
    "@text": ("#010101", "var(--text-primary)"),
    "@muted": ("#020202", "var(--text-secondary)"),
    "@line": ("#030303", "var(--border-control)"),
    "@panel": ("#040404", "var(--bg-elevated)"),
    "@accent": ("#050505", "var(--accent-text)"),
    "@accent-soft": ("#060606", "var(--accent-soft)"),
    "@warn": ("#070707", "var(--warn)"),
    "@warn-soft": ("#080808", "var(--warn-bg)"),
    "@good": ("#090909", "var(--good)"),
    "@good-soft": ("#0a0a0a", "var(--good-bg)"),
    "@bad": ("#0b0b0b", "var(--bad)"),
    "@cyan": ("#0c0c0c", "var(--cyan)"),
    "@surface": ("#0d0d0d", "var(--bg-surface)"),
}


# Bump when _postprocess output changes so --check flags every SVG for a rebuild.
PIPELINE_VERSION = "1"


def source_sha(dot_text: str) -> str:
    payload = f"v{PIPELINE_VERSION}\n" + dot_text.replace("\r\n", "\n")
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _render_svg(dot_text: str) -> str:
    prepared = dot_text
    for token in sorted(TOKENS, key=len, reverse=True):  # @accent-soft before @accent
        prepared = prepared.replace(f'"{token}"', f'"{TOKENS[token][0]}"')
    unknown = re.findall(r'"(@[a-z-]+)"', prepared)
    if unknown:
        raise ValueError(f"Unknown colour tokens: {sorted(set(unknown))}")
    proc = subprocess.run(
        ["dot", "-Tsvg"], input=prepared, capture_output=True, text=True, check=False
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "dot failed")
    return proc.stdout


def _postprocess(svg: str, sha: str, name: str) -> str:
    svg = re.sub(r"<\?xml[^>]*\?>\s*", "", svg)
    svg = re.sub(r"<!DOCTYPE[^>]*>\s*", "", svg)
    svg = re.sub(r"<!--.*?-->\s*", "", svg, flags=re.S)
    # Graphviz <title>s are internal node ids; the docs supply one accessible label instead.
    svg = re.sub(r"<title>[^<]*</title>\s*", "", svg)
    for placeholder, css in TOKENS.values():
        svg = re.sub(placeholder, css, svg, flags=re.I)
    # Graphviz paints a white page background; diagrams sit on the docs card instead.
    svg = re.sub(r'<polygon fill="white" stroke="none"[^>]*/>\s*', "", svg, count=1)
    svg = svg.replace('fill="none" stroke="black"', 'fill="none" stroke="var(--border-control)"')
    svg = re.sub(r'font-family="[^"]*"', 'font-family="var(--font-sans)"', svg)
    # Responsive: keep viewBox, drop fixed pt size, cap width at the natural size.
    m = re.search(r'<svg width="([\d.]+)pt" height="([\d.]+)pt"', svg)
    natural_w = float(m.group(1)) * 4 / 3 if m else 640.0
    svg = re.sub(r'<svg width="[\d.]+pt" height="[\d.]+pt"', "<svg", svg, count=1)
    svg = svg.replace(
        "<svg",
        f'<svg class="doc-diagram-svg" data-diagram="{name}" data-source-sha256="{sha}" '
        f'style="max-width:{natural_w:.0f}px" focusable="false"',
        1,
    )
    return svg.strip() + "\n"


def build(check_only: bool = False) -> int:
    sources = sorted(SRC_DIR.glob("*.dot"))
    stale = []
    for src in sources:
        name = src.stem
        if not NAME_RE.match(name):
            raise ValueError(f"Diagram name '{name}' must be lowercase letters, digits and hyphens")
        dot_text = src.read_text(encoding="utf-8")
        sha = source_sha(dot_text)
        out = DIAGRAM_DIR / f"{name}.svg"
        current = out.read_text(encoding="utf-8") if out.exists() else ""
        if f'data-source-sha256="{sha}"' in current:
            continue
        stale.append(name)
        if not check_only:
            out.write_text(_postprocess(_render_svg(dot_text), sha, name), encoding="utf-8")
            print(f"built {out.relative_to(ROOT)}")
    if check_only and stale:
        print("Stale or missing diagram SVGs: " + ", ".join(stale), file=sys.stderr)
        return 1
    if not stale:
        print(f"{len(sources)} diagram(s) up to date")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="only report stale SVGs")
    args = parser.parse_args()
    if not args.check and shutil.which("dot") is None:
        print("Graphviz 'dot' not found on PATH (install graphviz).", file=sys.stderr)
        return 2
    return build(check_only=args.check)


if __name__ == "__main__":
    raise SystemExit(main())
