#!/usr/bin/env python3

from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class StockWaltAbiBoundaryTest(unittest.TestCase):
    def test_patchpack_keeps_headers_without_replacing_walt_core(self) -> None:
        spec = json.loads((ROOT / "patchpack.json").read_text(encoding="utf-8"))
        copies = {step["source"] for step in spec["steps"] if step["op"] == "copy"}

        self.assertIn("files/kernel/sched/walt/Kconfig", copies)
        self.assertIn("files/include/linux/sched/walt.h", copies)
        self.assertNotIn("files/kernel/sched/walt/walt.c", copies)
        self.assertNotIn("files/kernel/sched/walt/cpufreq_walt.c", copies)
        self.assertFalse(any(
            step.get("path") == "common/kernel/sched/Makefile"
            and "sched/walt" in step.get("text", "")
            for step in spec["steps"]
        ))

    def test_uag_and_health_modules_are_disabled(self) -> None:
        config = {}
        for step in json.loads((ROOT / "patchpack.json").read_text(
                encoding="utf-8"))["steps"]:
            if step["op"] == "config":
                config.update(step["values"])

        self.assertEqual(config["CONFIG_SCHED_WALT"], "y")
        self.assertEqual(config["CONFIG_OPLUS_CPU_FREQ_GOV_UAG"], "n")
        self.assertEqual(config["CONFIG_OPLUS_FEATURE_OCH"], "n")
        self.assertEqual(config["CONFIG_OPLUS_FEATURE_ABNORMAL_FLAG"], "n")
        self.assertEqual(config["CONFIG_OPLUS_FEATURE_TASK_SCHED"], "n")

    def test_oem_walt_hook_users_are_not_compiled_into_the_payload(self) -> None:
        root = ROOT / "files/kernel/oplus_cpu"
        self.assertNotIn("set_task_boost", (root / "sched/frame_boost/multi_rtg/frame_group.c").read_text())
        patchpack = json.loads((ROOT / "patchpack.json").read_text(encoding="utf-8"))
        copies = {step.get("source") for step in patchpack["steps"]}
        config = next(step["values"] for step in patchpack["steps"]
                      if step["op"] == "config")
        self.assertEqual(config["CONFIG_OPLUS_CPU_FREQ_GOV_UAG"], "n")
        self.assertEqual(config["CONFIG_OPLUS_FEATURE_OCH"], "n")
        self.assertNotIn("files/kernel/sched/walt/walt.c", copies)
        self.assertNotIn("files/kernel/sched/walt/cpufreq_walt.c", copies)


if __name__ == "__main__":
    unittest.main()
