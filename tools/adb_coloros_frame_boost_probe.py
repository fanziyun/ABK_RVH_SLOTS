#!/usr/bin/env python3
"""Collect read-only evidence for the ColorOS FrameBoost integration."""

from __future__ import annotations

import argparse
import re
import shlex
import subprocess
import sys
from dataclasses import dataclass


NODE_PATHS = (
    "/dev/sched_boost",
    "/proc/oplus_frame_boost/ctrl",
    "/proc/oplus_frame_boost/sys_ctrl",
    "/proc/oplus_frame_boost/info",
    "/proc/oplus_frame_boost_async/async_perf_ctrl",
    "/proc/oplus_binder/ux_flag",
    "/proc/oplus_scheduler/sched_assist/audio/status",
    "/proc/oplus_scheduler/sched_assist/ddl_task",
    "/proc/oplus_scheduler/sched_assist/im_flag",
    "/proc/oplus_scheduler/sched_assist/im_flag_app",
    "/proc/oplus_scheduler/sched_assist/ux_task",
    "/proc/oplus_scheduler/sched_assist/ux_task_app",
)

PACKAGE_PATTERN = re.compile(r"^[A-Za-z0-9_]+(?:[.:][A-Za-z0-9_]+)*$")


@dataclass
class Result:
    output: str
    error: str
    status: int


class Adb:
    def __init__(self, serial: str | None, use_su: bool) -> None:
        self.serial = serial
        self.use_su = use_su

    def _base_command(self) -> list[str]:
        command = ["adb"]
        if self.serial:
            command.extend(["-s", self.serial])
        return command

    def shell(self, command: str, *, force_su: bool = False) -> Result:
        if self.use_su or force_su:
            remote_command = "su -c " + shlex.quote(command)
        else:
            remote_command = command
        try:
            completed = subprocess.run(
                self._base_command() + ["shell", remote_command],
                capture_output=True,
                check=False,
                text=True,
                timeout=30,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            return Result("", str(error), 127)
        return Result(
            completed.stdout.replace("\r\n", "\n").strip(),
            completed.stderr.replace("\r\n", "\n").strip(),
            completed.returncode,
        )

    def state(self) -> Result:
        try:
            completed = subprocess.run(
                self._base_command() + ["get-state"],
                capture_output=True,
                check=False,
                text=True,
                timeout=10,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            return Result("", str(error), 127)
        return Result(completed.stdout.strip(), completed.stderr.strip(),
                      completed.returncode)


def node_snapshot(adb: Adb) -> Result:
    quoted_paths = " ".join(shlex.quote(path) for path in NODE_PATHS)
    command = (
        f"for node in {quoted_paths}; do "
        'if [ -e "$node" ]; then ls -ld "$node" 2>&1; '
        'else echo "MISSING $node"; fi; '
        "done"
    )
    return adb.shell(command, force_su=True)


def process_references(adb: Adb, pids_command: str) -> Result:
    command = (
        f"for pid in $({pids_command}); do "
        'echo "PID $pid"; '
        'echo "FDS"; '
        'ls -l "/proc/$pid/fd" 2>&1 | '
        "grep -E 'sched_boost|oplus_frame_boost|sched_assist|ux_state'; "
        'echo "MAPS"; '
        'grep -E "sched_boost|oplus_frame_boost|sched_assist|ux_state" '
        '"/proc/$pid/maps" 2>&1 | head -n 80; '
        "done"
    )
    return adb.shell(command, force_su=True)


def package_ux_states(adb: Adb, package: str) -> Result:
    command = (
        f"for pid in $(pidof {shlex.quote(package)}); do "
        'echo "PID $pid"; '
        'for task_dir in /proc/"$pid"/task/*; do '
        'task_id=${task_dir##*/}; '
        'state_file="$task_dir/ux_state"; '
        'if [ -r "$state_file" ]; then '
        'printf "%s " "$task_id"; '
        'cat "$state_file" 2>&1; '
        "fi; "
        "done; "
        "done"
    )
    return adb.shell(command, force_su=True)


def print_result(title: str, result: Result) -> None:
    print(f"\n=== {title} ===")
    if result.output:
        print(result.output)
    if result.error:
        print(result.error, file=sys.stderr)
    if result.status and not result.output and not result.error:
        print(f"(exit {result.status})")


def summarize(nodes: Result, system_server: Result, app: Result) -> None:
    missing = [
        line.removeprefix("MISSING ")
        for line in nodes.output.splitlines()
        if line.startswith("MISSING ")
    ]
    present = len(NODE_PATHS) - len(missing)
    print("\n=== summary ===")
    print(f"nodes_present={present}/{len(NODE_PATHS)}")
    print("nodes_missing=" + (", ".join(missing) if missing else "none"))
    references = (system_server.output + "\n" + app.output).splitlines()
    print("original_process_fd_refs=" + str(sum(
        " -> /" in line or " -> ../" in line for line in references
    )))
    map_nodes = re.compile(
        r"^[0-9a-f]+-[0-9a-f]+ .*"
        r"(/dev/sched_boost|/proc/oplus_frame_boost|/proc/oplus_binder|"
        r"/proc/oplus_scheduler/sched_assist)"
    )
    print("original_process_map_hits=" + str(sum(
        map_nodes.search(line) is not None for line in references
    )))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--serial", help="ADB serial to inspect")
    parser.add_argument("--root", action="store_true",
                        help="run read commands through su -c")
    parser.add_argument("--package", default="com.oplus.launcher",
                        help="launcher or app package selected for the test")
    args = parser.parse_args()

    if not PACKAGE_PATTERN.fullmatch(args.package):
        parser.error("invalid Android package name")

    adb = Adb(args.serial, args.root)
    state = adb.state()
    if state.status or state.output != "device":
        detail = state.error or state.output or "no device"
        print(f"ADB device is not ready: {detail}", file=sys.stderr)
        return 1

    results: dict[str, Result] = {}
    results["device"] = adb.shell(
        "getprop ro.product.device; "
        "getprop ro.build.version.release; "
        "getprop ro.build.version.incremental; "
        "uname -r; "
        "getenforce"
    )
    results["modules"] = adb.shell(
        "grep -E 'sched_walt|oplus_bsp_sched_assist|oplus_bsp_frame_boost|"
        "ua_cpu_ioctl|oplus_bsp_' /proc/modules"
    )
    results["nodes"] = node_snapshot(adb)
    results["system_server"] = process_references(
        adb, "pidof system_server"
    )
    results["app"] = process_references(
        adb, "pidof " + shlex.quote(args.package)
    )
    results["app_ux_state"] = package_ux_states(adb, args.package)
    results["frame_boost_info"] = adb.shell(
        "head -n 160 /proc/oplus_frame_boost/info 2>&1"
    )
    results["dmesg"] = adb.shell(
        "dmesg 2>&1 | grep -Ei "
        "'frame.?boost|oplus.*sched|sched_assist|sched_boost|"
        "ux_state|fbg|avc: denied' | tail -n 300"
    )
    results["logcat"] = adb.shell(
        "logcat -d -t 2000 2>&1 | grep -Ei "
        "'SchedAssist|FrameBoost|frame.?boost|setThreadAsUx' | tail -n 200"
    )

    for title, result in results.items():
        print_result(title, result)
    summarize(results["nodes"], results["system_server"], results["app"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
