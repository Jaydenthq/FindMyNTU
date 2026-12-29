"""Allow only project code and intended public reports in the index."""

import re
import subprocess
import sys

paths = (
    subprocess.check_output(["git", "diff", "--cached", "--name-only", "-z"])
    .decode()
    .split("\0")
)
allowed = r"(?:\.github/ISSUE_TEMPLATE/scene-review\.yml|[\w.-]+\.(?:yaml|py|md)|\.gitignore|requirements[\w-]*\.txt|(?:scripts|src|tests)/[\w/.-]+\.py|outputs/(?:metadata_manifest.csv|segments.csv|reports/[\w.-]+\.txt))"
blocked = [p for p in paths if p and not re.fullmatch(allowed, p)]
if blocked:
    sys.exit(f"Review staged files. Blocked: {blocked}")
