"""Preview OKRs offline or create the missing issues in the project repository."""

import argparse
import json
import re
import subprocess
from pathlib import Path

REPO = "Jaydenthq/FindMyNTU"
BASE = f"https://github.com/{REPO}/blob/main/"


def objectives(markdown):
    result = {}
    for part in re.split(r"^## ", markdown, flags=re.MULTILINE)[1:]:
        heading, _, body = part.partition("\n")
        match = re.fullmatch(r"O([123]) (.+)", heading)
        if not match:
            continue
        number, title = match.groups()
        key = f"[Pilot OKR {number}]"
        results = re.findall(r"^- \[[ xX]\] \*\*KR (\d+\.\d+)\*\*", body, re.MULTILINE)
        if key in result or results != [f"{number}.{i}" for i in range(1, 4)]:
            raise ValueError(f"Expected one objective with three results for {key}")
        body = re.sub(r"\]\((?=[a-zA-Z])(?!(?:http|https)://)", "](" + BASE, body)
        result[key] = (
            f"{key} {title}",
            f"[Pilot scorecard]({BASE}OKRs.md) · [Contribute]({BASE}README.md#review-video-09)\n\n"
            + body.strip()
            + "\n\nPost check-ins with the KR number, measurement, sample size, "
            "evidence link and next blocker. Share aggregate results only.",
        )
    if len(result) != 3:
        raise ValueError("Expected three pilot objectives")
    return result


def create_missing(plan):
    # Include closed issues so re-running never reopens completed work.
    existing = subprocess.check_output(
        [
            "gh",
            "api",
            "--paginate",
            f"repos/{REPO}/issues?state=all&per_page=100",
            "--jq",
            ".[] | select(.pull_request == null) | .title",
        ],
        text=True,
    ).splitlines()
    for key, (title, body) in plan.items():
        if any(previous.startswith(key) for previous in existing):
            print("Already tracked", key)
            continue
        response = subprocess.check_output(
            ["gh", "api", "--method", "POST", f"repos/{REPO}/issues", "--input", "-"],
            text=True,
            input=json.dumps({"title": title, "body": body}),
        )
        print(json.loads(response)["html_url"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--create", action="store_true")
    args = parser.parse_args()
    plan = objectives(Path("OKRs.md").read_text(encoding="utf-8"))
    if args.create:
        create_missing(plan)
    else:
        for heading, description in plan.values():
            print(heading, description, sep="\n\n", end="\n\n")
