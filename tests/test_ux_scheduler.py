#!/usr/bin/env python3

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class UxSchedulerModuleTest(unittest.TestCase):
    def test_qcom_sched_assist_cannot_be_disabled_by_late_userspace_write(self) -> None:
        source = (ROOT / "files/kernel/oplus_cpu/sched/sched_assist/sa_sysfs.c").read_text(
            encoding="utf-8"
        )
        self.assertIn("if (!(val & FEATURE_COMMON))", source)
        self.assertIn("val |= FEATURE_COMMON", source)
        self.assertIn("ignoring disable request=%d from %s[%d]", source)

        init = (ROOT / "files/kernel/oplus_cpu/sched/sched_assist/sched_assist.c").read_text(
            encoding="utf-8"
        )
        self.assertIn("sched_assist_enable_default();", init)

    def test_payload_and_patchpack_are_closed(self) -> None:
        payload = sorted(path for path in (ROOT / "files").rglob("*") if path.is_file())
        spec = json.loads((ROOT / "patchpack.json").read_text(encoding="utf-8"))
        copies = {step["source"] for step in spec["steps"] if step["op"] == "copy"}
        expected = {path.relative_to(ROOT).as_posix() for path in payload
                    if not path.is_relative_to(ROOT / "files/kernel/sched/walt")
                    or path.name == "Kconfig"}
        self.assertEqual(copies, expected)
        self.assertIn("files/kernel/oplus_cpu/sched/sched_assist/Makefile", copies)
        self.assertIn("files/kernel/oplus_cpu/sched/frame_boost/Makefile", copies)
        self.assertIn("files/kernel/sched/walt/Kconfig", copies)
        self.assertNotIn("files/kernel/sched/walt/Makefile", copies)

    def test_kbuild_exports_repository_root_include_path(self) -> None:
        for relative in (
            "files/kernel/oplus_cpu/Makefile",
            "files/kernel/oplus_cpu/uad/Makefile",
        ):
            text = (ROOT / relative).read_text(encoding="utf-8")
            self.assertIn("LINUXINCLUDE += -I$(srctree)/", text)

    def test_multi_fbg_selects_matching_frameboost_and_uad_sources(self) -> None:
        frame_make = (ROOT / "files/kernel/oplus_cpu/sched/frame_boost/Makefile").read_text(encoding="utf-8")
        uad_make = (ROOT / "files/kernel/oplus_cpu/uad/Makefile").read_text(encoding="utf-8")
        selection = "ifneq ($(CONFIG_OPLUS_FEATURE_MULTI_FBG),)"
        self.assertIn(selection, frame_make)
        self.assertIn("./multi_rtg/frame_group.o", frame_make)
        self.assertIn("./frame_boost_V1/frame_group.o", frame_make)
        self.assertIn(selection, uad_make)
        self.assertIn("ua_ioctl/frame_boost/multi_rtg_ioctl.o", uad_make)
        self.assertIn("ua_ioctl/frame_boost/frame_ioctl_V1.o", uad_make)
        wrapper_headers = (
            ROOT / "files/kernel/oplus_cpu/sched/frame_boost/frame_boost.h",
            ROOT / "files/kernel/oplus_cpu/sched/frame_boost/frame_group.h",
            ROOT / "files/kernel/oplus_cpu/sched/frame_boost/frame_info.h",
            ROOT / "files/kernel/oplus_cpu/sched/frame_boost/frame_debug.h",
            ROOT / "files/kernel/oplus_cpu/sched/frame_boost/frame_boost_trace.h",
            ROOT / "files/kernel/oplus_cpu/uad/ua_ioctl/frame_ioctl.h",
        )
        for header in wrapper_headers:
            text = header.read_text(encoding="utf-8")
            self.assertIn("#if IS_ENABLED(CONFIG_OPLUS_FEATURE_MULTI_FBG)", text, header.name)
            self.assertNotIn("#ifdef CONFIG_OPLUS_FEATURE_MULTI_FBG", text, header.name)

    def test_ported_optional_subsystems_are_exposed(self) -> None:
        kconfig = (ROOT / "files/kernel/oplus_cpu/Kconfig").read_text(encoding="utf-8")
        for symbol in (
            "OPLUS_FEATURE_TASK_SCHED",
            "OPLUS_FEATURE_EAS_OPT",
            "OPLUS_FEATURE_FAKE_CAP",
            "OPLUS_CPUFREQ_IOWAIT_PROTECT",
            "OPLUS_FEATURE_QOS_SCHED",
        ):
            self.assertIn(f"config {symbol}", kconfig)
        for symbol in (
            "OPLUS_SCHED_TUNE",
            "OPLUS_FEATURE_VT_CAP",
        ):
            self.assertNotIn(f"config {symbol}", kconfig)
        self.assertIn('source "kernel/oplus_cpu/ipc/Kconfig"', kconfig)
        self.assertIn('source "kernel/oplus_cpu/oplus_overload/Kconfig"', kconfig)
        self.assertIn("config OPLUS_FEATURE_ABNORMAL_FLAG", (ROOT / "files/kernel/oplus_cpu/oplus_overload/Kconfig").read_text(encoding="utf-8"))
        self.assertIn("config OPLUS_BINDER_STRATEGY", (ROOT / "files/kernel/oplus_cpu/ipc/Kconfig").read_text(encoding="utf-8"))
        self.assertRegex(kconfig, r"(?s)config OPLUS_FEATURE_SCHED_DDL\n.*?default y")
        self.assertRegex(kconfig, r"(?s)config OPLUS_SCHED_GROUP_OPT\n.*?default y")

    def test_legacy_installer_is_idempotent_on_a_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            kernel_root = Path(directory) / "kernel"
            common = kernel_root / "common"
            (common / "kernel/sched").mkdir(parents=True)
            (common / "fs/proc").mkdir(parents=True)
            (common / "init").mkdir(parents=True)
            (common / "arch/arm64/configs").mkdir(parents=True)
            (common / "kernel/tracepoint.c").write_text(
                "static void *rvh_zalloc_funcs(int count) { return 0; }\n"
                "#define ANDROID_RVH_NR_PROBES_MAX\t2\n"
                "rvh_zalloc_funcs(ANDROID_RVH_NR_PROBES_MAX + 1);\n"
                "for (i = 0; i < ANDROID_RVH_NR_PROBES_MAX; i++) {}\n",
                encoding="utf-8",
            )
            (common / "kernel/Makefile").write_text("obj-y += sched/\n", encoding="utf-8")
            (common / "Makefile").write_text("VERSION = 5\nPATCHLEVEL = 15\nSUBLEVEL = 227\n", encoding="utf-8")
            (common / "kernel/sched/Makefile").write_text("obj-y += core.o\n", encoding="utf-8")
            (common / "fs/proc/Makefile").write_text("obj-y += base.o\n", encoding="utf-8")
            (common / "fs/proc/base.c").write_text(
                "static const struct pid_entry tid_base_stuff[] = {\n"
                "\tNOD(\"comm\",      S_IFREG|S_IRUGO|S_IWUSR,\n"
                "\t\t\t &proc_tid_comm_inode_operations,\n"
                "\t\t\t &proc_pid_set_comm_operations, {}),\n"
                "};\n", encoding="utf-8")
            (common / "init/Kconfig").write_text("mainmenu \"Linux\"\n", encoding="utf-8")
            (common / "arch/arm64/configs/gki_defconfig").write_text(
                "CONFIG_LOCAL_TEST=y\n", encoding="utf-8")
            command = [sys.executable, str(ROOT / "scripts/apply_ux_scheduler.py"), str(kernel_root)]
            for _ in range(2):
                result = subprocess.run(command, capture_output=True, text=True, check=False)
                self.assertEqual(result.returncode, 0, result.stderr)
            tracepoint = (common / "kernel/tracepoint.c").read_text(encoding="utf-8")
            self.assertIn("ANDROID_RVH_NR_PROBES_MAX\t3", tracepoint)
            self.assertEqual(tracepoint.count("oplus_ux_scheduler:"), 1)
            self.assertTrue((common / "kernel/oplus_cpu/sched/frame_boost/Makefile").is_file())
            self.assertFalse((common / "kernel/sched/walt/walt.c").exists())
            self.assertTrue((common / "kernel/sched/walt/Kconfig").is_file())
            self.assertEqual(
                (common / "fs/proc/base.c").read_text(encoding="utf-8").count('"ux_state"'),
                1,
            )
            self.assertIn(
                "obj-y += oplus_ux_state.o",
                (common / "fs/proc/Makefile").read_text(encoding="utf-8"),
            )
            config = (common / "arch/arm64/configs/gki_defconfig").read_text(encoding="utf-8")
            self.assertEqual(config.count("CONFIG_SCHED_WALT=m"), 0)
            self.assertEqual(config.count("CONFIG_SCHED_WALT=y"), 1)
            self.assertEqual(config.count("CONFIG_OPLUS_CPU_FREQ_GOV_UAG=n"), 1)
            self.assertEqual(config.count("CONFIG_OPLUS_FEATURE_OCH=n"), 1)
            self.assertEqual(config.count("CONFIG_OPLUS_CPU_AUDIO_PERF=y"), 1)
            self.assertEqual(config.count("CONFIG_LOCAL_TEST=y"), 1)

            kmi = common / "android/abi_gki_aarch64_oplus"
            kmi.parent.mkdir()
            kmi.write_text("[abi_symbol_list]\n  existing_symbol\n", encoding="utf-8")
            for _ in range(2):
                subprocess.run(command + ["--vermeer-walt"], check=True, capture_output=True)
            self.assertTrue((common / "kernel/sched/walt/walt.c").is_file())
            config = (common / "arch/arm64/configs/gki_defconfig").read_text(encoding="utf-8")
            self.assertNotIn("CONFIG_SCHED_WALT=y", config)
            self.assertEqual(config.count("CONFIG_SCHED_WALT=m"), 1)
            makefile = (common / "kernel/sched/Makefile").read_text(encoding="utf-8")
            self.assertEqual(makefile.count("obj-$(CONFIG_SCHED_WALT) += walt/"), 1)
            symbols = kmi.read_text(encoding="utf-8").splitlines()
            for name in ("existing_symbol", "register_mi_update_fravg", "fbg_game_ed", "test_task_ux"):
                self.assertEqual(symbols.count("  " + name), 1)

    def test_installer_preflights_conflicts_before_patching(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            kernel_root = Path(directory) / "kernel"
            common = kernel_root / "common"
            for relative in (
                "kernel/sched",
                "fs/proc",
                "kernel/oplus_cpu",
                "init",
                "arch/arm64/configs",
            ):
                (common / relative).mkdir(parents=True, exist_ok=True)
            tracepoint = common / "kernel/tracepoint.c"
            original = (
                "static void *rvh_zalloc_funcs(int count) { return 0; }\n"
                "#define ANDROID_RVH_NR_PROBES_MAX\t2\n"
                "rvh_zalloc_funcs(ANDROID_RVH_NR_PROBES_MAX + 1);\n"
                "for (i = 0; i < ANDROID_RVH_NR_PROBES_MAX; i++) {}\n"
            )
            tracepoint.write_text(original, encoding="utf-8")
            (common / "Makefile").write_text("VERSION = 5\n", encoding="utf-8")
            for relative in (
                "kernel/Makefile",
                "kernel/sched/Makefile",
                "fs/proc/Makefile",
                "init/Kconfig",
                "arch/arm64/configs/gki_defconfig",
            ):
                (common / relative).write_text("", encoding="utf-8")
            (common / "fs/proc/base.c").write_text(
                "static const struct pid_entry tid_base_stuff[] = {\n"
                "\tNOD(\"comm\",      S_IFREG|S_IRUGO|S_IWUSR,\n"
                "\t\t\t &proc_tid_comm_inode_operations,\n"
                "\t\t\t &proc_pid_set_comm_operations, {}),\n"
                "};\n", encoding="utf-8")
            conflict = common / "kernel/oplus_cpu/Kconfig"
            conflict.write_text("config UNRELATED\n", encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts/apply_ux_scheduler.py"), str(kernel_root)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("refusing to overwrite existing file", result.stderr)
            self.assertEqual(tracepoint.read_text(encoding="utf-8"), original)
            self.assertFalse((common / "kernel/oplus_cpu/Makefile").exists())

    def test_patchpack_replay_matches_legacy_installer(self) -> None:
        spec = json.loads((ROOT / "patchpack.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory) / "base"
            legacy = Path(directory) / "legacy"
            replay = Path(directory) / "replay"
            common = base / "common"
            for relative in ("kernel/sched", "fs/proc", "init", "arch/arm64/configs"):
                (common / relative).mkdir(parents=True, exist_ok=True)
            (common / "Makefile").write_text(
                "VERSION = 5\nPATCHLEVEL = 15\nSUBLEVEL = 227\n", encoding="utf-8", newline="\n")
            (common / "kernel/tracepoint.c").write_text(
                "static void *rvh_zalloc_funcs(int count) { return 0; }\n"
                "#define ANDROID_RVH_NR_PROBES_MAX\t2\n"
                "rvh_zalloc_funcs(ANDROID_RVH_NR_PROBES_MAX + 1);\n"
                "for (i = 0; i < ANDROID_RVH_NR_PROBES_MAX; i++) {}\n", encoding="utf-8", newline="\n")
            (common / "kernel/Makefile").write_text("obj-y += sched/\n", encoding="utf-8", newline="\n")
            (common / "kernel/sched/Makefile").write_text("obj-y += core.o\n", encoding="utf-8", newline="\n")
            (common / "fs/proc/Makefile").write_text("obj-y += base.o\n", encoding="utf-8", newline="\n")
            (common / "fs/proc/base.c").write_text(
                "static const struct pid_entry tid_base_stuff[] = {\n"
                "\tNOD(\"comm\",      S_IFREG|S_IRUGO|S_IWUSR,\n"
                "\t\t\t &proc_tid_comm_inode_operations,\n"
                "\t\t\t &proc_pid_set_comm_operations, {}),\n"
                "};\n", encoding="utf-8", newline="\n")
            (common / "init/Kconfig").write_text("mainmenu \"Linux\"\n", encoding="utf-8", newline="\n")
            (common / "arch/arm64/configs/gki_defconfig").write_text(
                "CONFIG_LOCAL_TEST=y\n", encoding="utf-8", newline="\n")
            shutil.copytree(base, legacy)
            shutil.copytree(base, replay)
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts/apply_ux_scheduler.py"), str(legacy)],
                capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)

            target = replay / "common"
            for step in spec["steps"]:
                path = target / step["path"].removeprefix("common/")
                if step["op"] == "replace":
                    text = path.read_text(encoding="utf-8")
                    self.assertIn(step["old"], text)
                    path.write_text(text.replace(step["old"], step["new"], 1), encoding="utf-8", newline="\n")
                elif step["op"] == "copy":
                    source = ROOT / step["source"]
                    self.assertFalse(path.exists(), str(path))
                    path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, path)
                elif step["op"] == "append":
                    text = path.read_text(encoding="utf-8")
                    if step["text"] not in text:
                        path.write_text(text.rstrip("\n") + "\n" + step["text"] + "\n", encoding="utf-8", newline="\n")
                elif step["op"] == "config":
                    lines = path.read_text(encoding="utf-8").splitlines()
                    for name, value in step["values"].items():
                        lines = [line for line in lines if not line.startswith(name + "=")
                                 and line != f"# {name} is not set"]
                        lines.append(f"{name}={value}")
                    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
                else:
                    self.fail(f"unsupported operation {step['op']}")

            def snapshot(root: Path) -> dict[str, bytes]:
                common_root = root / "common"
                return {p.relative_to(common_root).as_posix(): p.read_bytes()
                        for p in common_root.rglob("*") if p.is_file()}

            self.assertEqual(snapshot(legacy), snapshot(replay))

    def test_root_integration_steps_and_configs(self) -> None:
        spec = json.loads((ROOT / "patchpack.json").read_text(encoding="utf-8"))
        steps = spec["steps"]
        append_text = "\\n".join(step["text"] for step in steps if step["op"] == "append")
        self.assertIn('source "kernel/oplus_cpu/Kconfig"', append_text)
        self.assertIn('source "kernel/sched/walt/Kconfig"', append_text)
        self.assertNotIn("obj-$(CONFIG_SCHED_WALT) += walt/", append_text)
        configs = {}
        for step in steps:
            if step["op"] == "config":
                configs.update(step["values"])
        self.assertEqual(configs["CONFIG_OPLUS_FEATURE_SCHED_ASSIST"], "y")
        self.assertEqual(configs["CONFIG_OPLUS_FEATURE_FRAME_BOOST"], "y")
        self.assertEqual(configs["CONFIG_OPLUS_FEATURE_MULTI_FBG"], "y")
        self.assertEqual(configs["CONFIG_OPLUS_CPU_AUDIO_PERF"], "y")
        self.assertEqual(configs["CONFIG_UA_KERNEL_CPU_IOCTL"], "y")
        self.assertEqual(configs["CONFIG_OPLUS_BINDER_STRATEGY"], "y")
        self.assertEqual(configs["CONFIG_OPLUS_FEATURE_ABNORMAL_FLAG"], "n")
        self.assertEqual(configs["CONFIG_OPLUS_FEATURE_TASK_SCHED"], "n")
        self.assertEqual(configs["CONFIG_OPLUS_FEATURE_EAS_OPT"], "n")
        self.assertEqual(configs["CONFIG_OPLUS_FEATURE_QOS_SCHED"], "y")
        self.assertEqual(configs["CONFIG_OPLUS_CPU_FREQ_GOV_UAG"], "n")
        self.assertEqual(configs["CONFIG_OPLUS_FEATURE_OCH"], "n")
        self.assertEqual(configs["CONFIG_SCHED_WALT"], "y")

    def test_binder_async_state_owns_objects_outside_transaction_vendor_data(self) -> None:
        source = (ROOT / "files/kernel/oplus_cpu/ipc/binder_sched.c").read_text(
            encoding="utf-8")
        header = (ROOT / "files/kernel/oplus_cpu/ipc/binder_sched.h").read_text(
            encoding="utf-8")
        free_handler = source.split(
            "static void android_vh_free_oplus_binder_struct_handler", 1)[1].split(
            "static bool binder_dynamic_enqueue_work_ilocked", 1)[0]

        self.assertIn("DEFINE_HASHTABLE(oplus_binder_struct_table", source)
        self.assertIn("hash_add(oplus_binder_struct_table", source)
        self.assertIn("hash_del(&obs->node)", free_handler)
        self.assertIn("obs->transaction == t", free_handler)
        self.assertNotIn("t->android_vendor_data1", free_handler)
        self.assertIn("struct hlist_node node;", header)
        self.assertIn("bool not_async_ux;", header)

    def test_sched_boost_hint_sidecar_consumes_shared_page_without_vendor_walt_source(self) -> None:
        source = (ROOT / "files/kernel/oplus_cpu/sched_boost_hint.c").read_text(
            encoding="utf-8")
        makefile = (ROOT / "files/kernel/oplus_cpu/Makefile").read_text(
            encoding="utf-8")

        self.assertIn(".name = \"sched_boost\"", source)
        self.assertIn("sched_boost_hint_active(task_pid_nr(p))", source)
        self.assertIn("register_trace_android_rvh_select_task_rq_fair", source)
        self.assertIn("register_module_notifier", source)
        self.assertIn('!strcmp(module->name, "sched_walt")', source)
        self.assertLess(source.index("ret = misc_register(&sched_boost_hint_dev)"),
                        source.index("ret = register_module_notifier"))
        self.assertIn("arch_scale_cpu_capacity(cpu)", source)
        self.assertIn("obj-$(CONFIG_OPLUS_FEATURE_SCHED_ASSIST) += sched_boost_hint.o",
                      makefile)
        self.assertNotIn("obj-$(CONFIG_SCHED_WALT) += walt/", makefile)

    def test_no_sailboat_dependency_in_root_runtime_files(self) -> None:
        for relative in ("setup.sh", "scripts/apply_ux_scheduler.py", "module.conf"):
            self.assertNotIn("Sailboat_kernel_5.15", (ROOT / relative).read_text(encoding="utf-8"))
        self.assertFalse((ROOT / "Sailboat_kernel_5.15").exists())

    def test_payload_include_paths_are_root_relative(self) -> None:
        source_files = [path for path in (ROOT / "files").rglob("*") if path.suffix in {".c", ".h"}]
        text = "\n".join(path.read_text(encoding="utf-8") for path in source_files)
        self.assertNotIn("#include <../kernel/oplus_cpu", text)
        self.assertNotIn("#include <../fs/proc", text)
        self.assertNotIn("#include <include/linux/sched.h>", text)


if __name__ == "__main__":
    unittest.main()
