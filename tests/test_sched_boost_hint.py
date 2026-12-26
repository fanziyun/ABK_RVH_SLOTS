from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
WALT = ROOT / "files/kernel/sched/walt"
SOURCE = WALT / "sched_boost_hint.c"
SIDECAR = ROOT / "files/kernel/oplus_cpu/sched_boost_hint.c"


class SchedBoostHintTests(unittest.TestCase):
    def test_matches_coloros_shared_page_protocol(self) -> None:
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn("#define SCHED_BOOST_HINT_SLOTS\t3", source)
        self.assertRegex(
            source,
            r"struct sched_boost_hint_slot \{\s+u32 active;\s+s32 tid;\s+\};",
        )
        self.assertIn('.name = "sched_boost"', source)
        self.assertIn(".mode = 0666", source)
        self.assertIn("vma->vm_pgoff", source)
        self.assertIn("size > PAGE_SIZE", source)
        self.assertIn("remap_pfn_range", source)

    def test_consumer_uses_active_tid_not_a_placeholder(self) -> None:
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn("READ_ONCE(hints->slots[slot].active)", source)
        self.assertIn("READ_ONCE(hints->slots[slot].tid)", source)
        self.assertIn("tid_before == tid", source)
        self.assertNotRegex(source, r"return\s+true;\s*}\s*return\s+true;")

    def test_walt_applies_ported_per_task_boost(self) -> None:
        header = (WALT / "walt.h").read_text(encoding="utf-8")
        walt = (WALT / "walt.c").read_text(encoding="utf-8")
        makefile = (WALT / "Makefile").read_text(encoding="utf-8")
        self.assertIn("sched_boost_hint_active(task_pid_nr(p))", header)
        self.assertIn("return TASK_BOOST_STRICT_MAX", header)
        self.assertIn("sched_boost_hint_init()", walt)
        self.assertIn("sched_boost_hint.o", makefile)

    def test_device_failure_does_not_block_walt_setup(self) -> None:
        source = (WALT / "walt.c").read_text(encoding="utf-8")
        self.assertRegex(
            source,
            r"ret = sched_boost_hint_init\(\);\s+"
            r"if \(ret\)\s+pr_warn\(",
        )
        self.assertNotRegex(
            source,
            r"ret = sched_boost_hint_init\(\);\s+if \(ret\)\s+return ret;",
        )

    def test_sidecar_attempts_registration_when_vendor_walt_is_already_live(self) -> None:
        source = SIDECAR.read_text(encoding="utf-8")
        self.assertIn("register_module_notifier", source)
        self.assertIn("schedule_delayed_work(&sched_boost_hint_register_work", source)
        self.assertIn("attempting vendor WALT hook registration", source)


if __name__ == "__main__":
    unittest.main()
