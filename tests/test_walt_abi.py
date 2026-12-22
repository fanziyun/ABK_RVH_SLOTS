#!/usr/bin/env python3

from __future__ import annotations

import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

# Exports of the vendor sched_walt module observed on the Redmi K70 5.15.227
# dump (__ksymtab_* entries tagged [sched_walt]). Replacement module must keep
# these names so vendor consumers (migt, metis, mi_schedule, qcom_cpufreq_hw,
# msm_performance, ...) can still resolve them.
VENDOR_WALT_EXPORTS = {
    "cluster_head",
    "core_ctl_notifier_register",
    "core_ctl_notifier_unregister",
    "core_ctl_set_boost",
    "cpu_is_waiting_on_io",
    "cpufreq_walt_get_adaptive_freq",
    "cpufreq_walt_reset_adaptive_freq",
    "cpufreq_walt_set_adaptive_freq",
    "get_scale_exec_time",
    "is_new_task",
    "register_mi_update_fravg",
    "register_oem_freq_hook",
    "register_walt_update_hooks",
    "sched_get_nr_running_avg",
    "sched_lpm_disallowed_time",
    "set_task_boost",
    "unregister_mi_update_fravg",
    "unregister_oem_freq_hook",
    "unregister_walt_update_hooks",
    "walt_pause_cpus",
    "walt_resume_cpus",
    "walt_sched_clock",
    "walt_update_task_ravg",
    "waltgov_cb_data",
}

EXPORT_RE = re.compile(
    r"EXPORT_(?:SYMBOL|PER_CPU_SYMBOL)(?:_GPL|_NS)?\s*\(\s*([A-Za-z0-9_]+)")

PROVIDER_VERSIONS = {
    "register_corectl_boost_hook": "0x120d6a5e",
    "get_cpu_util_without": "0xc7c1f498",
    "qcom_cpufreq_get_cpu_cycle_counter": "0xb6dda057",
    "metis_update_top_task_info": "0xff15e722",
    "mi_check_preempt_wakeup_hook": "0xb45e2b21",
}


def exports_of(directory: Path) -> set[str]:
    found: set[str] = set()
    for source in directory.rglob("*"):
        if source.suffix in {".c", ".h"} and source.is_file():
            found |= set(EXPORT_RE.findall(source.read_text(encoding="utf-8", errors="ignore")))
    return found


class WaltAbiTest(unittest.TestCase):
    def test_vendor_walt_exports_are_preserved(self) -> None:
        ours = exports_of(ROOT / "files/kernel/sched/walt")
        missing = sorted(VENDOR_WALT_EXPORTS - ours)
        self.assertEqual(missing, [], f"vendor sched_walt exports missing: {missing}")

    def test_stock_provider_versions_are_preserved(self) -> None:
        versions = (ROOT / "files/kernel/sched/walt/walt_compat_versions.S").read_text(
            encoding="utf-8")
        entries = dict(
            (name, crc)
            for crc, name in re.findall(
                r"MODVERSION\s+(0x[0-9a-f]+),\s*([A-Za-z0-9_]+)", versions)
        )
        for name, crc in PROVIDER_VERSIONS.items():
            self.assertEqual(entries.get(name), crc, name)

    def test_metis_corectl_boost_path_is_connected(self) -> None:
        core_ctl = (ROOT / "files/kernel/sched/walt/core_ctl.c").read_text(
            encoding="utf-8")
        self.assertIn("register_corectl_boost_hook(oem_corectl_boost_cpu)",
                      core_ctl)
        self.assertIn("cluster->min_cpus = max(cluster->num_cpus, boost)",
                      core_ctl)
        self.assertIn("cluster->min_cpus = min(cluster->user_min_cpus,",
                      core_ctl)

    def test_metis_cpu_util_and_allocator_provider_values_are_used(self) -> None:
        walt_cfs = (ROOT / "files/kernel/sched/walt/walt_cfs.c").read_text(
            encoding="utf-8")
        self.assertIn("get_cpu_util_without = cpu_util_without", walt_cfs)
        self.assertIn("android_kmalloc_64_create ? 64 : 96", walt_cfs)


if __name__ == "__main__":
    unittest.main()
