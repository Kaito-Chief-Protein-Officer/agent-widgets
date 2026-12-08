import os
import tempfile
import unittest
import urllib.parse
from datetime import datetime, timezone
from unittest.mock import patch

import collect

NOW = 1_800_000_000
DAY = 86400


def zulu(epoch):
    return datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class MergedPrTests(unittest.TestCase):
    def setUp(self):
        self.merges = {}
        self.ranges = []
        self.partial = False
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name, value in (
            ("PR_HISTORY_FILE", os.path.join(folder.name, "pr-history.json")),
            ("get_json", self.github),
            ("warn", lambda message: None),
        ):
            patcher = patch.object(collect, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def github(self, url, headers):
        """Search as GitHub does it: inclusive range, paged, 1,000 results at most."""
        params = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        bounds = params["q"][0].split("merged:")[1].split("..")
        start, end = (collect.zulu_to_epoch(bound) for bound in bounds)
        page, size = int(params["page"][0]), int(params["per_page"][0])
        if page == 1:
            self.ranges.append((start, end))
        hits = sorted((pr, at) for pr, at in self.merges.items() if start <= at <= end)
        served = hits[:1000][(page - 1) * size : page * size]
        return {
            "total_count": len(hits),
            "incomplete_results": self.partial,
            "items": [{"id": pr, "pull_request": {"merged_at": zulu(at)}} for pr, at in served],
        }

    def test_a_week_past_the_search_limit_is_read_in_full(self):
        self.merges = {pr: NOW - pr * 240 for pr in range(2500)}
        self.assertEqual(len(collect.merged_prs({}, NOW)), 2500)

    def test_later_polls_read_only_the_overlap_and_keep_older_merges(self):
        self.merges = {1: NOW - 5 * DAY, 2: NOW - 60}
        collect.merged_prs({}, NOW)
        self.merges = {2: NOW - 60, 3: NOW + 100}
        self.ranges.clear()

        merged = collect.merged_prs({}, NOW + 180)

        self.assertEqual(self.ranges, [(NOW - DAY, NOW + 180)])
        self.assertEqual(merged, {"1": NOW - 5 * DAY, "2": NOW - 60, "3": NOW + 100})

    def test_a_partial_list_is_read_again(self):
        self.partial = True
        collect.merged_prs({}, NOW)
        self.partial = False
        self.ranges.clear()

        collect.merged_prs({}, NOW + 180)

        self.assertEqual(self.ranges, [(NOW + 180 - 8 * DAY, NOW + 180)])

    def test_a_longer_window_reads_the_days_the_history_lacks(self):
        collect.merged_prs({}, NOW)
        self.ranges.clear()

        with patch.object(collect, "PR_WINDOW_DAYS", 14):
            collect.merged_prs({}, NOW + 180)

        self.assertEqual(self.ranges, [(NOW + 180 - 15 * DAY, NOW + 180)])


if __name__ == "__main__":
    unittest.main()
