"""Build one compact GitHub stats card (stats.svg) from the GitHub GraphQL API.

Usage: GITHUB_TOKEN=... python scripts/stats_card.py <username> [output.svg]
"""
import json
import os
import sys
import urllib.request
from datetime import date
from html import escape

QUERY = """
query($login: String!) {
  user(login: $login) {
    name
    followers { totalCount }
    pullRequests { totalCount }
    issues { totalCount }
    repositories(ownerAffiliations: OWNER, isFork: false, first: 100, privacy: PUBLIC) {
      totalCount
      nodes {
        stargazerCount
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
      }
    }
    contributionsCollection {
      totalCommitContributions
      contributionCalendar {
        totalContributions
        weeks { contributionDays { contributionCount date } }
      }
    }
  }
}
"""

# Languages that are not really "code you wrote" for a DevOps profile card.
IGNORED = {"TeX", "Jupyter Notebook", "Makefile", "PowerShell", "Batchfile"}


def fetch(login, token):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": login}}).encode(),
        headers={"Authorization": f"bearer {token}", "User-Agent": "profile-stats-card"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        body = json.load(resp)
    if "errors" in body:
        sys.exit(f"GraphQL error: {body['errors']}")
    return body["data"]["user"]


def streaks(days):
    """Current and longest daily contribution streak (today without contributions doesn't break it)."""
    longest = run = 0
    for d in days:
        run = run + 1 if d["contributionCount"] else 0
        longest = max(longest, run)
    current = 0
    for i, d in enumerate(reversed(days)):
        if d["contributionCount"]:
            current += 1
        elif i == 0 and d["date"] == date.today().isoformat():
            continue
        else:
            break
    return current, longest


def build(user, login):
    repos = user["repositories"]
    cal = user["contributionsCollection"]["contributionCalendar"]
    days = [d for w in cal["weeks"] for d in w["contributionDays"]]
    current, longest = streaks(days)

    # Each repo counts once, split across its languages by share of bytes,
    # so a single huge repo (e.g. one with a committed virtualenv) can't dominate.
    langs = {}
    for repo in repos["nodes"]:
        edges = [e for e in repo["languages"]["edges"] if e["node"]["name"] not in IGNORED]
        repo_total = sum(e["size"] for e in edges)
        for e in edges:
            name, color = e["node"]["name"], e["node"]["color"] or "#8b8b8b"
            share, _ = langs.get(name, (0.0, color))
            langs[name] = (share + e["size"] / repo_total, color)
    top = sorted(langs.items(), key=lambda kv: -kv[1][0])[:6]
    total = sum(v[0] for _, v in top) or 1

    stats = [
        ("Contributions (last year)", cal["totalContributions"]),
        ("Commits (last year)", user["contributionsCollection"]["totalCommitContributions"]),
        ("Public repositories", repos["totalCount"]),
        ("Pull requests", user["pullRequests"]["totalCount"]),
        ("Current streak", f"{current} day" + ("" if current == 1 else "s")),
        ("Longest streak", f"{longest} day" + ("" if longest == 1 else "s")),
        ("Stars earned", sum(r["stargazerCount"] for r in repos["nodes"])),
        ("Followers", user["followers"]["totalCount"]),
    ]

    W, H = 540, 250
    bg, border, title, text, value, muted = "#0d1117", "#30363d", "#58a6ff", "#c9d1d9", "#ffffff", "#8b949e"
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="GitHub stats for {escape(login)}">',
        "<style>text{font-family:-apple-system,'Segoe UI',Helvetica,Arial,sans-serif}</style>",
        f'<rect x="0.5" y="0.5" width="{W-1}" height="{H-1}" rx="8" fill="{bg}" stroke="{border}"/>',
        f'<text x="24" y="38" font-size="17" font-weight="600" fill="{title}">GitHub Stats</text>',
    ]
    for i, (label, val) in enumerate(stats):
        col, row = i % 2, i // 2
        x, y = 24 + col * 258, 72 + row * 28
        out.append(f'<text x="{x}" y="{y}" font-size="13" fill="{text}">{escape(label)}</text>')
        out.append(f'<text x="{x + 234}" y="{y}" font-size="13" font-weight="600" fill="{value}" text-anchor="end">{escape(str(val))}</text>')

    # language bar
    y_bar, x = 186, 24.0
    bar_w = W - 48
    out.append(f'<defs><clipPath id="bar"><rect x="24" y="{y_bar}" width="{bar_w}" height="8" rx="4"/></clipPath></defs>')
    out.append('<g clip-path="url(#bar)">')
    for name, (size, color) in top:
        w = bar_w * size / total
        out.append(f'<rect x="{x:.2f}" y="{y_bar}" width="{w:.2f}" height="8" fill="{color}"/>')
        x += w
    out.append("</g>")
    for i, (name, (size, color)) in enumerate(top):
        col, row = i % 3, i // 3
        lx, ly = 24 + col * 170, 216 + row * 20
        out.append(f'<circle cx="{lx + 5}" cy="{ly - 4}" r="5" fill="{color}"/>')
        out.append(f'<text x="{lx + 16}" y="{ly}" font-size="12" fill="{text}">{escape(name)}</text>')
        out.append(f'<text x="{lx + 150}" y="{ly}" font-size="12" fill="{muted}" text-anchor="end">{100 * size / total:.1f}%</text>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    login = sys.argv[1]
    path = sys.argv[2] if len(sys.argv) > 2 else "stats.svg"
    with open(path, "w") as f:
        f.write(build(fetch(login, os.environ["GITHUB_TOKEN"]), login))
    print(f"wrote {path}")
