#!/usr/bin/env python3
"""Tests for the scan tree-based path filter."""

import unittest

from plaso.filters import path_filter

from tests.filters import test_lib


class PathFilterScanTreeTest(test_lib.FilterTestCase):
    """Tests for the path filter scan tree."""

    # pylint: disable=protected-access

    def testInitialize(self):
        """Tests the initialize function."""
        scan_tree = path_filter.PathFilterScanTree([])
        self.assertIsNone(scan_tree._root_node)

        paths = [
            "HKEY_CURRENT_USER\\Software\\WinRAR\\ArcHistory",
            "HKEY_CURRENT_USER\\Software\\WinRAR\\DialogEditHistory\\ArcName",
            "HKEY_CURRENT_USER\\Software\\WinRAR\\DialogEditHistory\\ExtrPath",
            (
                "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\"
                "Explorer\\UserAssist\\{FA99DFC7-6AC2-453A-A5E2-5E2AFF4507BD}"
            ),
            (
                "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\"
                "Explorer\\UserAssist\\{F4E57C4B-2036-45F0-A9AB-443BCFE33D9F}"
            ),
            (
                "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\"
                "Explorer\\UserAssist\\{F2A1CB5A-E3CC-4A2E-AF9D-505A7009D442}"
            ),
            (
                "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\"
                "Explorer\\UserAssist\\{CEBFF5CD-ACE2-4F4F-9178-9926F41749EA}"
            ),
            (
                "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\"
                "Explorer\\UserAssist\\{CAA59E3C-4792-41A5-9909-6A6A8D32490E}"
            ),
            (
                "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\"
                "Explorer\\UserAssist\\{B267E3AD-A825-4A09-82B9-EEC22AA3B847}"
            ),
            (
                "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\"
                "Explorer\\UserAssist\\{A3D53349-6E61-4557-8FC7-0028EDCEEBF6}"
            ),
            (
                "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\"
                "Explorer\\UserAssist\\{9E04CAB2-CC14-11DF-BB8C-A2F1DED72085}"
            ),
            (
                "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\"
                "Explorer\\UserAssist\\{75048700-EF1F-11D0-9888-006097DEACF9}"
            ),
            (
                "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\"
                "Explorer\\UserAssist\\{5E6AB780-7743-11CF-A12B-00AA004AE837}"
            ),
            (
                "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\"
                "Explorer\\UserAssist\\{0D6D4F41-2994-4BA0-8FEF-620E43CD2812}"
            ),
            (
                "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\"
                "Explorer\\UserAssist\\{BCB48336-4DDD-48FF-BB0B-D3190DACB3E2}"
            ),
            "HKEY_CURRENT_USER\\Software\\Microsoft\\Internet Explorer\\TypedURLs",
            (
                "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\"
                "Explorer\\TypedPaths"
            ),
            (
                "HKEY_LOCAL_MACHINE\\System\\CurrentControlSet\\Control\\"
                "Session Manager\\AppCompatibility"
            ),
            (
                "HKEY_LOCAL_MACHINE\\System\\CurrentControlSet\\Control\\"
                "Session Manager\\AppCompatCache"
            ),
            "HKEY_LOCAL_MACHINE\\Software\\Microsoft\\Windows NT\\CurrentVersion",
            "HKEY_LOCAL_MACHINE\\SAM\\Domains\\Account\\Users",
            (
                "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\"
                "Internet Settings\\Lockdown_Zones"
            ),
            (
                "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\"
                "Internet Settings\\Zones"
            ),
            (
                "HKEY_LOCAL_MACHINE\\Software\\Microsoft\\Windows\\CurrentVersion\\"
                "Internet Settings\\Lockdown_Zones"
            ),
            (
                "HKEY_LOCAL_MACHINE\\Software\\Microsoft\\Windows\\CurrentVersion\\"
                "Internet Settings\\Zones"
            ),
        ]

        scan_tree = path_filter.PathFilterScanTree(paths, path_segment_separator="\\")
        self.assertIsNotNone(scan_tree._root_node)

        path = "HKEY_LOCAL_MACHINE\\System\\CurrentControlSet\\Control\\Windows"
        self.assertFalse(scan_tree.CheckPath(path))

        path = (
            "HKEY_LOCAL_MACHINE\\System\\CurrentControlSet\\Control\\"
            "Session Manager\\AppCompatCache"
        )
        self.assertTrue(scan_tree.CheckPath(path))

        path = (
            "HKEY_LOCAL_MACHINE\\SYSTEM\\CurrentControlSet\\Control\\"
            "Session Manager\\AppCompatCache"
        )
        self.assertFalse(scan_tree.CheckPath(path))

        path = (
            "HKEY_LOCAL_MACHINE/System/CurrentControlSet/Control/"
            "Session Manager/AppCompatCache"
        )
        self.assertTrue(scan_tree.CheckPath(path, path_segment_separator="/"))

        scan_tree = path_filter.PathFilterScanTree(
            paths, case_sensitive=False, path_segment_separator="\\"
        )
        self.assertIsNotNone(scan_tree._root_node)

        path = "HKEY_LOCAL_MACHINE\\System\\CurrentControlSet\\Control\\Windows"
        self.assertFalse(scan_tree.CheckPath(path))

        path = (
            "HKEY_LOCAL_MACHINE\\System\\CurrentControlSet\\Control\\"
            "Session Manager\\AppCompatCache"
        )
        self.assertTrue(scan_tree.CheckPath(path))

        path = (
            "HKEY_LOCAL_MACHINE\\SYSTEM\\CurrentControlSet\\Control\\"
            "Session Manager\\AppCompatCache"
        )
        self.assertTrue(scan_tree.CheckPath(path))

        path = (
            "HKEY_LOCAL_MACHINE/System/CurrentControlSet/Control/"
            "Session Manager/AppCompatCache"
        )
        self.assertTrue(scan_tree.CheckPath(path, path_segment_separator="/"))

    def testPathFilterTableAndWeights(self):
        """Tests _PathFilterTable and _PathSegmentWeights helper classes."""
        table = path_filter._PathFilterTable(["/a/b", "/a/c"], [])
        self.assertEqual(table.GetPathIndexesList(1, "a"), ["/a/b", "/a/c"])
        debug_str = table.ToDebugString()
        self.assertIn("Path segment index", debug_str)
        self.assertIn("a", debug_str)

        weights = path_filter._PathSegmentWeights()
        self.assertIsNone(weights.GetFirstAvailableIndex())
        self.assertEqual(weights.GetLargestWeight(), 0)

        weights.AddIndex(0)
        with self.assertRaises(ValueError):
            weights.AddIndex(0)

        with self.assertRaises(ValueError):
            weights.AddWeight(99, 1)

        with self.assertRaises(ValueError):
            weights.SetWeight(99, 1)

        weights.AddIndex(1)
        weights.AddWeight(0, 2)
        weights.AddWeight(0, 2)
        self.assertEqual(weights.GetWeightForIndex(0), 4)
        self.assertEqual(weights.GetLargestWeight(), 4)
        self.assertEqual(weights.GetIndexesForWeight(4), [0])
        weights.SetWeight(1, 3)
        weights_debug = weights.ToDebugString()
        self.assertIn("Path segment index\tWeight", weights_debug)
        self.assertIn("Weight\t\t\tPath segment index(es)", weights_debug)

    def testScanTreeEdgeCases(self):
        """Tests PathFilterScanTree single path, default sub-node, and weight paths."""
        # Duplicate and case-colliding paths do not crash tree construction.
        dup_tree = path_filter.PathFilterScanTree(
            ["/a/B", "/a/b", "/a/b"], case_sensitive=False
        )
        self.assertTrue(dup_tree.CheckPath("/A/b"))
        self.assertFalse(dup_tree.CheckPath("/a/c"))

        # Single path exercises number_of_paths == 1.
        single_tree = path_filter.PathFilterScanTree(["/only/one"])
        self.assertTrue(single_tree.CheckPath("/only/one"))
        self.assertFalse(single_tree.CheckPath("/only/two"))

        # Multiple shorter paths leave number_of_paths > 1 for default sub-node.
        mixed_paths = [
            "a",
            "b",
            "c/x/1",
            "c/x/2",
            "c/x/3",
        ]
        mixed_tree = path_filter.PathFilterScanTree(mixed_paths)
        for path in mixed_paths:
            self.assertTrue(mixed_tree.CheckPath(path))
        self.assertFalse(mixed_tree.CheckPath("z"))

        # Two paths with identical occurrence weights at multiple indexes.
        two_tree = path_filter.PathFilterScanTree(["a/b", "c/d"])
        self.assertTrue(two_tree.CheckPath("a/b"))
        self.assertTrue(two_tree.CheckPath("c/d"))
        self.assertFalse(two_tree.CheckPath("a/d"))

        # Empty paths list raises ValueError in _GetMostSignificantPathSegmentIndex.
        empty_weights = path_filter._PathSegmentWeights()
        with self.assertRaises(ValueError):
            single_tree._GetMostSignificantPathSegmentIndex(
                [], empty_weights, empty_weights, empty_weights
            )

        # _GetPathSegmentIndexForOccurrenceWeights when largest_weight == 0.
        occ = path_filter._PathSegmentWeights()
        val = path_filter._PathSegmentWeights()
        occ.AddIndex(0)
        val.AddIndex(0)
        self.assertEqual(
            single_tree._GetPathSegmentIndexForOccurrenceWeights(occ, val), 0
        )

        # _GetPathSegmentIndexForSimilarityWeights tie-breaker on value_weight.
        sim = path_filter._PathSegmentWeights()
        occ = path_filter._PathSegmentWeights()
        val = path_filter._PathSegmentWeights()
        for idx in (0, 1):
            sim.AddIndex(idx)
            occ.AddIndex(idx)
            val.AddIndex(idx)
        sim.AddWeight(0, 3)
        sim.AddWeight(1, 3)
        occ.SetWeight(0, 2)
        occ.SetWeight(1, 2)
        val.SetWeight(0, 1)
        val.SetWeight(1, 5)
        self.assertEqual(
            single_tree._GetPathSegmentIndexForSimilarityWeights(sim, occ, val), 1
        )

        # _GetPathSegmentIndexForValueWeights with positive weight and empty weights.
        self.assertEqual(single_tree._GetPathSegmentIndexForValueWeights(val), 1)
        with self.assertRaises(RuntimeError):
            single_tree._GetPathSegmentIndexForValueWeights(
                path_filter._PathSegmentWeights()
            )

        # Out-of-bounds path_segment_index (< 0) in _BuildScanTreeNode.
        class _InvalidIndexScanTree(path_filter.PathFilterScanTree):
            """Scan tree that returns an invalid path segment index."""

            # pylint: disable=unused-argument
            def _GetMostSignificantPathSegmentIndex(
                self,
                paths,
                similarity_weights,
                occurrence_weights,
                value_weights,
            ):
                """Returns an out-of-bounds path segment index."""
                return -1

        table = path_filter._PathFilterTable(["/a/b"], [])
        invalid_tree = _InvalidIndexScanTree([])
        with self.assertRaises(ValueError):
            invalid_tree._BuildScanTreeNode(table, [])

        # Empty paths_per_segment_list in _BuildScanTreeNode.
        bad_table = path_filter._PathFilterTable(["/a"], [])
        bad_table.path_segments_per_index[0][""] = []
        with self.assertRaises(ValueError):
            single_tree._BuildScanTreeNode(bad_table, [])

    def testScanTreeNode(self):
        """Tests PathFilterScanTreeNode properties, validation, and ToDebugString."""
        node = path_filter.PathFilterScanTreeNode(0)
        sub_node = path_filter.PathFilterScanTreeNode(1)
        sub_node.AddPathSegment("leaf", "/a/leaf")
        sub_node.SetDefaultValue("/default")

        node.AddPathSegment("dir", sub_node)
        node.AddPathSegment("file", "/file")
        self.assertEqual(set(node.path_segments), {"dir", "file"})
        self.assertIs(sub_node.parent, node)

        with self.assertRaises(ValueError):
            node.AddPathSegment("file", "/duplicate")

        with self.assertRaises(TypeError):
            node.SetDefaultValue(123)

        default_sub_node = path_filter.PathFilterScanTreeNode(2)
        node.SetDefaultValue(default_sub_node)
        with self.assertRaises(ValueError):
            node.SetDefaultValue("/already_set")

        node_debug = node.ToDebugString()
        self.assertIn("path segment index: 0", node_debug)
        self.assertIn("scan tree node:", node_debug)
        self.assertIn("path: /file", node_debug)

        sub_debug = sub_node.ToDebugString()
        self.assertIn("pattern: /default", sub_debug)


if __name__ == "__main__":
    unittest.main()
