#!/usr/bin/env python3

from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
UAD = ROOT / "files/kernel/oplus_cpu/uad"
HEALTH = ROOT / "files/kernel/oplus_cpu/cpufreq_health"


class UagProviderTest(unittest.TestCase):
    def test_trace_header_resolves_from_payload_root(self) -> None:
        trace = (UAD / "uag_trace.h").read_text(encoding="utf-8")
        self.assertIn("#define TRACE_INCLUDE_PATH kernel/oplus_cpu/uad", trace)
        self.assertIn("#define TRACE_INCLUDE_FILE uag_trace", trace)

    def test_uag_and_health_are_disabled_for_the_stock_walt_provider(self) -> None:
        expected = {
            "CONFIG_OPLUS_CPU_FREQ_GOV_UAG": "n",
            "CONFIG_OPLUS_FEATURE_OCH": "n",
            "CONFIG_SCHED_WALT": "y",
        }
        for relative in ("scripts/apply_ux_scheduler.py", "tools/generate_patchpack.py"):
            text = (ROOT / relative).read_text(encoding="utf-8")
            for name, value in expected.items():
                self.assertIn(f'"{name}": "{value}"', text, relative)


if __name__ == "__main__":
    unittest.main()
