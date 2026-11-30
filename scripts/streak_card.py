#!/usr/bin/env python3
"""Render a GitHub contribution streak card (triangle variant) as SVG.

Reads the user's public contribution calendar from the GitHub GraphQL API,
computes total contributions plus current and longest streaks, and writes an
SVG styled to match the profile README.

Env:
  GITHUB_TOKEN  token used to call the GraphQL API (required)
  GH_USER       GitHub login to render (required)
Usage:
  python3 scripts/streak_card.py <output.svg>
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

API = "https://api.github.com/graphql"

QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    createdAt
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar { weeks { contributionDays { date contributionCount } } }
    }
  }
}
"""

# palette shared with the README
BG, BORDER, GREEN, FG, MUTED = "#0D1117", "#30363D", "#3FB950", "#E6EDF3", "#8B949E"


@dataclass(frozen=True)
class Streak:
    length: int
    start: date | None
    end: date | None


@dataclass(frozen=True)
class Stats:
    total: int
    first_day: date | None
    today: date
    current: Streak
    longest: Streak


def env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        sys.exit(f"error: environment variable {name} is required")
    return value


def graphql(token: str, variables: dict[str, str]) -> dict:
    body = json.dumps({"query": QUERY, "variables": variables}).encode()
    req = urllib.request.Request(
        API,
        data=body,
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json",
                 "User-Agent": "profile-streak-card"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.load(resp)
    if payload.get("errors"):
        sys.exit(f"error: GraphQL returned {payload['errors']}")
    user = payload["data"]["user"]
    if user is None:
        sys.exit(f"error: user {variables['login']!r} not found")
    return user


def fetch_days(token: str, login: str) -> dict[date, int]:
    """Return {day: count} for every day since the account was created."""
    now = datetime.now(timezone.utc)
    days: dict[date, int] = {}
    probe = graphql(token, {"login": login, "from": now.isoformat(), "to": now.isoformat()})
    year_start = datetime.fromisoformat(probe["createdAt"].replace("Z", "+00:00"))
    # contributionsCollection spans at most one year, so walk year by year
    while True:
        year_end = min(year_start.replace(year=year_start.year + 1), now)
        user = graphql(token, {"login": login, "from": year_start.isoformat(), "to": year_end.isoformat()})
        for week in user["contributionsCollection"]["contributionCalendar"]["weeks"]:
            for d in week["contributionDays"]:
                days[date.fromisoformat(d["date"])] = d["contributionCount"]
        if year_end >= now:
            break
        year_start = year_end
    return days


def compute(days: dict[date, int]) -> Stats:
    ordered = sorted(days)
    today = ordered[-1]
    total = sum(days.values())
    first_day = next((d for d in ordered if days[d] > 0), None)

    longest = Streak(0, None, None)
    run_start: date | None = None
    run_len = 0
    for d in ordered:
        if days[d] > 0:
            run_start = run_start or d
            run_len += 1
            if run_len > longest.length:
                longest = Streak(run_len, run_start, d)
        else:
            run_start, run_len = None, 0

    # today with no contributions yet does not break the streak
    cursor = today if days.get(today, 0) > 0 else today - timedelta(days=1)
    end = cursor
    length = 0
    while days.get(cursor, 0) > 0:
        length += 1
        cursor -= timedelta(days=1)
    current = Streak(length, cursor + timedelta(days=1), end) if length else Streak(0, None, None)

    return Stats(total, first_day, today, current, longest)


def fmt_day(d: date, today: date) -> str:
    s = f"{d:%b} {d.day}"
    return s if d.year == today.year else f"{s}, {d.year}"


def fmt_range(s: Streak, today: date) -> str:
    if not s.length or s.start is None or s.end is None:
        return "—"
    if s.start == s.end:
        return fmt_day(s.start, today)
    return f"{fmt_day(s.start, today)} - {fmt_day(s.end, today)}"


def render(st: Stats) -> str:
    since = f"{st.first_day:%b} {st.first_day.day}, {st.first_day.year} - Present" if st.first_day else "—"
    cx = 247.5
    apex, base, half = 34, 120, 50          # equilateral-ish triangle
    perim = 2 * ((half ** 2 + (base - apex) ** 2) ** 0.5) + 2 * half
    font = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 495 195" width="495" height="195" role="img" aria-labelledby="t">
  <title id="t">{st.total:,} total contributions, current streak {st.current.length} days, longest streak {st.longest.length} days</title>
  <style>
    text {{ font-family: {font}; text-anchor: middle; }}
    .num {{ font-size: 28px; font-weight: 700; }}
    .lbl {{ font-size: 14px; }}
    .sub {{ font-size: 12px; fill: {MUTED}; }}
  </style>
  <rect width="495" height="195" fill="{BG}"/>
  <line x1="165" y1="28" x2="165" y2="170" stroke="{BORDER}"/>
  <line x1="330" y1="28" x2="330" y2="170" stroke="{BORDER}"/>

  <!-- total -->
  <text x="82.5" y="96" class="num" fill="{FG}">{st.total:,}</text>
  <text x="82.5" y="126" class="lbl" fill="{MUTED}">Total Contributions</text>
  <text x="82.5" y="152" class="sub">{since}</text>

  <!-- current streak: triangle draws itself in, number fades up -->
  <polygon points="{cx},{apex} {cx + half},{base} {cx - half},{base}" fill="none" stroke="{GREEN}"
           stroke-width="5" stroke-linejoin="round" stroke-dasharray="{perim:.1f}" stroke-dashoffset="{perim:.1f}">
    <animate attributeName="stroke-dashoffset" from="{perim:.1f}" to="0" dur="1.2s" begin="0.2s" fill="freeze"/>
  </polygon>
  <g transform="translate({cx},{apex - 6})">
    <circle r="11" fill="{BG}"/>
    <path d="M0,-9 C5,-4 7,-1 7,3 A7,7 0 0 1 -7,3 C-7,-1 -4,-3 -3,-6 C-2,-3 -1,-2 0,-1 C1,-4 1,-6 0,-9Z" fill="{GREEN}"/>
  </g>
  <text x="{cx}" y="{base - 14}" class="num" fill="{GREEN}" opacity="0">{st.current.length}
    <animate attributeName="opacity" from="0" to="1" dur="0.5s" begin="1.1s" fill="freeze"/>
  </text>
  <text x="{cx}" y="150" class="lbl" fill="{GREEN}" font-weight="700">Current Streak</text>
  <text x="{cx}" y="173" class="sub">{fmt_range(st.current, st.today)}</text>

  <!-- longest -->
  <text x="412.5" y="96" class="num" fill="{FG}">{st.longest.length}</text>
  <text x="412.5" y="126" class="lbl" fill="{MUTED}">Longest Streak</text>
  <text x="412.5" y="152" class="sub">{fmt_range(st.longest, st.today)}</text>
</svg>
'''


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("usage: streak_card.py <output.svg>")
    token, login = env("GITHUB_TOKEN"), env("GH_USER")
    stats = compute(fetch_days(token, login))
    os.makedirs(os.path.dirname(os.path.abspath(sys.argv[1])), exist_ok=True)
    with open(sys.argv[1], "w", encoding="utf-8") as f:
        f.write(render(stats))
    print(f"total={stats.total} current={stats.current.length} longest={stats.longest.length}")


if __name__ == "__main__":
    main()
