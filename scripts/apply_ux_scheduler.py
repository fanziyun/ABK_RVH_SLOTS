#!/usr/bin/env python3
"""Install the standalone OPlus UX scheduler payload into an ABK kernel tree."""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAYLOAD = ROOT / "files"
CONFIGS = {
    "CONFIG_OPLUS_SYSTEM_KERNEL_QCOM": "y",
    "CONFIG_OPLUS_FEATURE_SCHED_ASSIST": "y",
    "CONFIG_OPLUS_FEATURE_FRAME_BOOST": "y",
    "CONFIG_OPLUS_FEATURE_MULTI_FBG": "y",
    "CONFIG_OPLUS_CPU_AUDIO_PERF": "y",
    "CONFIG_UA_KERNEL_CPU_IOCTL": "y",
    "CONFIG_OPLUS_BINDER_STRATEGY": "y",
    "CONFIG_OPLUS_FEATURE_ABNORMAL_FLAG": "n",
    "CONFIG_OPLUS_FEATURE_TASK_SCHED": "n",
    "CONFIG_OPLUS_FEATURE_EAS_OPT": "n",
    "CONFIG_OPLUS_FEATURE_QOS_SCHED": "y",
    "CONFIG_OPLUS_CPU_FREQ_GOV_UAG": "n",
    "CONFIG_OPLUS_FEATURE_OCH": "n",
    "CONFIG_SCHED_WALT": "y",
}
ASSIGN = re.compile(r"^(CONFIG_[A-Za-z0-9_]+)=.*$")
UNSET = re.compile(r"^# (CONFIG_[A-Za-z0-9_]+) is not set$")

def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")

def append_once(path: Path, block: str) -> None:
    text = path.read_text(encoding="utf-8")
    if block in text:
        return
    write_text(path, text.rstrip("\n") + "\n" + block.rstrip("\n") + "\n")

def replace_once(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    if new in text:
        return
    if old not in text:
        raise RuntimeError(f"kernel anchor not found: {path}")
    write_text(path, text.replace(old, new, 1))

def update_defconfig(path: Path, configs: dict[str, str]) -> None:
    lines = path.read_text(encoding="utf-8").splitlines()
    for name, value in configs.items():
        lines = [line for line in lines if not (
            (ASSIGN.match(line) and ASSIGN.match(line).group(1) == name) or
            (UNSET.match(line) and UNSET.match(line).group(1) == name))]
        lines.append(f"{name}={value}")
    write_text(path, "\n".join(lines) + "\n")

def plan_files(common: Path, vermeer_walt: bool) -> list[tuple[Path, Path]]:
    plan = []
    for source in sorted(PAYLOAD.rglob("*")):
        if not source.is_file():
            continue
        if (not vermeer_walt and source.name != "Kconfig"
                and source.is_relative_to(PAYLOAD / "kernel/sched/walt")):
            continue
        destination = common / source.relative_to(PAYLOAD)
        if destination.exists():
            if destination.read_bytes() != source.read_bytes():
                raise RuntimeError(f"refusing to overwrite existing file: {destination}")
        else:
            plan.append((source, destination))
    return plan

def install_files(plan: list[tuple[Path, Path]]) -> None:
    for source, destination in plan:
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)

def apply(common: Path, *, vermeer_walt: bool = False) -> None:
    required = (
        "kernel/tracepoint.c",
        "kernel/Makefile",
        "kernel/sched/Makefile",
        "fs/proc/base.c",
        "fs/proc/Makefile",
        "init/Kconfig",
        "arch/arm64/configs/gki_defconfig",
    )
    if vermeer_walt:
        required += ("android/abi_gki_aarch64_oplus",)
    missing = [relative for relative in required if not (common / relative).is_file()]
    if missing:
        raise RuntimeError(f"kernel tree is missing required integration files: {missing}")
    walt_rule = "obj-$(CONFIG_SCHED_WALT) += walt/"
    sched_makefile = common / "kernel/sched/Makefile"
    if not vermeer_walt and walt_rule in sched_makefile.read_text(encoding="utf-8"):
        raise RuntimeError("use a clean kernel tree to switch back to vendor WALT")
    copy_plan = plan_files(common, vermeer_walt)
    tracepoint = common / "kernel/tracepoint.c"
    sys.path.insert(0, str((ROOT / "scripts").resolve()))
    from patch_tracepoint import patch as patch_tracepoint
    patch_tracepoint(tracepoint)
    replace_once(
        common / "fs/proc/base.c",
        "static const struct pid_entry tid_base_stuff[] = {\n",
        "extern const struct file_operations proc_oplus_ux_state_operations;\n"
        "\nstatic const struct pid_entry tid_base_stuff[] = {\n")
    replace_once(
        common / "fs/proc/base.c",
        "\tNOD(\"comm\",      S_IFREG|S_IRUGO|S_IWUSR,\n"
        "\t\t\t &proc_tid_comm_inode_operations,\n"
        "\t\t\t &proc_pid_set_comm_operations, {}),\n",
        "\tNOD(\"comm\",      S_IFREG|S_IRUGO|S_IWUSR,\n"
        "\t\t\t &proc_tid_comm_inode_operations,\n"
        "\t\t\t &proc_pid_set_comm_operations, {}),\n"
        "\tREG(\"ux_state\",  S_IRUGO|S_IWUGO, "
        "proc_oplus_ux_state_operations),\n")
    install_files(copy_plan)
    append_once(common / "kernel/Makefile",
                "# oplus_ux_scheduler: OPlus scheduler payload\nobj-y += oplus_cpu/")
    append_once(common / "fs/proc/Makefile", "obj-y += oplus_ux_state.o")
    append_once(common / "init/Kconfig",
                "# oplus_ux_scheduler: scheduler configuration\nsource \"kernel/oplus_cpu/Kconfig\"\nsource \"kernel/sched/walt/Kconfig\"")
    configs = CONFIGS.copy()
    if vermeer_walt:
        configs["CONFIG_SCHED_WALT"] = "m"
        append_once(sched_makefile, walt_rule)
        # GKI trims both the UX entry points and WALT exports used only by vendor modules.
        symbols = (ROOT / "scripts/vermeer-walt.symbols").read_text(encoding="utf-8")
        append_once(common / "android/abi_gki_aarch64_oplus", symbols)
    update_defconfig(common / "arch/arm64/configs/gki_defconfig", configs)

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel_root", type=Path)
    parser.add_argument("--vermeer-walt", action="store_true",
                        help="build sched-walt.ko for the K70 vendor ramdisk")
    args = parser.parse_args()
    root = args.kernel_root.resolve()
    common = root / "common"
    if not (common / "Makefile").is_file():
        print(f"error: invalid KERNEL_ROOT: {root}", file=sys.stderr)
        return 1
    try:
        apply(common, vermeer_walt=args.vermeer_walt)
    except (OSError, RuntimeError, ImportError, UnicodeError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print("oplus UX scheduler payload installed")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
