"""Tests for VERSION parsing / comparison used by update checks."""
import unittest

from version import normalize_version, version_tuple


class VersionTests(unittest.TestCase):
    def test_normalize_strips_v_prefix(self):
        self.assertEqual(normalize_version("v1.0.14"), "1.0.14")
        self.assertEqual(normalize_version("1.0.14"), "1.0.14")

    def test_tuple_pads_to_three_parts(self):
        self.assertEqual(version_tuple("1.2"), (1, 2, 0))
        self.assertEqual(version_tuple("1"), (1, 0, 0))

    def test_pipeline_build_id_as_patch_orders_correctly(self):
        # Pipeline stamps major.minor.<Build.BuildId> so older 3-part comparators
        # (and current installs on 1.0.14) still see a newer release.
        self.assertLess(version_tuple("1.0.14"), version_tuple("1.0.849"))
        self.assertLess(version_tuple("1.0.849"), version_tuple("1.0.850"))
        self.assertGreater(version_tuple("1.0.849"), version_tuple("1.0.14"))

    def test_four_part_versions_still_compare(self):
        self.assertLess(version_tuple("1.0.14"), version_tuple("1.0.14.42"))
        self.assertLess(version_tuple("1.0.14.42"), version_tuple("1.0.14.100"))
        # Important: a 4th segment alone is invisible to old [:3] comparators.
        self.assertEqual(version_tuple("1.0.14.849")[:3], version_tuple("1.0.14"))


if __name__ == "__main__":
    unittest.main()
