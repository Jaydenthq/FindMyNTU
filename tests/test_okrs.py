import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from pilot_issues import BASE, create_missing, objectives


class PilotIssues(unittest.TestCase):
    def setUp(self):
        self.plan = objectives((ROOT / "OKRs.md").read_text(encoding="utf-8"))

    def test_objectives(self):
        self.assertEqual(len(self.plan), 3)
        for _, body in self.plan.values():
            self.assertEqual(body.count("**KR "), 3)
            self.assertNotIn("](outputs/", body)
        self.assertIn(BASE + "README.md#review-video-09", self.plan["[Pilot OKR 2]"][1])
        with self.assertRaises(ValueError):
            objectives("## O1 No results")

    @patch("pilot_issues.subprocess.check_output")
    def test_create_missing(self, gh):
        gh.side_effect = [
            "[Pilot OKR 1] Updated\n[Pilot OKR 3] Completed",
            '{"html_url":"test issue"}',
        ]
        create_missing(self.plan)
        self.assertEqual(gh.call_count, 2)
        self.assertIn("state=all", gh.call_args_list[0].args[0][3])
        issue = json.loads(gh.call_args.kwargs["input"])
        self.assertEqual(issue["title"], self.plan["[Pilot OKR 2]"][0])

    @patch("pilot_issues.subprocess.check_output")
    def test_second_run(self, gh):
        gh.return_value = "\n".join(title for title, _ in self.plan.values())
        create_missing(self.plan)
        gh.assert_called_once()
