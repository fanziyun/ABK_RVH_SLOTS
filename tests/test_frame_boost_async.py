#!/usr/bin/env python3

from __future__ import annotations

import ctypes
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT / "files/kernel/oplus_cpu/uad/ua_ioctl/frame_boost/async_perf_ctrl.h"
SOURCE = ROOT / "files/kernel/oplus_cpu/uad/ua_ioctl/frame_boost/async_perf_ctrl.c"
COMMON = ROOT / "files/kernel/oplus_cpu/uad/ua_ioctl/ua_ioctl_common.c"
LEGACY = ROOT / "files/kernel/oplus_cpu/uad/ua_ioctl/frame_boost/multi_rtg_ioctl.c"
MAKEFILE = ROOT / "files/kernel/oplus_cpu/uad/Makefile"


class AsyncPerfMsg(ctypes.Structure):
    _fields_ = [
        ("tid", ctypes.c_int32),
        ("pid", ctypes.c_int32),
        ("arg1", ctypes.c_int32),
        ("rsvd0", ctypes.c_int32),
        ("arg2", ctypes.c_int64),
        ("rsvd1", ctypes.c_uint64),
        ("arg3", ctypes.c_uint64),
        ("arg4", ctypes.c_uint64),
    ]


def linux_iowr(magic: int, nr: int, size: int) -> int:
    return (3 << 30) | (size << 16) | (magic << 8) | nr


