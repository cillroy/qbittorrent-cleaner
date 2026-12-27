"""Tests for torrent size on deletion log lines and dashboard space-freed stats."""
import os
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import yaml

# web.py reads rules.yaml at import; CI checkouts have none, so use the shipped example.
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_RULES = os.path.join(_ROOT, "rules.yaml")
_CREATED_RULES = False
if not os.path.exists(_RULES):
    shutil.copyfile(os.path.join(_ROOT, "rules.example.yaml"), _RULES)
    _CREATED_RULES = True
try:
    import web
finally:
    if _CREATED_RULES:
        os.remove(_RULES)

from cleaner import Cleaner, format_size, torrent_size_bytes, with_size
import web


class SizeFormatTests(unittest.TestCase):
    def test_format_size(self):
        self.assertEqual(format_size(0), "0 B")
        self.assertEqual(format_size(512), "512 B")
        self.assertEqual(format_size(int(1.42 * 1024 ** 3)), "1.42 GB")
        self.assertEqual(format_size(5 * 1024 ** 2), "5.00 MB")

    def test_torrent_size_prefers_size_then_total_size(self):
        self.assertEqual(torrent_size_bytes({"size": 10, "total_size": 20}), 10)
        self.assertEqual(torrent_size_bytes({"total_size": 20}), 20)
        self.assertIsNone(torrent_size_bytes({"name": "x"}))
        self.assertIsNone(torrent_size_bytes(None))

    def test_with_size_without_size_is_unchanged(self):
        self.assertEqual(with_size("Deleted: x", {"name": "x"}), "Deleted: x")


class RunLogSizeTests(unittest.TestCase):
    def _run(self, dry_run, size=None):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        cfg = {
            "qbittorrent": {"url": "http://127.0.0.1:1"},
            "cleanup": {"dry_run": dry_run, "max_deletes_per_run": 20},
            "rules": [{
                "name": "r1",
                "match": {"category_in": ["tv"], "last_activity_hours_gte": 0},
                "action": {"delete_torrent": True, "delete_files": True},
            }],
        }
        path = os.path.join(tmp, "rules.yaml")
        with open(path, "w", encoding="utf-8") as fh:
            yaml.safe_dump(cfg, fh)
        logs = []
        cleaner = Cleaner.__new__(Cleaner)
        cleaner.logger = logs.append
        cleaner.schedule_logger = logs.append
        cleaner.notifier = None
        cleaner.config_path = path
        cleaner.config = None
        cleaner.client = None
        torrent = {
            "hash": "abc",
            "name": "Show.S01E01.mkv",
            "category": "tv",
            "content_path": r"D:\Media\TV\Show\Show.S01E01.mkv",
            "progress": 1.0,
            "tags": "",
        }
        if size is not None:
            torrent["size"] = size
        client = Mock()
        client.get_torrents.return_value = [torrent]

        def reload_config():
            with open(path, "r", encoding="utf-8") as fh:
                cleaner.config = yaml.safe_load(fh)
            cleaner.client = client

        cleaner.reload_config = reload_config
        with patch("schedule.record_run"), patch("cleaner.record_cleanup_result"):
            cleaner.run(source="test")
        return logs

    def test_deleted_line_includes_path_and_size(self):
        logs = self._run(False, size=int(1.42 * 1024 ** 3))
        self.assertIn(
            r"Deleted: Show.S01E01.mkv via rule r1 | path: D:\Media\TV\Show\Show.S01E01.mkv | size: 1.42 GB",
            logs,
        )

    def test_would_delete_line_includes_size(self):
        logs = self._run(True, size=750 * 1024 ** 2)
        self.assertIn(
            r"Would delete: Show.S01E01.mkv via rule r1 | path: D:\Media\TV\Show\Show.S01E01.mkv | size: 750.00 MB",
            logs,
        )

    def test_no_size_keeps_previous_format(self):
        logs = self._run(False)
        self.assertIn(
            r"Deleted: Show.S01E01.mkv via rule r1 | path: D:\Media\TV\Show\Show.S01E01.mkv",
            logs,
        )


class ParseLoggedSizeTests(unittest.TestCase):
    def test_parse(self):
        line = r"2026-12-11 06:57:13,159 [INFO] Deleted: X via rule r | path: E:\T\X | size: 1.42 GB"
        self.assertEqual(web.parse_logged_size(line), int(round(1.42 * 1024 ** 3)))
        self.assertEqual(web.parse_logged_size("Deleted: X | size: 512 B"), 512)
        self.assertIsNone(web.parse_logged_size("Deleted: X via rule r | path: E:\\T\\X"))


