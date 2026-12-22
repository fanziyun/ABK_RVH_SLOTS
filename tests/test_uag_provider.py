#!/usr/bin/env python3

from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
UAD = ROOT / "files/kernel/oplus_cpu/uad"
HEALTH = ROOT / "files/kernel/oplus_cpu/cpufreq_health"
WALT = ROOT / "files/kernel/sched/walt"


class UagProviderTest(unittest.TestCase):
    def test_trace_header_resolves_from_payload_root(self) -> None:
        trace = (UAD / "uag_trace.h").read_text(encoding="utf-8")
        self.assertIn("#define TRACE_INCLUDE_PATH kernel/oplus_cpu/uad", trace)
        self.assertIn("#define TRACE_INCLUDE_FILE uag_trace", trace)

    def test_original_voltage_provider_is_built(self) -> None:
        makefile = (HEALTH / "Makefile").read_text(encoding="utf-8")
        kconfig = (ROOT / "files/kernel/oplus_cpu/Kconfig").read_text(encoding="utf-8")
        root_makefile = (
            ROOT / "files/kernel/oplus_cpu/Makefile"
        ).read_text(encoding="utf-8")
        source = (HEALTH / "cpufreq_health.c").read_text(encoding="utf-8")
        header = (ROOT / "files/include/linux/cpufreq_health.h").read_text(
            encoding="utf-8"
        )

        self.assertIn("obj-$(CONFIG_OPLUS_FEATURE_OCH) += cpufreq_health.o", makefile)
        self.assertIn('obj-$(CONFIG_OPLUS_FEATURE_OCH) += cpufreq_health/', root_makefile)
        self.assertIn("config OPLUS_FEATURE_OCH", kconfig)
        self.assertIn("int freq_to_voltage(int cluster_id, unsigned int target_freq)", source)
        self.assertIn("EXPORT_SYMBOL_GPL(freq_to_voltage);", source)
        self.assertIn("dev_pm_opp_find_freq_ceil(cpu_dev, &freq)", source)
        self.assertIn("dev_pm_opp_get_voltage(opp) / 1000", source)
        self.assertIn("cpufreq_health_register", header)

    def test_uag_walt_imports_are_exported_by_target_walt(self) -> None:
        walt = (WALT / "walt.c").read_text(encoding="utf-8")
        self.assertIn("EXPORT_SYMBOL_GPL(sched_ravg_window);", walt)
        self.assertIn("EXPORT_SYMBOL_GPL(cpu_util_freq_walt);", walt)

    def test_original_uag_suboptions_are_enabled(self) -> None:
        expected = {
            "CONFIG_OPLUS_CPU_FREQ_GOV_UAG": "m",
            "CONFIG_UAG_NONLINEAR_FREQ_CTL": "y",
            "CONFIG_OPLUS_UAG_USE_TL": "y",
            "CONFIG_OPLUS_UAG_AMU_AWARE": "y",
            "CONFIG_OPLUS_MULTI_LV_TL": "y",
            "CONFIG_OPLUS_UAG_SOFT_LIMIT": "y",
            "CONFIG_OPLUS_FEATURE_OCH": "m",
        }
        for relative in ("scripts/apply_ux_scheduler.py", "tools/generate_patchpack.py"):
            text = (ROOT / relative).read_text(encoding="utf-8")
            for name, value in expected.items():
                self.assertIn(f'"{name}": "{value}"', text, relative)


if __name__ == "__main__":
    unittest.main()
