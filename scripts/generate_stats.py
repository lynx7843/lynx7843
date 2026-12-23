"""Draw the stats and languages cards in img/ from the GitHub API.

Run by .github/workflows/stats.yml once a day. Standard library only.
Local run:  GITHUB_TOKEN=... python scripts/generate_stats.py
If the API call fails the script exits before writing, so the last good
cards stay in the repo and the README never shows a broken image.
"""
import base64
import json
import os
import urllib.request
from html import escape
from pathlib import Path

USER = os.environ.get("STATS_USER", "lynx7843")
HIDE_LANGUAGES = set()  # e.g. {"Makefile", "HTML"}
MAX_LANGUAGES = 8

ROOT = Path(__file__).resolve().parent.parent
FONTS = Path(__file__).resolve().parent / "fonts"

QUERY = """
query($login: String!, $after: String) {
  user(login: $login) {
    contributionsCollection { totalCommitContributions }
    pullRequests { totalCount }
    issues { totalCount }
    repositories(first: 100, after: $after, ownerAffiliations: OWNER,
                 isFork: false, privacy: PUBLIC) {
      pageInfo { hasNextPage endCursor }
      nodes {
        stargazerCount
        languages(first: 20, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name } }
        }
      }
    }
  }
}
"""


def fetch_page(token, after):
    body = json.dumps({"query": QUERY, "variables": {"login": USER, "after": after}})
    request = urllib.request.Request(
        "https://api.github.com/graphql",
        data=body.encode(),
        headers={"Authorization": f"Bearer {token}", "User-Agent": USER},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        payload = json.load(response)
    if payload.get("errors") or not payload.get("data", {}).get("user"):
        raise SystemExit(f"GitHub API error: {payload.get('errors')}")
    return payload["data"]["user"]


def fetch():
    token = os.environ["GITHUB_TOKEN"]
    stars, sizes, after = 0, {}, None
    while True:
        user = fetch_page(token, after)
        for repo in user["repositories"]["nodes"]:
            stars += repo["stargazerCount"]
            for edge in repo["languages"]["edges"]:
                name = edge["node"]["name"]
                sizes[name] = sizes.get(name, 0) + edge["size"]
        page = user["repositories"]["pageInfo"]
        if not page["hasNextPage"]:
            break
        after = page["endCursor"]
    figures = [
        (user["contributionsCollection"]["totalCommitContributions"], "Commits, last year"),
        (user["pullRequests"]["totalCount"], "Pull requests"),
        (stars, "Stars earned"),
        (user["issues"]["totalCount"], "Issues opened"),
    ]
    sizes = {k: v for k, v in sizes.items() if k not in HIDE_LANGUAGES}
    total = sum(sizes.values()) or 1
    ranked = sorted(sizes.items(), key=lambda item: -item[1])[:MAX_LANGUAGES]
    return figures, [(name, 100 * size / total) for name, size in ranked]


def svg(width, height, label, body):
    faces = "".join(
        "@font-face{font-family:%s;src:url(data:font/woff2;base64,%s) format('woff2')}"
        % (name, base64.b64encode((FONTS / f"{name}.woff2").read_bytes()).decode())
        for name in ("pixel", "sans")
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{escape(label)}">'
        f"<style>{faces}"
        ".n{font-family:pixel,monospace;fill:#fff}"
        ".l{font-family:sans,'Segoe UI',Arial,sans-serif;fill:#a3a3a3}"
        ".w{fill:#fff}</style>"
        f'<rect width="{width}" height="{height}" fill="#000"/>{body}</svg>\n'
    )


def stats_card(figures):
    body = '<path d="M207.5 24V176M24 100H391" stroke="#333"/>'
    for i, (value, label) in enumerate(figures):
        x, y = 24 + 207 * (i % 2), 58 + 92 * (i // 2)
        body += (
            f'<text class="n" x="{x}" y="{y}" font-size="34">{value:,}</text>'
            f'<text class="l" x="{x}" y="{y + 23}" font-size="14">{label}</text>'
        )
    label = "GitHub stats: " + ", ".join(f"{text} {value:,}" for value, text in figures)
    return svg(415, 200, label, body)


# Languages are told apart by dither density, like the shading in the banner.
BAYER = [[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]
DENSITY = [16, 11, 8, 6, 4, 3, 2, 1]
CELL = 3


def languages_card(languages, width=834, columns=4):
    pad = 28 if columns == 4 else 24
    rows = -(-len(languages) // columns)
    height = 128 + 54 * rows
    body = "<defs>"
    for i, level in enumerate(DENSITY):
        dots = "".join(
            f"M{x * CELL} {y * CELL}h{CELL}v{CELL}h-{CELL}z"
            for y in range(4) for x in range(4) if BAYER[y][x] < level
        )
        side = 4 * CELL
        body += (
            f'<pattern id="d{i}" width="{side}" height="{side}" patternUnits="userSpaceOnUse">'
            f'<path d="{dots}" fill="#fff" shape-rendering="crispEdges"/></pattern>'
        )
    body += "</defs>"

    gap = 6 if columns == 4 else 4
    room = width - 2 * pad - gap * (len(languages) - 1)
    shown = sum(share for _, share in languages) or 1
    x = pad
    for i, (_, share) in enumerate(languages):
        w = room * share / shown
        body += f'<rect x="{x:.1f}" y="28" width="{w:.1f}" height="60" fill="url(#d{i})"/>'
        x += w + gap
    column = (width - 2 * pad) / columns
    for i, (name, share) in enumerate(languages):
        x, y = pad + column * (i % columns), 128 + 54 * (i // columns)
        body += (
            f'<rect x="{x:.1f}" y="{y - 14}" width="24" height="36" fill="url(#d{i})"/>'
            f'<text class="l w" x="{x + 36:.1f}" y="{y}" font-size="18">{escape(name)}</text>'
            f'<text class="n" x="{x + 36:.1f}" y="{y + 22}" font-size="17">{share:.1f}%</text>'
        )
    label = "Most used languages: " + ", ".join(f"{n} {s:.1f}%" for n, s in languages)
    return svg(width, height, label, body)


def main():
    figures, languages = fetch()
    cards = {"stats.svg": stats_card(figures),
             "languages.svg": languages_card(languages),
             "languages-narrow.svg": languages_card(languages, 415, 2)}
    for name, content in cards.items():
        (ROOT / "img" / name).write_text(content, encoding="utf-8")


if __name__ == "__main__":
    main()
