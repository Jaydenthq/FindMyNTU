"""Allow only public code, configuration, documentation and reviewed reports."""

import json
import re
import subprocess
import sys

NOTEBOOK = "notebooks/FindMyNTU-pilot.ipynb"
ALLOWED = re.compile(
    r"(?:\.github/ISSUE_TEMPLATE/scene-review\.yml|[\w.-]+\.(?:yaml|py|md)|"
    r"scripts/pilot_inbox\.html|Start-Here\.cmd|\.gitignore|requirements[\w-]*\.txt|(?:scripts|src|tests)/[\w/.-]+\.py|"
    r"outputs/(?:metadata_manifest.csv|segments.csv|reports/[\w.-]+\.txt))"
)


def clean_notebook(content):
    book = json.loads(content)
    if book.get("nbformat") != 4 or not book.get("cells"):
        return False
    if set(book.get("metadata", {})) - {"colab", "kernelspec"}:
        return False
    if re.search(
        r"drive\.google\.com|googleusercontent\.com|(?:image|audio|video)/|@gmail\.com|github_pat_|gh[pousr]_[a-z0-9]{20}|BEGIN [A-Z ]*PRIVATE KEY",
        content,
        re.IGNORECASE,
    ):
        return False
    for cell in book["cells"]:
        if cell.get("cell_type") not in {"markdown", "code"}:
            return False
        if (
            cell.get("outputs")
            or cell.get("execution_count") is not None
            or cell.get("attachments")
            or cell.get("metadata")
        ):
            return False
    return True


def main():
    paths = (
        subprocess.check_output(["git", "diff", "--cached", "--name-only", "-z"])
        .decode()
        .split("\0")
    )
    blocked = [p for p in paths if p and not (p == NOTEBOOK or ALLOWED.fullmatch(p))]
    if NOTEBOOK in paths:
        staged = subprocess.run(
            ["git", "show", ":" + NOTEBOOK], check=False, capture_output=True, text=True
        )
        if staged.returncode == 0 and not clean_notebook(staged.stdout):
            blocked.append(NOTEBOOK)
    if blocked:
        sys.exit(f"Review staged files. Blocked: {blocked}")


if __name__ == "__main__":
    main()
