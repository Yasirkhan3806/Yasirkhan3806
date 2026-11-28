"""Generate the GitHub profile cards from the authenticated GraphQL API."""

import json
import os
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen
from xml.sax.saxutils import escape

OUTPUT = Path(__file__).resolve().parents[1] / "profile"
GRAPHQL_URL = "https://api.github.com/graphql"

BACKGROUND = "#0d1117"
BORDER = "#30363d"
TEAL = "#2dd4bf"
TEXT = "#e2e8f0"
MUTED = "#9cabbc"
HEATMAP_COLORS = ("#1b2733", "#0d4d49", "#10736a", "#149d8a", TEAL)
LEVELS = {
    "NONE": 0,
    "FIRST_QUARTILE": 1,
    "SECOND_QUARTILE": 2,
    "THIRD_QUARTILE": 3,
    "FOURTH_QUARTILE": 4,
}

QUERY = """
query ProfileStats($login: String!, $cursor: String, $includeProfile: Boolean!) {
  user(login: $login) {
    followers @include(if: $includeProfile) {
      totalCount
    }
    contributionsCollection @include(if: $includeProfile) {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            weekday
            contributionCount
            contributionLevel
          }
        }
      }
    }
    repositories(first: 100, after: $cursor, privacy: PUBLIC, ownerAffiliations: [OWNER]) {
      totalCount
      nodes {
        stargazerCount
      }
      pageInfo {
        hasNextPage
        endCursor
      }
    }
  }
}
"""


def fetch_profile(token, username):
    cursor = None
    stars = 0

    while True:
        request = Request(
            GRAPHQL_URL,
            data=json.dumps({
                "query": QUERY,
                "variables": {
                    "login": username,
                    "cursor": cursor,
                    "includeProfile": cursor is None,
                },
            }).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "github-profile-stats",
            },
        )
        try:
            with urlopen(request, timeout=30) as response:
                result = json.load(response)
        except (URLError, TimeoutError, ValueError) as exc:
            raise RuntimeError(f"GitHub GraphQL request failed: {exc}") from exc

        if result.get("errors"):
            messages = ", ".join(error["message"] for error in result["errors"])
            raise RuntimeError(f"GitHub GraphQL returned errors: {messages}")

        user = result["data"]["user"]
        if user is None:
            raise RuntimeError(f"GitHub user {username!r} was not found")
        repositories = user["repositories"]
        if cursor is None:
            public_repos = repositories["totalCount"]
            followers = user["followers"]["totalCount"]
            calendar = user["contributionsCollection"]["contributionCalendar"]
        stars += sum(repo["stargazerCount"] for repo in repositories["nodes"])

        page_info = repositories["pageInfo"]
        if not page_info["hasNextPage"]:
            return public_repos, stars, followers, calendar
        next_cursor = page_info["endCursor"]
        if not next_cursor or next_cursor == cursor:
            raise RuntimeError("GitHub did not advance the repository cursor")
        cursor = next_cursor


def svg_card(title, height, content):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="850" height="{height}"
     viewBox="0 0 850 {height}" role="img" aria-labelledby="title">
  <title id="title">{title}</title>
  <rect x="1" y="1" width="848" height="{height - 2}" rx="12"
        fill="{BACKGROUND}" stroke="{BORDER}"/>
  <g font-family="Segoe UI, Arial, sans-serif">
    <text x="25" y="37" font-size="20" font-weight="600" fill="{TEAL}">{title}</text>
{content}
  </g>
</svg>
"""


def generate_stats(public_repos, stars, followers, calendar):
    metrics = (
        ("Public repositories", public_repos),
        ("Stars received", stars),
        ("Followers", followers),
        ("Contributions · past year", calendar["totalContributions"]),
    )
    content = []
    for index, (label, value) in enumerate(metrics):
        x = 25 + 205 * index
        content.append(
            f'    <text x="{x}" y="88" font-size="28" font-weight="600" fill="{TEXT}">{value:,}</text>\n'
            f'    <text x="{x}" y="113" font-size="13" fill="{MUTED}">{label}</text>'
        )
    return svg_card("GitHub Statistics", 140, "\n".join(content))


def generate_heatmap(calendar):
    weeks = calendar["weeks"]
    contributions = calendar["totalContributions"]
    content = [
        f'    <text x="25" y="59" font-size="13" fill="{MUTED}">'
        f'{contributions:,} contributions in the last year</text>',
    ]
    for weekday, label in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        content.append(
            f'    <text x="25" y="{101 + weekday * 17}" font-size="10" fill="{MUTED}">{label}</text>'
        )

    step = min(15, 770 / max(1, len(weeks)))
    for week_index, week in enumerate(weeks):
        x = 55 + week_index * step
        for day in week["contributionDays"]:
            y = 90 + day["weekday"] * 17
            color = HEATMAP_COLORS[LEVELS[day["contributionLevel"]]]
            date = escape(day["date"])
            count = day["contributionCount"]
            content.append(
                f'    <rect x="{x:.2f}" y="{y}" width="{step - 3:.2f}" height="14" rx="3" fill="{color}">\n'
                f'      <title>{date}: {count:,} contributions</title>\n'
                "    </rect>"
            )

    content.append(f'    <text x="688" y="225" font-size="11" fill="{MUTED}">Less</text>')
    for index, color in enumerate(HEATMAP_COLORS):
        content.append(
            f'    <rect x="{718 + index * 16}" y="215" width="12" height="12" rx="2" fill="{color}"/>'
        )
    content.append(f'    <text x="799" y="225" font-size="11" fill="{MUTED}">More</text>')
    return svg_card("Contribution Activity", 245, "\n".join(content))


def main():
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        raise RuntimeError("Set GITHUB_TOKEN to query the GitHub GraphQL API")
    username = os.environ.get("PROFILE_USERNAME", "Yasirkhan3806")
    public_repos, stars, followers, calendar = fetch_profile(token, username)
    stats_svg = generate_stats(public_repos, stars, followers, calendar)
    heatmap_svg = generate_heatmap(calendar)

    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "stats.svg").write_text(stats_svg, encoding="utf-8", newline="\n")
    (OUTPUT / "heatmap.svg").write_text(heatmap_svg, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        raise SystemExit(str(error)) from None
