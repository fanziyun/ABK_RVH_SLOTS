#!/usr/bin/env python3

from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WALT = ROOT / "files/kernel/sched/walt"


class WaltSchedAssistIntegrationTest(unittest.TestCase):
    def assert_contains(self, filename: str, *needles: str) -> None:
        text = (WALT / filename).read_text(encoding="utf-8")
        for needle in needles:
            self.assertIn(needle, text, f"{filename} missing SchedAssist hook: {needle}")

    def test_fair_selection_hooks(self) -> None:
        self.assert_contains(
            "walt_cfs.c",
            "task_tpd_check(p, cpu)",
            "should_ux_task_skip_eas(p)",
            "task_tpd_mask(p, &new_allowed_cpus);",
            "sched_assist_spread_tasks(p, new_allowed_cpus, fbt_env->order_index, fbt_env->end_index,",
            "should_ux_task_skip_cpu(p, i)",
            "set_ux_task_to_prefer_cpu(p, &best_energy_cpu);",
            "oplus_check_preempt_wakeup(rq, p, preempt, nopreempt);",
            "android_rvh_replace_next_task_fair_handler(NULL, rq, p, se, repick, simple, prev);",
            "NR_WAKEUP_SELECT",
        )

    def test_load_balance_hooks(self) -> None:
        self.assert_contains(
            "walt_lb.c",
            "if (!task_tpd_check(p, dst_cpu))",
            "if (should_ux_task_skip_cpu(p, dst_cpu))",
            "ret = get_ux_state_type(p);",
            "test_task_overload(p);",
        )

    def test_rt_hooks(self) -> None:
        self.assert_contains(
            "walt_rt.c",
            "adjust_rt_lowest_mask(task, lowest_mask, ret, false);",
            "test_task_ux(cpu_rq(cpu)->curr)",
            "sa_skip_rt_sync(rq, p, &sync);",
        )

    def test_halt_and_cluster_hooks(self) -> None:
        self.assert_contains(
            "walt_halt.c",
            "update_cpus_isolate_info(cpus, cpu_isolate);",
            "update_cpus_isolate_info(cpus, cpu_unisolate);",
            "init_ux_halt_mask(&__cpu_halt_mask);",
        )
        self.assert_contains(
            "walt.c",
            "walt_update_cluster_id(min_possible_cluster_id, max_possible_cluster_id);",
        )


if __name__ == "__main__":
    unittest.main()
