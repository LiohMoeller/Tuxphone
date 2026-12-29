"""Test the real daily guard against paginated API fixtures."""
import contextlib
import datetime as dt
import io
import unittest
from unittest.mock import patch

import daily_release_guard as guard

NOW = dt.datetime(2026, 12, 29, 14, tzinfo=dt.timezone.utc)


def pr(number, days=0, draft=True):
    return {"number": number, "updated_at": (NOW - dt.timedelta(days=days)).isoformat(), "draft": draft}


def run(number, path, branch="main", event="push"):
    return {"id": number, "path": path, "head_branch": branch, "event": event}


def response(prs=(), runs=()):
    def fetch(repo, path):
        if path.startswith("pulls?"):
            return [list(prs)]
        items = list(runs) if "status=in_progress&" in path else []
        return [{"total_count": len(items), "workflow_runs": items}]
    return fetch


class GuardTests(unittest.TestCase):
    def check(self, prs=(), runs=()):
        return guard.blockers("owner/repo", 1, NOW, response(prs, runs))

    def test_idle_and_stale_open_pr(self):
        active, stale = self.check([pr(10, days=4)], [run(1, guard.PREVIEW)])
        self.assertFalse(active)
        self.assertIn("#10", stale[0])

    def test_recent_open_draft_and_ready(self):
        active, _ = self.check([pr(60), pr(61, days=1, draft=False)])
        self.assertEqual(len(active), 2)

    def test_active_production_broker_and_qualification(self):
        active, _ = self.check([pr(10, days=4)], [
            run(1, guard.PREVIEW), run(2, guard.PREVIEW),
            run(3, guard.BROKER, event="issues"),
            run(4, guard.QUALIFICATION, "fix", "pull_request"),
            run(5, guard.PREVIEW, "other"),
            run(6, ".github/workflows/docs.yml")])
        self.assertEqual(len(active), 3)

    def test_paginated_results(self):
        def fetch(repo, path):
            if path.startswith("pulls?"):
                return [[pr(10, days=4)], [pr(60)]]
            items = [run(1, guard.PREVIEW), run(2, guard.BROKER)]
            if "status=queued&" in path:
                return [{"total_count": 2, "workflow_runs": items[:1]},
                        {"total_count": 2, "workflow_runs": items[1:]}]
            return [{"total_count": 0, "workflow_runs": []}]
        active, stale = guard.blockers("owner/repo", 1, NOW, fetch)
        self.assertEqual(len(active), 2)
        self.assertEqual(len(stale), 1)

    def test_api_failure_and_incomplete_listing_defer(self):
        for failure in (OSError("api unavailable"), ValueError("incomplete pages")):
            with patch.dict("os.environ", {"GITHUB_REPOSITORY": "owner/repo", "GITHUB_RUN_ID": "1"}), patch.object(guard, "blockers", side_effect=failure), contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
                guard.main()
                self.assertEqual(out.getvalue().strip(), "false")
        def incomplete(repo, path):
            return [[]] if path.startswith("pulls?") else [{"total_count": 2, "workflow_runs": []}]
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            guard.blockers("owner/repo", 1, NOW, incomplete)


if __name__ == "__main__":
    unittest.main()