class FrameBoostAsyncTest(unittest.TestCase):
    def test_coloros_17_ioctl_abi_is_fixed(self) -> None:
        self.assertEqual(ctypes.sizeof(AsyncPerfMsg), 48)
        self.assertEqual(AsyncPerfMsg.tid.offset, 0x00)
        self.assertEqual(AsyncPerfMsg.pid.offset, 0x04)
        self.assertEqual(AsyncPerfMsg.arg1.offset, 0x08)
        self.assertEqual(AsyncPerfMsg.arg2.offset, 0x10)
        self.assertEqual(AsyncPerfMsg.arg3.offset, 0x20)
        self.assertEqual(AsyncPerfMsg.arg4.offset, 0x28)
        self.assertEqual(
            [linux_iowr(0xfb, nr, 48) for nr in range(1, 9)],
            [
                0xC030FB01,
                0xC030FB02,
                0xC030FB03,
                0xC030FB04,
                0xC030FB05,
                0xC030FB06,
                0xC030FB07,
                0xC030FB08,
            ],
        )

        header = HEADER.read_text(encoding="utf-8")
        self.assertIn("#define OFB_ASYNC_MAGIC\t\t0xfb", header)
        self.assertIn("#define OFB_ASYNC_MSG_SIZE\t48", header)
        for command in (
            "OFB_ASYNC_ENQUEUE",
            "OFB_ASYNC_DEQUEUE",
            "OFB_ASYNC_FOCUS_CHANGE",
            "OFB_ASYNC_ACTIVITY_CHANGE",
            "OFB_ASYNC_COLD_LAUNCH",
            "OFB_ASYNC_LAUNCH",
            "OFB_ASYNC_FLING",
            "OFB_ASYNC_APPLET",
        ):
            self.assertIn(f"OFB_ASYNC_IOC_{command.removeprefix('OFB_ASYNC_')}", header)

        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn(
            "_IOC(_IOC_READ | _IOC_WRITE, OFB_ASYNC_MAGIC",
            source,
        )
        self.assertIn(
            "static_assert(sizeof(struct ofb_async_msg) == OFB_ASYNC_MSG_SIZE)",
            source,
        )
        self.assertNotIn("static_assert(OFB_ASYNC_IOC_", source)

    def test_original_proc_path_and_all_commands_are_implemented(self) -> None:
        source = SOURCE.read_text(encoding="utf-8")
        self.assertRegex(source, r'#define OFB_ASYNC_PROC_DIR\s+"oplus_frame_boost_async"')
        self.assertRegex(source, r'#define OFB_ASYNC_PROC_FILE\s+"async_perf_ctrl"')
        self.assertIn("proc_mkdir(OFB_ASYNC_PROC_DIR, NULL)", source)
        self.assertIn("proc_create(OFB_ASYNC_PROC_FILE", source)
        self.assertIn(".proc_compat_ioctl", source)
        self.assertIn("case OFB_ASYNC_ENQUEUE:", source)
        self.assertIn("case OFB_ASYNC_DEQUEUE:", source)
        self.assertIn("case OFB_ASYNC_FOCUS_CHANGE:", source)
        self.assertIn("case OFB_ASYNC_ACTIVITY_CHANGE:", source)
        self.assertIn("case OFB_ASYNC_COLD_LAUNCH:", source)
        self.assertIn("case OFB_ASYNC_LAUNCH:", source)
        self.assertIn("case OFB_ASYNC_FLING:", source)
        self.assertIn("case OFB_ASYNC_APPLET:", source)
        self.assertIn("ofb_async_decode_toggle(msg->arg1, 12, 13)", source)
        self.assertIn("ofb_async_decode_toggle(msg->arg1, 14, 15)", source)
        self.assertIn("ofb_async_decode_toggle(msg->arg1, 16, 17)", source)
        self.assertIn("ofb_async_decode_toggle(msg->arg1, 20, 21)", source)
        self.assertIn("ofb_async_decode_toggle(msg->arg1, 1000, 1001)", source)

    def test_async_path_uses_existing_multi_rtg_primitives(self) -> None:
        source = SOURCE.read_text(encoding="utf-8")
        for primitive in (
            "task_get_frame_group_id",
            "alloc_multi_fbg",
            "release_multi_fbg",
            "set_ui_thread",
            "set_render_thread",
            "set_frame_state",
            "rollover_frame_group_window",
            "default_group_update_cpufreq",
            "clear_all_static_frame_task_lock",
        ):
            self.assertIn(primitive, source)
        self.assertRegex(
            source,
            r"rcu_read_lock\(\);\s*grp_id = task_get_frame_group_id\(pid\);\s*rcu_read_unlock\(\);",
        )
        self.assertIn("hrtimer_init(&ofb_async_fling_timer", source)
        self.assertIn("OFB_ASYNC_FLING_MAX_MS\t\t2000", source)
        self.assertIn("mutex_lock(&ofb_group_setup_lock)", source)
        self.assertIn("grp_id == -NO_FREE_MULTI_FBG", source)
        self.assertNotIn("if (previous_grp != grp_id", source)
        self.assertIn("ofb_async_mark_scene(grp_id, scene)", source)
        self.assertIn("ofb_async_unmark_scene(grp_id, scene)", source)
        self.assertIn("remaining = ofb_async_unmark_scene(grp_id, scene)", source)
        self.assertRegex(
            source,
            r"remaining = ofb_async_unmark_scene\(grp_id, scene\);\s+"
            r"if \(remaining\)\s+return 0;",
        )

    def test_async_object_is_behind_multi_fbg_and_lifecycle_is_wired(self) -> None:
        makefile = MAKEFILE.read_text(encoding="utf-8")
        branch = makefile.split("ifneq ($(CONFIG_OPLUS_FEATURE_MULTI_FBG),)", 1)[1]
        multi_branch = branch.split("else", 1)[0]
        self.assertIn("frame_boost/multi_rtg_ioctl.o", multi_branch)
        self.assertIn("frame_boost/async_perf_ctrl.o", multi_branch)

        common = COMMON.read_text(encoding="utf-8")
        self.assertIn("#if IS_ENABLED(CONFIG_OPLUS_FEATURE_MULTI_FBG)", common)
        self.assertNotIn("#ifdef CONFIG_OPLUS_FEATURE_MULTI_FBG", common)
        self.assertIn("ofb_async_perf_init", common)
        self.assertIn("ofb_async_perf_exit()", common)
        self.assertLess(
            common.index("ofb_async_perf_exit()"),
            common.index("frame_ioctl_exit()"),
        )

    def test_legacy_group_creation_reuses_the_async_group(self) -> None:
        legacy = LEGACY.read_text(encoding="utf-8")
        block = legacy.split("if (data.stage == BOOST_MOVE_FG) {", 1)[1].split(
            "if (data.stage == BOOST_MOVE_FG_IMS)", 1
        )[0]
        self.assertIn("task_get_frame_group_id(data.pid)", block)
        self.assertIn("is_active_multi_frame_fbg(grp_id)", block)
        self.assertLess(
            block.index("task_get_frame_group_id(data.pid)"),
            block.index("grp_id = alloc_multi_fbg()"),
        )
        self.assertIn("if (get_frame_group_ui(grp_id) != data.pid)", block)
        self.assertIn("DEFINE_MUTEX(ofb_group_setup_lock)", legacy)
        self.assertIn("mutex_lock(&ofb_group_setup_lock)", legacy)

    def test_frame_groups_are_released_when_the_owner_process_exits(self) -> None:
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn("register_trace_android_vh_exit_signal", source)
        self.assertIn("unregister_trace_android_vh_exit_signal", source)
        self.assertIn("get_frame_group_ui(grp_id) == task->pid", source)
        self.assertIn("clear_all_static_frame_task_lock(grp_id)", source)
        self.assertIn("release_multi_fbg(grp_id)", source)
        frame_group = (
            ROOT / "files/kernel/oplus_cpu/sched/frame_boost/multi_rtg/frame_group.h"
        ).read_text(encoding="utf-8")
        self.assertIn("#define MULTI_FBG_NUM 8", frame_group)

        legacy = LEGACY.read_text(encoding="utf-8")
        self.assertIn("static long __ofb_ioctl(", legacy)
        self.assertIn("mutex_lock(&ofb_group_setup_lock);\n\tret = __ofb_ioctl", legacy)

    def test_no_sailboat_dependency_in_new_sources(self) -> None:
        for path in (HEADER, SOURCE):
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"Sailboat_kernel_5\.15|#include.*\.\./", text))


if __name__ == "__main__":
    unittest.main()
