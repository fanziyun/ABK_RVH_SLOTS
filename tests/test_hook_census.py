#!/usr/bin/env python3

from __future__ import annotations

import gzip
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import hook_census  # noqa: E402


class HookCensusTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        config = dict(hook_census.GENERIC_FALLBACK)
        config.update(hook_census.MODULE_CONFIG)
        cls.table = hook_census.survey(config)

    def consumers(self, hook: str) -> list[str]:
        return self.table[hook]["consumers"]

    def test_component_counts_with_candidate_config(self) -> None:
        counts = {name: sum(1 for entry in self.table.values()
                            if name in entry["consumers"])
                  for name in hook_census.COMPONENTS}
        self.assertEqual(counts, {
            "SchedAssist": 20,
            "FrameBoost": 8,
            "SchedBoostHint": 1,
            "vendor-WALT": 56,
        })
        self.assertEqual(len(self.table), 72)

    def test_enqueue_tracepoints_are_distinct(self) -> None:
        self.assertEqual(self.consumers("android_rvh_enqueue_task"),
                         ["SchedAssist", "vendor-WALT"])
        self.assertEqual(self.consumers("android_rvh_dequeue_task"),
                         ["SchedAssist"])
        self.assertEqual(self.consumers("android_rvh_after_enqueue_task"), ["vendor-WALT"])
        self.assertEqual(self.consumers("android_rvh_after_dequeue_task"), ["vendor-WALT"])

    def test_shared_hooks(self) -> None:
        shared = {hook for hook, entry in self.table.items()
                  if len(entry["consumers"]) > 1}
        self.assertEqual(len(shared), 13)
        self.assertEqual(self.consumers("android_rvh_select_task_rq_fair"),
                         ["SchedBoostHint", "vendor-WALT"])
        self.assertEqual(self.consumers("android_rvh_flush_task"),
                         ["FrameBoost", "vendor-WALT"])
        self.assertEqual(self.consumers("android_rvh_new_task_stats"),
                         ["FrameBoost", "vendor-WALT"])
        self.assertEqual(self.consumers("android_rvh_schedule"),
                         ["SchedAssist", "vendor-WALT"])
        self.assertEqual(self.consumers("android_rvh_try_to_wake_up"),
                         ["FrameBoost", "vendor-WALT"])
        self.assertEqual(self.consumers("android_rvh_wake_up_new_task"),
                         ["SchedAssist", "vendor-WALT"])

    def test_config_disabled_registrations_are_excluded(self) -> None:
        self.assertNotIn("android_rvh_post_init_entity_util_avg", self.table)
        self.assertNotIn("android_vh_map_util_freq_new", self.table)
        self.assertEqual(self.consumers("android_rvh_check_preempt_tick"),
                         ["SchedAssist", "vendor-WALT"])

    def test_condition_evaluation(self) -> None:
        config = {"CONFIG_A": "y", "CONFIG_B": "m", "CONFIG_C": "n"}
        self.assertTrue(hook_census.eval_condition("IS_ENABLED(CONFIG_A)", config))
        self.assertTrue(hook_census.eval_condition("IS_ENABLED(CONFIG_B)", config))
        self.assertFalse(hook_census.eval_condition("IS_ENABLED(CONFIG_C)", config))
        self.assertFalse(hook_census.eval_condition(
            "IS_ENABLED(CONFIG_A) && !IS_ENABLED(CONFIG_A)", config))
        self.assertTrue(hook_census.eval_condition(
            "!IS_ENABLED(CONFIG_C) && !IS_ENABLED(CONFIG_MISSING)", config))
        self.assertTrue(hook_census.eval_condition("defined(CONFIG_B) &&!defined(CONFIG_MISSING)",
                                                   config))

    def test_load_kernel_config_handles_gzip(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.gz"
            path.write_bytes(gzip.compress(
                b"CONFIG_HOTPLUG_CPU=y\n# CONFIG_SCHED_WALT is not set\n"))
            values = hook_census.load_kernel_config(path)
            self.assertEqual(values["CONFIG_HOTPLUG_CPU"], "y")
            self.assertEqual(values["CONFIG_SCHED_WALT"], "n")

    def test_load_vendor_hooks_reads_scanner_format(self) -> None:
        vendor = hook_census.load_vendor_hooks(
            ROOT / "tests/data/k70-3.0.307-rvh-hooks.json")
        self.assertEqual(len(vendor), 56)
        self.assertEqual(vendor["android_rvh_enqueue_task"], ["metis.ko"])
        self.assertEqual(vendor["android_rvh_wake_up_new_task"], ["sched-walt.ko"])

    def test_combined_rvh_occupancy_excludes_unrestricted_vh_hooks(self) -> None:
        vendor = {"android_vh_binder_restore_priority": ["metis.ko"]}
        occupancy = hook_census.combined_rvh_occupancy(
            self.table, vendor, set(), set())
        self.assertNotIn("android_vh_binder_restore_priority", occupancy)
        payload_owners = self.table["android_vh_binder_restore_priority"]["consumers"]
        self.assertEqual(sorted(set(payload_owners) | {"metis.ko"}),
                         ["FrameBoost", "metis.ko"])


if __name__ == "__main__":
    unittest.main()
