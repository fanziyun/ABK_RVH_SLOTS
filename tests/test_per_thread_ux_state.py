from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "files/fs/proc/oplus_ux_state.c"
SA = ROOT / "files/kernel/oplus_cpu/sched/sched_assist/sa_sysfs.c"


class PerThreadUxStateTests(unittest.TestCase):
    def test_proc_node_is_added_to_every_task_directory(self) -> None:
        generator = (ROOT / "tools/generate_patchpack.py").read_text(encoding="utf-8")
        self.assertIn('REG(\\"ux_state\\",  S_IRUGO|S_IWUGO', generator)
        self.assertIn(
            "proc_oplus_ux_state_operations),",
            generator,
        )
        self.assertIn('"path": "common/fs/proc/Makefile"', generator)
        self.assertIn("obj-y += oplus_ux_state.o", generator)
        self.assertIn("const struct file_operations", CORE.read_text(encoding="utf-8"))

    def test_builtin_and_module_sched_assist_paths_use_exported_functions(self) -> None:
        source = CORE.read_text(encoding="utf-8")
        self.assertEqual(source.count("#if IS_BUILTIN(CONFIG_OPLUS_FEATURE_SCHED_ASSIST)"), 2)
        self.assertIn("state = oplus_proc_thread_ux_state_get(task);", source)
        self.assertIn(
            "ret = write_task_ux(task->tgid, task->pid, ux_state, from_sys_or_app);",
            source,
        )
        self.assertIn("symbol_get(oplus_proc_thread_ux_state_get)", source)
        self.assertIn("symbol_get(write_task_ux)", source)
        self.assertIn("current_uid().val == 0 || current_uid().val == 1000", source)
        self.assertIn(
            "set_state(task->tgid, task->pid, ux_state, from_sys_or_app)",
            source,
        )
        self.assertNotIn("set_state(task->tgid, task->pid, ux_state, false)", source)
        self.assertIn("symbol_put(write_task_ux)", source)
        self.assertIn("get_proc_task(file_inode(file))", source)
        self.assertIn("put_task_struct(task)", source)

    def test_unavailable_module_symbols_are_reported(self) -> None:
        source = CORE.read_text(encoding="utf-8")
        self.assertIn("if (!set_state)", source)
        self.assertIn("return -ENOENT", source)
        self.assertNotRegex(source, r"return count;\s*}\s*static\s+ssize_t")

    def test_input_is_numeric_bounded_and_module_getter_is_exported(self) -> None:
        core = CORE.read_text(encoding="utf-8")
        sa = SA.read_text(encoding="utf-8")
        self.assertIn("count >= sizeof(kernel_buf)", core)
        self.assertIn("kstrtoint(strstrip(kernel_buf), 10, &ux_state)", core)
        self.assertIn("ux_state < 0", core)
        self.assertIn("int oplus_proc_thread_ux_state_get", sa)
        self.assertIn("EXPORT_SYMBOL_GPL(oplus_proc_thread_ux_state_get)", sa)


if __name__ == "__main__":
    unittest.main()
