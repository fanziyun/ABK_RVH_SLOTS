#!/usr/bin/env python3

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import vendor_hook_owners  # noqa: E402


class FakeSymbol:
    def __init__(self, name: str, defined: bool = False) -> None:
        self.name = name
        self._section = 1 if defined else "SHN_UNDEF"

    def __getitem__(self, key: str):
        if key == "st_shndx":
            return self._section
        raise KeyError(key)


class FakeSymtab:
    def __init__(self, symbols) -> None:
        self._symbols = list(symbols)

    def iter_symbols(self):
        return iter(self._symbols)


class FakeElf:
    symbols: list[FakeSymbol] = []

    def __init__(self, stream) -> None:
        self.stream = stream

    def get_section_by_name(self, name: str):
        return FakeSymtab(self.symbols) if name == ".symtab" else None


class VendorHookOwnersTest(unittest.TestCase):
    def test_hooks_from_symbols_filters_undefined_vendor_tracepoints(self) -> None:
        symbols = [
            ("__tracepoint_android_rvh_enqueue_task", False),
            ("__tracepoint_android_vh_scheduler_tick", False),
            ("__tracepoint_android_rvh_enqueue_task", True),
            ("__tracepoint_sched_switch", False),
            ("android_rvh_probe_register", False),
            ("printk", False),
        ]
        hooks, registers_rvh = vendor_hook_owners.hooks_from_symbols(symbols)
        self.assertEqual(hooks, {
            "android_rvh_enqueue_task",
            "android_vh_scheduler_tick",
        })
        self.assertTrue(registers_rvh)

    def test_scan_module_reads_elf_symbol_table(self) -> None:
        symbols = [
            FakeSymbol("__tracepoint_android_rvh_wake_up_new_task"),
            FakeSymbol("__tracepoint_android_rvh_schedule"),
            FakeSymbol("__tracepoint_android_rvh_schedule", defined=True),
            FakeSymbol("android_rvh_probe_register"),
        ]
        FakeElf.symbols = symbols
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.ko"
            path.write_bytes(b"stub")
            with mock.patch.object(vendor_hook_owners, "ELFFile", FakeElf):
                hooks, registers_rvh = vendor_hook_owners.scan_module(path)
        self.assertEqual(hooks, {
            "android_rvh_wake_up_new_task",
            "android_rvh_schedule",
        })
        self.assertTrue(registers_rvh)

    def test_scan_tree_aggregates_hooks_and_registrants(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "metis.ko").write_bytes(b"")
            (root / "sched-walt.ko").write_bytes(b"")
            (root / "README.txt").write_text("not a module", encoding="utf-8")

            def fake_scan(path: Path):
                if path.name == "metis.ko":
                    return {"android_rvh_enqueue_task"}, True
                if path.name == "sched-walt.ko":
                    return {"android_rvh_enqueue_task", "android_rvh_schedule"}, False
                raise AssertionError(f"unexpected path {path}")

            with mock.patch.object(vendor_hook_owners, "scan_module", fake_scan):
                report = vendor_hook_owners.scan_tree([root])

        self.assertEqual(report["modules_scanned"], 2)
        self.assertEqual(report["hooks"], {
            "android_rvh_enqueue_task": ["metis.ko", "sched-walt.ko"],
            "android_rvh_schedule": ["sched-walt.ko"],
        })
        self.assertEqual(report["module_hooks"], {
            "metis.ko": ["android_rvh_enqueue_task"],
            "sched-walt.ko": ["android_rvh_enqueue_task", "android_rvh_schedule"],
        })
        self.assertEqual(report["rvh_registrants"], ["metis.ko"])


if __name__ == "__main__":
    unittest.main()
