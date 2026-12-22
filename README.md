# OPlus UX Scheduler and FrameBoost

Independent ABK external module for Redmi K70 (SM8550), targeting the current 5.15.227 kernel line.

This module integrates OPlus scheduler source payloads into the ABK kernel tree.

- Redmi K70 UX scheduler migration status: docs/ColorOS-UX调度移植状态.md
- RVH slot and K70 vendor occupancy audit: docs/RVH槽位与vendor占用审计.md
- SchedAssist OEM data conflict and slot migration: docs/SchedAssist-OEM-data冲突与槽位迁移.md

The payload includes OnePlusOSS SM8550 Android 16 SchedAssist, FrameBoost V1/multi-RTG, UAD ioctl, boost suite (binder_strategy, task_overload, task_sched, eas_opt, qos_sched, cpufreq_uag and its cpufreq_health provider) and a WALT backend rebuilt from MiCode vermeer open source with FrameBoost/SchedAssist hooks. It is independent of the previously imported kernel module.

On Redmi K70, `mi_schedule.ko` owns `task_struct->android_oem_data1[0..1]`. The port therefore stores the SchedAssist task object in slot 5 instead of the OnePlus slot 0.

The module patches and adds:

- kernel/tracepoint.c: Android RVH callback capacity changes from 2 to 3.
- kernel/oplus_cpu/: SchedAssist, FrameBoost and UAD source payloads.
- kernel/sched/walt/: vermeer WALT source with FrameBoost/SchedAssist hooks and walt_compat ABI layer.

The additional callback slot supports scheduler hook sharing. On the Redmi K70 3.0.307 vendor baseline the scanned maximum RVH occupancy is 2 in both WALT scenarios, so 2→3 is a safety margin rather than a hard requirement; it is kept to match the currently flashed ABK 5.15.227 kernel (run 50582133912 built with the old abk_rvh_slots step). See docs/RVH槽位与vendor占用审计.md (re-scan live 5.15.227 vendor modules to confirm).

Integration stages: after_patch and before_build.

Census of Android vendor hook consumers (evaluates #if guards):

    python tools/hook_census.py --limit 3
    python tools/hook_census.py --limit 3 --kernel-config /path/to/config.gz --hooks /path/to/kheaders.tar.xz

Combine the payload census with vendor module hook ownership scanned from .ko files:

    python tools/vendor_hook_owners.py /path/to/modules --out research/vendor-hooks.json
    python tools/hook_census.py --vendor-hooks research/vendor-hooks.json --exclude-vendor-module sched-walt.ko
    python tools/hook_census.py --vendor-hooks research/vendor-hooks.json --skip-component WALT

Checks:

    python -m unittest tests.test_patch_tracepoint tests.test_ux_scheduler
    python -m unittest tests.test_hook_census tests.test_vendor_hook_owners tests.test_oem_data_slots
    python -m py_compile scripts/*.py tools/*.py tests/*.py

After the module is loaded before `zygote/system_server`, collect read-only
ColorOS caller evidence with:

    python tools/adb_coloros_frame_boost_probe.py --root --package com.oplus.launcher

The probe only reads procfs/sysfs, process fd tables, mappings, `/proc/modules`
and bounded dmesg/logcat excerpts. It does not write scheduler nodes, issue
ioctls, load modules or simulate a boost.
