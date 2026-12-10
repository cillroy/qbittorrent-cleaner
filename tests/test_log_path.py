"""Tests for adding the content path to deletion log lines."""
import os
import tempfile
import unittest
from unittest.mock import Mock

import yaml

from cleaner import Cleaner, torrent_content_path, with_path


class ContentPathTests(unittest.TestCase):
    def test_prefers_content_path(self):
        t = {
            "name": "Show.S01E01.mkv",
            "content_path": r"D:\Media\TV\Show\Show.S01E01.mkv",
            "save_path": r"D:\Media\TV\Show",
        }
        self.assertEqual(
            torrent_content_path(t), r"D:\Media\TV\Show\Show.S01E01.mkv"
        )

    def test_falls_back_to_save_path_plus_name_windows(self):
        t = {"name": "Show S01", "save_path": "D:\\Media\\TV\\"}
        self.assertEqual(torrent_content_path(t), "D:\\Media\\TV\\Show S01")

    def test_falls_back_to_save_path_plus_name_forward_slash(self):
        t = {"name": "Movie", "save_path": "/data/movies/"}
        self.assertEqual(torrent_content_path(t), "/data/movies/Movie")

    def test_missing_paths(self):
        self.assertEqual(torrent_content_path({"name": "x"}), "")
        self.assertEqual(torrent_content_path(None), "")
        self.assertEqual(with_path("Deleted: x via rule r", {"name": "x"}),
                         "Deleted: x via rule r")

    def test_with_path_appends(self):
        t = {"name": "x", "content_path": "/data/x"}
        self.assertEqual(
            with_path("Deleted: x via rule r", t),
            "Deleted: x via rule r | path: /data/x",
        )


class RunLogTests(unittest.TestCase):
    def _run(self, dry_run):
        tmp = tempfile.mkdtemp()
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

        client = Mock()
        client.get_torrents.return_value = [{
            "hash": "abc",
            "category": "tv",
            "name": "Show.S01E01.mkv",
            "content_path": r"D:\Media\TV\Show\Show.S01E01.mkv",
            "save_path": r"D:\Media\TV\Show",
            "progress": 1.0,
            "tags": "",
        }]

        def reload_config():
            with open(path, "r", encoding="utf-8") as fh:
                cleaner.config = yaml.safe_load(fh)
            cleaner.client = client

        cleaner.reload_config = reload_config
        cleaner.run(source="test")
        return logs, client

    def test_deleted_line_includes_path(self):
        from unittest.mock import patch
        with patch("schedule.record_run"), patch("cleaner.record_cleanup_result"):
            logs, client = self._run(dry_run=False)
        client.delete.assert_called_once_with("abc", True)
        self.assertIn(
            r"Deleted: Show.S01E01.mkv via rule r1 | path: D:\Media\TV\Show\Show.S01E01.mkv",
            logs,
        )

    def test_would_delete_line_includes_path(self):
        from unittest.mock import patch
        with patch("schedule.record_run"), patch("cleaner.record_cleanup_result"):
            logs, client = self._run(dry_run=True)
        client.delete.assert_not_called()
        self.assertIn(
            r"Would delete: Show.S01E01.mkv via rule r1 | path: D:\Media\TV\Show\Show.S01E01.mkv",
            logs,
        )


if __name__ == "__main__":
    unittest.main()
