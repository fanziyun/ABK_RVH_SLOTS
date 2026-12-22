#!/usr/bin/env python3

from __future__ import annotations

import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SA_COMMON = ROOT / "files/kernel/oplus_cpu/sched/sched_assist/sa_common.h"
PAYLOAD = ROOT / "files"


class OemDataSlotsTest(unittest.TestCase):
    def test_task_slot_does_not_collide_with_mi_schedule(self) -> None:
        text = SA_COMMON.read_text(encoding="utf-8")
        match = re.search(r"^#define OTS_IDX\s+(\d+)\s*$", text, re.MULTILINE)
        self.assertIsNotNone(match)
        slot = int(match.group(1))
        self.assertNotIn(slot, {0, 1})
        self.assertLess(slot, 6)
        self.assertEqual(slot, 5)

    def test_rq_slot_remains_zero(self) -> None:
        text = SA_COMMON.read_text(encoding="utf-8")
        match = re.search(r"^#define ORQ_IDX\s+(\d+)\s*$", text, re.MULTILINE)
        self.assertIsNotNone(match)
        self.assertEqual(int(match.group(1)), 0)

    def test_module_audio_option_uses_is_enabled(self) -> None:
        for source in PAYLOAD.rglob("*"):
            if source.suffix not in {".c", ".h"}:
                continue
            text = source.read_text(encoding="utf-8", errors="ignore")
            self.assertNotRegex(
                text,
                r"(?m)^\s*#ifn?def\s+CONFIG_OPLUS_CPU_AUDIO_PERF\b",
                str(source),
            )


if __name__ == "__main__":
    unittest.main()
