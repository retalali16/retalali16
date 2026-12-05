#!/usr/bin/env python3
"""Generate the profile's GitHub activity and language cards as SVG (light and dark).

Runs in GitHub Actions with the workflow's GITHUB_TOKEN and reads only public data.
Usage: python generate_cards.py --user <login> --out <dir>
"""
import argparse
import datetime as dt
import json
import os
import urllib.request
from html import escape

QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      totalCommitContributions
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount } }
      }
    }
    repositories(first: 100, ownerAffiliations: OWNER, privacy: PUBLIC, isFork: false) {
      totalCount
      nodes {
        stargazerCount
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
      }
    }
  }
}
"""

# Notebooks are dominated by embedded outputs (images, logs), so their byte size says little about code.
EXCLUDED_LANGUAGES = {"Jupyter Notebook"}

THEMES = {
    "dark": {"bg": "#0d1117", "border": "#30363d", "title": "#58a6ff", "text": "#e6edf3",
             "muted": "#8b949e", "accent1": "#22d3ee", "accent2": "#a78bfa", "track": "#21262d"},
    "light": {"bg": "#ffffff", "border": "#d0d7de", "title": "#0969da", "text": "#1f2328",
              "muted": "#59636e", "accent1": "#0891b2", "accent2": "#7c3aed", "track": "#eaeef2"},
}
FONT = "'Segoe UI', -apple-system, BlinkMacSystemFont, Helvetica, Arial, sans-serif"


def fetch(login: str, token: str) -> dict:
    body = json.dumps({"query": QUERY, "variables": {"login": login}}).encode()
    req = urllib.request.Request("https://api.github.com/graphql", data=body, headers={
        "Authorization": f"Bearer {token}", "Content-Type": "application/json", "User-Agent": "profile-cards"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.load(resp)
    if payload.get("errors"):
        raise SystemExit(f"GraphQL errors: {payload['errors']}")
    return payload["data"]["user"]


def summarize(user: dict) -> dict:
    cc = user["contributionsCollection"]
    weekly = [sum(d["contributionCount"] for d in w["contributionDays"]) for w in cc["contributionCalendar"]["weeks"]]
    sizes, colors = {}, {}
    for repo in user["repositories"]["nodes"]:
        for edge in repo["languages"]["edges"]:
            name = edge["node"]["name"]
            if name in EXCLUDED_LANGUAGES:
                continue
            sizes[name] = sizes.get(name, 0) + edge["size"]
            colors[name] = edge["node"]["color"] or "#8b949e"
    total = sum(sizes.values()) or 1
    top = sorted(sizes.items(), key=lambda kv: kv[1], reverse=True)[:6]
    return {
        "contributions": cc["contributionCalendar"]["totalContributions"],
        "commits": cc["totalCommitContributions"],
        "repos": user["repositories"]["totalCount"],
        "weekly": weekly,
        "languages": [(n, colors[n], s / total * 100) for n, s in top],
    }


def card(theme: dict, title: str, subtitle: str, inner: str, height: int = 195) -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="495" height="{height}" viewBox="0 0 495 {height}" role="img" aria-label="{escape(title)}">
<style>
  .t {{ font: 600 18px {FONT}; fill: {theme['title']}; }}
  .s {{ font: 400 12px {FONT}; fill: {theme['muted']}; }}
  .n {{ font: 700 28px {FONT}; fill: {theme['text']}; }}
  .l {{ font: 400 12.5px {FONT}; fill: {theme['muted']}; }}
  .g {{ font: 600 13px {FONT}; fill: {theme['text']}; }}
  .in {{ opacity: 0; animation: up .6s ease-out forwards; }}
  @keyframes up {{ from {{ opacity: 0; transform: translateY(6px); }} to {{ opacity: 1; transform: translateY(0); }} }}
  @media (prefers-reduced-motion: reduce) {{ .in {{ animation: none; opacity: 1; }} }}
</style>
<defs>
  <linearGradient id="accent" x1="0" x2="1" y1="0" y2="0">
    <stop offset="0" stop-color="{theme['accent1']}"/><stop offset="1" stop-color="{theme['accent2']}"/>
  </linearGradient>
</defs>
<rect x="0.5" y="0.5" width="494" height="{height - 1}" rx="10" fill="{theme['bg']}" stroke="{theme['border']}"/>
<text x="25" y="37" class="t">{escape(title)}</text>
<text x="470" y="37" class="s" text-anchor="end">{escape(subtitle)}</text>
<rect x="25" y="48" width="56" height="3" rx="1.5" fill="url(#accent)"/>
{inner}
</svg>
"""


