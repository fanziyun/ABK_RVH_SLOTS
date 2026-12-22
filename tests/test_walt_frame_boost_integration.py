#!/usr/bin/env python3

from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WALT = ROOT / "files/kernel/sched/walt"


class WaltFrameBoostIntegrationTest(unittest.TestCase):
    def assert_contains(self, filename: str, *needles: str) -> None:
        text = (WALT / filename).read_text(encoding="utf-8")
        for needle in needles:
            self.assertIn(needle, text, f"{filename} missing FrameBoost hook: {needle}")

    def test_governor_hooks(self) -> None:
        self.assert_contains(
            "cpufreq_walt.c",
            "fbg_freq_policy_util(wg_policy->flags, policy->cpus, &util);",
            "fbg_add_update_freq_hook(waltgov_run_callback);",
            "wg_policy->flags = flags;",
            "if (wg_policy->flags & SCHED_CPUFREQ_DEF_FRAMEBOOST)",
        )

    def test_wakeup_and_tick_hooks(self) -> None:
        self.assert_contains(
            "walt.c",
            "update_wake_up(p);",
            "fbg_game_ed(rq);",
        )

    def test_task_selection_hooks(self) -> None:
        self.assert_contains(
            "walt_cfs.c",
            "set_frame_group_task_to_perfer_cpu(p, &best_energy_cpu)",
            "FRAME_BOOST_SELECT",
        )

    def test_migration_hooks(self) -> None:
        self.assert_contains(
            "walt_lb.c",
            "fbg_skip_migration(rq->curr, i, src_cpu)",
            "fbg_skip_migration(p, task_cpu(p), dst_cpu)",
            "fbg_need_up_migration(p, rq)",
            "fbg_rt_task_fits_capacity(p, this_cpu)",
        )

    def test_rt_and_halt_hooks(self) -> None:
        self.assert_contains(
            "walt_rt.c",
            "is_fbg_task(task) && frame_boost_enabled()",
            "fbg_rt_task_fits_capacity(task, cpu)",
        )
        self.assert_contains("walt_halt.c", "init_fbg_halt_mask(&__cpu_halt_mask);")

    def test_xiaomi_consumer_call_sites(self) -> None:
        self.assert_contains(
            "walt.c",
            "walt_compat_run_fravg_hook(p, rq, 0, wallclock, irqtime, event);",
            "walt_compat_run_window_hook(cpu);",
            "EXPORT_SYMBOL_GPL(walt_update_task_ravg);",
            "EXPORT_SYMBOL_GPL(cluster_head);",
        )
        self.assert_contains(
            "cpufreq_walt.c",
            "walt_compat_run_oem_freq_hook(util, policy->cpuinfo.max_freq,",
            "EXPORT_PER_CPU_SYMBOL_GPL(waltgov_cb_data);",
        )


if __name__ == "__main__":
    unittest.main()
