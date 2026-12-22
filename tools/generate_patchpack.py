#!/usr/bin/env python3
"""Generate the root ABK patchpack from the standalone kernel payload."""

from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PAYLOAD = ROOT / "files"
NL = chr(10)
TAB = chr(9)


def main() -> None:
    steps = [{
        "op": "replace",
        "path": "common/kernel/tracepoint.c",
        "old": "#define ANDROID_RVH_NR_PROBES_MAX" + TAB + "2" + NL,
        "new": "/* oplus_ux_scheduler: allow three Android RVH callbacks per tracepoint */" + NL
               + "#define ANDROID_RVH_NR_PROBES_MAX" + TAB + "3" + NL,
    }]
    for source in sorted(PAYLOAD.rglob("*")):
        if source.is_file():
            relative = source.relative_to(ROOT).as_posix()
            target = source.relative_to(PAYLOAD).as_posix()
            steps.append({"op": "copy", "source": relative,
                          "path": "common/" + target})
    steps.extend([
        {"op": "replace", "path": "common/fs/proc/base.c",
         "old": "static const struct pid_entry tid_base_stuff[] = {\n",
         "new": "extern const struct file_operations proc_oplus_ux_state_operations;\n"
                + NL + "static const struct pid_entry tid_base_stuff[] = {\n"},
        {"op": "replace", "path": "common/fs/proc/base.c",
         "old": "\tNOD(\"comm\",      S_IFREG|S_IRUGO|S_IWUSR,\n"
                "\t\t\t &proc_tid_comm_inode_operations,\n"
                "\t\t\t &proc_pid_set_comm_operations, {}),\n",
         "new": "\tNOD(\"comm\",      S_IFREG|S_IRUGO|S_IWUSR,\n"
                "\t\t\t &proc_tid_comm_inode_operations,\n"
                "\t\t\t &proc_pid_set_comm_operations, {}),\n"
                + "\tREG(\"ux_state\",  S_IRUGO|S_IWUGO, "
                  "proc_oplus_ux_state_operations),\n"},
        {"op": "append", "path": "common/kernel/Makefile",
         "text": NL.join(("# oplus_ux_scheduler: OPlus scheduler payload", "obj-y += oplus_cpu/"))},
        {"op": "append", "path": "common/kernel/sched/Makefile",
         "text": NL.join(("# oplus_ux_scheduler: WALT scheduler payload", "obj-$(CONFIG_SCHED_WALT) += walt/"))},
        {"op": "append", "path": "common/fs/proc/Makefile",
         "text": "obj-y += oplus_ux_state.o"},
        {"op": "append", "path": "common/init/Kconfig",
         "text": NL.join(("# oplus_ux_scheduler: scheduler configuration",
                           'source "kernel/oplus_cpu/Kconfig"',
                           'source "kernel/sched/walt/Kconfig"'))},
        {"op": "config", "path": "common/arch/arm64/configs/gki_defconfig",
         "values": {
             "CONFIG_OPLUS_SYSTEM_KERNEL_QCOM": "y",
             "CONFIG_OPLUS_FEATURE_SCHED_ASSIST": "m",
             "CONFIG_OPLUS_FEATURE_FRAME_BOOST": "m",
             "CONFIG_OPLUS_FEATURE_MULTI_FBG": "m",
             "CONFIG_OPLUS_CPU_AUDIO_PERF": "m",
             "CONFIG_UA_KERNEL_CPU_IOCTL": "m",
            "CONFIG_OPLUS_BINDER_STRATEGY": "m",
            "CONFIG_OPLUS_FEATURE_ABNORMAL_FLAG": "m",
            "CONFIG_OPLUS_FEATURE_TASK_SCHED": "m",
            "CONFIG_OPLUS_FEATURE_EAS_OPT": "m",
            "CONFIG_OPLUS_FEATURE_QOS_SCHED": "m",
            "CONFIG_OPLUS_CPU_FREQ_GOV_UAG": "m",
            "CONFIG_UAG_NONLINEAR_FREQ_CTL": "y",
            "CONFIG_OPLUS_UAG_USE_TL": "y",
            "CONFIG_OPLUS_UAG_AMU_AWARE": "y",
            "CONFIG_OPLUS_MULTI_LV_TL": "y",
            "CONFIG_OPLUS_UAG_SOFT_LIMIT": "y",
            "CONFIG_OPLUS_FEATURE_OCH": "m",
             "CONFIG_SCHED_WALT": "m",
         }},
    ])
    output = {"format": 1, "kernels": ["5.15"], "steps": steps}
    (ROOT / "patchpack.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2) + NL,
        encoding="utf-8")


if __name__ == "__main__":
    main()