def stats_card(s: dict, theme: dict, updated: str) -> str:
    cells = [
        (f"{s['contributions']:,}", "Contributions"),
        (f"{s['commits']:,}", "Commits"),
        (f"{s['repos']:,}", "Public repositories"),
    ]
    parts = []
    for i, (value, label) in enumerate(cells):
        x = 25 + i * 155
        parts.append(f'<g class="in" style="animation-delay:{i * 0.12:.2f}s">'
                     f'<text x="{x}" y="90" class="n">{escape(value)}</text>'
                     f'<text x="{x}" y="110" class="l">{escape(label)}</text></g>')

    # Weekly contributions over the last year, drawn as an animated area chart.
    weekly = s["weekly"] or [0]
    if len(weekly) < 2:
        weekly = weekly * 2
    top, base, left, width = 126, 172, 25, 445
    peak = max(weekly) or 1
    step = width / max(len(weekly) - 1, 1)
    pts = [(left + i * step, base - (v / peak) * (base - top)) for i, v in enumerate(weekly)]
    line, length = smooth_path(pts)
    area = f"{line} L{pts[-1][0]:.1f} {base} L{left} {base} Z"
    parts.append(f"""<defs><linearGradient id="fill" x1="0" x2="0" y1="0" y2="1">
  <stop offset="0" stop-color="{theme['accent1']}" stop-opacity="0.35"/><stop offset="1" stop-color="{theme['accent1']}" stop-opacity="0"/>
</linearGradient></defs>
<line x1="{left}" y1="{base}" x2="{left + width}" y2="{base}" stroke="{theme['track']}" stroke-width="1"/>
<path d="{area}" fill="url(#fill)" opacity="0"><animate attributeName="opacity" from="0" to="1" begin="1.3s" dur="0.8s" fill="freeze"/></path>
<path d="{line}" fill="none" stroke="url(#accent)" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"
      stroke-dasharray="{length:.1f}" stroke-dashoffset="{length:.1f}">
  <animate attributeName="stroke-dashoffset" from="{length:.1f}" to="0" begin="0.3s" dur="1.6s" fill="freeze"/>
</path>
<text x="{left}" y="190" class="s">contributions per week</text>
<text x="{left + width}" y="190" class="s" text-anchor="end">updated {updated}</text>""")
    return card(theme, "GitHub Activity", "last 12 months", "\n".join(parts), height=200)


def smooth_path(pts: list[tuple[float, float]]) -> tuple[str, float]:
    """Monotone cubic (Fritsch-Carlson) path through the points, so the curve never overshoots
    the data (e.g. below zero). Returns the SVG path and its approximate length."""
    n = len(pts)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    h = [xs[i + 1] - xs[i] for i in range(n - 1)]
    d = [(ys[i + 1] - ys[i]) / h[i] for i in range(n - 1)]
    m = [d[0]] + [0.0 if d[i - 1] * d[i] <= 0 else (d[i - 1] + d[i]) / 2 for i in range(1, n - 1)] + [d[-1]]
    for i in range(n - 1):
        if d[i] == 0:
            m[i] = m[i + 1] = 0.0
            continue
        a, b = m[i] / d[i], m[i + 1] / d[i]
        if a * a + b * b > 9:
            t = 3 / (a * a + b * b) ** 0.5
            m[i], m[i + 1] = t * a * d[i], t * b * d[i]
    path, length = [f"M{xs[0]:.1f} {ys[0]:.1f}"], 0.0
    for i in range(n - 1):
        p0, p3 = (xs[i], ys[i]), (xs[i + 1], ys[i + 1])
        p1 = (xs[i] + h[i] / 3, ys[i] + m[i] * h[i] / 3)
        p2 = (xs[i + 1] - h[i] / 3, ys[i + 1] - m[i + 1] * h[i] / 3)
        path.append(f"C{p1[0]:.1f} {p1[1]:.1f} {p2[0]:.1f} {p2[1]:.1f} {p3[0]:.1f} {p3[1]:.1f}")
        prev = p0
        for k in range(1, 9):
            t = k / 8
            u = 1 - t
            pt = (u ** 3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
                  u ** 3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1])
            length += ((pt[0] - prev[0]) ** 2 + (pt[1] - prev[1]) ** 2) ** 0.5
            prev = pt
    return " ".join(path), length or 1.0


def languages_card(s: dict, theme: dict) -> str:
    bar_x, bar_w = 25, 445
    segs, x = [], bar_x
    for name, color, pct in s["languages"]:
        w = bar_w * pct / 100
        segs.append(f'<rect x="{x:.2f}" y="70" width="{w + 0.5:.2f}" height="10" fill="{color}"/>')
        x += w
    legend = []
    for i, (name, color, pct) in enumerate(s["languages"]):
        lx = 25 + (i % 2) * 230
        ly = 112 + (i // 2) * 26
        legend.append(f'<g class="in" style="animation-delay:{0.3 + i * 0.1:.2f}s">'
                      f'<circle cx="{lx + 6}" cy="{ly - 4.5}" r="6" fill="{color}"/>'
                      f'<text x="{lx + 20}" y="{ly}" class="g">{escape(name)}</text>'
                      f'<text x="{lx + 205}" y="{ly}" class="l" text-anchor="end">{pct:.1f}%</text></g>')
    inner = f"""<clipPath id="bar"><rect x="{bar_x}" y="70" width="0" height="10" rx="5">
  <animate attributeName="width" from="0" to="{bar_w}" dur="1.2s" begin="0.2s" fill="freeze" calcMode="spline" keySplines="0.4 0 0.2 1" keyTimes="0;1"/>
</rect></clipPath>
<rect x="{bar_x}" y="70" width="{bar_w}" height="10" rx="5" fill="{theme['track']}"/>
<g clip-path="url(#bar)">{''.join(segs)}</g>
{chr(10).join(legend)}"""
    return card(theme, "Most Used Languages", "by code size · public repositories", inner, height=200)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        raise SystemExit("GITHUB_TOKEN is not set")
    stats = summarize(fetch(args.user, token))
    updated = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    os.makedirs(args.out, exist_ok=True)
    for name, theme in THEMES.items():
        with open(os.path.join(args.out, f"stats-{name}.svg"), "w", encoding="utf-8") as f:
            f.write(stats_card(stats, theme, updated))
        with open(os.path.join(args.out, f"languages-{name}.svg"), "w", encoding="utf-8") as f:
            f.write(languages_card(stats, theme))
    print(json.dumps({k: v for k, v in stats.items() if k not in ("languages", "weekly")}),
          f"weeks={len(stats['weekly'])} peak={max(stats['weekly'] or [0])}",
          [(n, round(p, 1)) for n, _, p in stats["languages"]])


if __name__ == "__main__":
    main()