class ParseLoggedDriveTests(unittest.TestCase):
    def test_windows_drive_letter(self):
        line = r"Deleted: X via rule r | path: d:\Media\TV\X | size: 1.42 GB"
        self.assertEqual(web.parse_logged_path(line), r"d:\Media\TV\X")
        self.assertEqual(web.parse_logged_drive(line), "D:")

    def test_forward_slash_and_unc(self):
        self.assertEqual(web.drive_from_path("E:/T/X"), "E:")
        self.assertEqual(
            web.drive_from_path(r"\\nas\media\TV\X"), r"\\nas\media"
        )

    def test_missing_path_and_unix(self):
        self.assertIsNone(web.parse_logged_drive("Deleted: X via rule r | size: 1.00 GB"))
        self.assertEqual(web.drive_from_path("/data/movies/X"), "Other")


class DeletionStatsSizeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        now = datetime.now()
        fmt = "%Y-%m-%d %H:%M:%S,%f"
        old = (now - timedelta(days=3)).strftime(fmt)[:-3]
        recent = (now - timedelta(hours=2)).strftime(fmt)[:-3]
        lines = [
            f"{old} [INFO] Deleted: Old.One via rule r | path: E:\\T\\Old.One",
            f"{old} [INFO] Cleanup run finished: 1 torrent(s) deleted (source=service)",
            f"{recent} [INFO] Deleted: New.One via rule r | path: E:\\T\\New.One | size: 1.00 GB",
            f"{recent} [INFO] Deleted: New.Two via rule r | path: E:\\T\\New.Two | size: 512.00 MB",
            f"{recent} [INFO] Would delete: Dry via rule r | path: E:\\T\\Dry | size: 9.00 GB",
        ]
        with open(os.path.join(self.tmp, "qb-cleaner.log"), "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        self.recent_date = (now - timedelta(hours=2))

    def test_stats_sum_known_sizes_only(self):
        with patch.object(web, "ACTIONS_LOG_DIR", self.tmp), \
                patch.object(web, "BASE_DIR", self.tmp):
            stats = web.get_deletion_stats()
        self.assertEqual(stats["last_24h"], 2)
        self.assertEqual(stats["last_30d"], 3)
        self.assertEqual(stats["total"], 3)
        self.assertEqual(stats["sized_total"], 2)
        self.assertEqual(stats["freed_24h"], int(1.5 * 1024 ** 3))
        self.assertEqual(stats["freed_24h_text"], "1.50 GB")
        self.assertEqual(stats["freed_total_text"], "1.50 GB")
        self.assertEqual(
            stats["size_tracked_since"], self.recent_date.strftime("%b %d, %Y")
        )
        trend = stats["freed_trend"]
        self.assertTrue(trend["has_data"])
        self.assertEqual(trend["days"], 30)
        self.assertEqual(len(trend["labels"]), 30)
        self.assertEqual(len(trend["freed"]), 30)
        self.assertEqual(sum(trend["freed"]), int(1.5 * 1024 ** 3))
        self.assertEqual(trend["cumulative_freed"][-1], int(1.5 * 1024 ** 3))
        self.assertEqual(sum(trend["deletions"]), 3)
        self.assertEqual(len(trend["drives"]), 1)
        self.assertEqual(trend["drives"][0]["drive"], "E:")
        self.assertEqual(trend["drives"][0]["total"], int(1.5 * 1024 ** 3))
        self.assertEqual(sum(trend["drives"][0]["freed"]), int(1.5 * 1024 ** 3))

    def test_freed_trend_buckets_by_day(self):
        now = datetime.now()
        fmt = "%Y-%m-%d %H:%M:%S,%f"
        day_a = (now - timedelta(days=5)).strftime(fmt)[:-3]
        day_b = (now - timedelta(days=2)).strftime(fmt)[:-3]
        lines = [
            f"{day_a} [INFO] Deleted: A via rule r | path: E:\\T\\A | size: 1.00 GB",
            f"{day_a} [INFO] Deleted: B via rule r | path: E:\\T\\B | size: 512.00 MB",
            f"{day_b} [INFO] Deleted: C via rule r | path: E:\\T\\C | size: 2.00 GB",
        ]
        with open(os.path.join(self.tmp, "qb-cleaner.log"), "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        with patch.object(web, "ACTIONS_LOG_DIR", self.tmp), \
                patch.object(web, "BASE_DIR", self.tmp):
            trend = web.get_deletion_stats()["freed_trend"]
        today = now.date()
        idx_a = 30 - 1 - 5
        idx_b = 30 - 1 - 2
        self.assertEqual(trend["freed"][idx_a], int(1.5 * 1024 ** 3))
        self.assertEqual(trend["deletions"][idx_a], 2)
        self.assertEqual(trend["freed"][idx_b], int(2 * 1024 ** 3))
        self.assertEqual(trend["deletions"][idx_b], 1)
        self.assertEqual(trend["cumulative_freed"][idx_a], int(1.5 * 1024 ** 3))
        self.assertEqual(trend["cumulative_freed"][idx_b], int(3.5 * 1024 ** 3))
        self.assertEqual(trend["cumulative_freed"][-1], int(3.5 * 1024 ** 3))
        self.assertEqual(trend["labels"][-1], today.strftime("%b %d"))
        self.assertEqual(len(trend["drives"]), 1)
        self.assertEqual(trend["drives"][0]["drive"], "E:")

    def test_freed_trend_splits_by_drive(self):
        now = datetime.now()
        fmt = "%Y-%m-%d %H:%M:%S,%f"
        day_a = (now - timedelta(days=4)).strftime(fmt)[:-3]
        day_b = (now - timedelta(days=1)).strftime(fmt)[:-3]
        lines = [
            f"{day_a} [INFO] Deleted: A via rule r | path: D:\\Media\\A | size: 1.00 GB",
            f"{day_a} [INFO] Deleted: B via rule r | path: E:\\T\\B | size: 512.00 MB",
            f"{day_b} [INFO] Deleted: C via rule r | path: d:/Media/C | size: 2.00 GB",
            f"{day_b} [INFO] Deleted: D via rule r | path: /data/D | size: 256.00 MB",
            f"{day_b} [INFO] Deleted: E via rule r | size: 128.00 MB",
        ]
        with open(os.path.join(self.tmp, "qb-cleaner.log"), "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        with patch.object(web, "ACTIONS_LOG_DIR", self.tmp), \
                patch.object(web, "BASE_DIR", self.tmp):
            trend = web.get_deletion_stats()["freed_trend"]
        idx_a = 30 - 1 - 4
        idx_b = 30 - 1 - 1
        by_drive = {item["drive"]: item for item in trend["drives"]}
        self.assertEqual(list(by_drive), ["D:", "E:", "Other", "Unknown"])
        self.assertEqual(by_drive["D:"]["freed"][idx_a], int(1 * 1024 ** 3))
        self.assertEqual(by_drive["D:"]["freed"][idx_b], int(2 * 1024 ** 3))
        self.assertEqual(by_drive["E:"]["freed"][idx_a], int(0.5 * 1024 ** 3))
        self.assertEqual(by_drive["Other"]["freed"][idx_b], int(0.25 * 1024 ** 3))
        self.assertEqual(by_drive["Unknown"]["freed"][idx_b], int(0.125 * 1024 ** 3))
        self.assertEqual(trend["freed"][idx_a], int(1.5 * 1024 ** 3))
        self.assertEqual(
            trend["freed"][idx_b],
            int(2 * 1024 ** 3) + int(0.25 * 1024 ** 3) + int(0.125 * 1024 ** 3),
        )
        self.assertEqual(by_drive["D:"]["cumulative_freed"][-1], int(3 * 1024 ** 3))
        self.assertEqual(by_drive["D:"]["total_text"], "3.00 GB")

    def test_no_logs_returns_empty_stats(self):
        empty = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, empty, True)
        with patch.object(web, "ACTIONS_LOG_DIR", empty), \
                patch.object(web, "BASE_DIR", empty):
            stats = web.get_deletion_stats()
        self.assertEqual(stats["last_24h"], 0)
        self.assertIsNone(stats["size_tracked_since"])
        self.assertEqual(stats["freed_total_text"], "0 B")
        self.assertFalse(stats["freed_trend"]["has_data"])
        self.assertEqual(stats["freed_trend"]["days"], 30)
        self.assertEqual(sum(stats["freed_trend"]["freed"]), 0)
        self.assertEqual(stats["freed_trend"]["drives"], [])


if __name__ == "__main__":
    unittest.main()