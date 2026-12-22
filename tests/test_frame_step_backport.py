#!/usr/bin/env python3

from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FRAME = ROOT / "files/kernel/oplus_cpu/sched/frame_boost"
MULTI = FRAME / "multi_rtg"


class FrameStepBackportTest(unittest.TestCase):
    def test_multi_rtg_builds_frame_timer(self) -> None:
        makefile = (FRAME / "Makefile").read_text(encoding="utf-8")
        self.assertIn("./multi_rtg/frame_timer.o", makefile)
        self.assertNotIn("./frame_boost_V1/frame_timer.o", makefile)

    def test_stage_steps_drive_original_timers(self) -> None:
        ioctl = (
            ROOT / "files/kernel/oplus_cpu/uad/ua_ioctl/frame_boost/multi_rtg_ioctl.c"
        ).read_text(encoding="utf-8")
        mapping = (MULTI / "frame_info.c").read_text(encoding="utf-8")
        timer = (MULTI / "frame_timer.c").read_text(encoding="utf-8")

        self.assertIn("case BOOST_STAGE_VSYNC_TO_INPUT:", ioctl)
        self.assertIn("step = stage_mapping_step(data.stage);", ioctl)
        self.assertIn("do_frame_step_hint(grp_id, step);", ioctl)
        self.assertIn("set_frame_util_min(grp_id, boost_util, true);", timer)
        self.assertIn("default_group_update_cpufreq(grp_id);", timer)
        self.assertIn(".step_boost_util = 400", mapping)
        self.assertIn(".half_vsync_util = 500", mapping)

    def test_stage_control_is_disabled_until_userspace_enables_it(self) -> None:
        sysctl = (MULTI / "frame_sysctl.c").read_text(encoding="utf-8")
        boost = (MULTI / "frame_boost.c").read_text(encoding="utf-8")
        ioctl = (
            ROOT / "files/kernel/oplus_cpu/uad/ua_ioctl/frame_boost/multi_rtg_ioctl.c"
        ).read_text(encoding="utf-8")

        self.assertIn('"frame_boost_stage_enabled"', sysctl)
        self.assertIn("sysctl_frame_boost_stage_enabled = 0;", sysctl)
        self.assertIn("if (sysctl_frame_boost_stage_enabled &&", ioctl)
        self.assertIn("ret = frame_timer_init();", boost)

    def test_fps_data_sysctl_keeps_original_format_without_user_pointer_parse(self) -> None:
        sysctl = (MULTI / "frame_sysctl.c").read_text(encoding="utf-8")

        self.assertIn('"frame_boost_fps_data"', sysctl)
        self.assertIn(".proc_handler\t= fps_data_ctrl_handler", sysctl)
        self.assertIn('sscanf(buf, "%d,%d,%d,%d,%d,%d\\n"', sysctl)
        self.assertIn("ret = proc_dostring(table, write, buffer, lenp, ppos);", sysctl)
        self.assertIn("write_frame_fps_data(data)", sysctl)
        self.assertNotIn("write_frame_fps_data(buffer)", sysctl)
        self.assertIn("new_data.step_boost_util > SCHED_CAPACITY_SCALE", sysctl)
        self.assertIn("new_data.half_vsync_util > SCHED_CAPACITY_SCALE", sysctl)


if __name__ == "__main__":
    unittest.main()
