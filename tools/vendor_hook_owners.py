#!/usr/bin/env python3
"""Scan kernel module .ko files for Android vendor hook consumers.

A module consumes a vendor hook when its ELF symbol table imports the
corresponding __tracepoint_android_{rvh,vh}_* symbol. The output is the JSON
form consumed by `hook_census.py --vendor-hooks`.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

try:
    from elftools.elf.elffile import ELFFile
except ImportError:  # pragma: no cover - surfaced in main()
    ELFFile = None

TRACEPOINT_PREFIX = "__tracepoint_"
HOOK_PREFIXES = ("android_rvh_", "android_vh_")
RVH_REGISTER_SYMBOL = "android_rvh_probe_register"


def hooks_from_symbols(symbols) -> tuple[set[str], bool]:
    hooks: set[str] = set()
    registers_rvh = False
    for name, is_defined in symbols:
        if is_defined:
            continue
        if name == RVH_REGISTER_SYMBOL:
            registers_rvh = True
            continue
        if not name.startswith(TRACEPOINT_PREFIX):
            continue
        hook = name[len(TRACEPOINT_PREFIX):]
        if hook.startswith(HOOK_PREFIXES):
            hooks.add(hook)
    return hooks, registers_rvh


def scan_module(path: Path) -> tuple[set[str], bool]:
    with path.open("rb") as stream:
        elf = ELFFile(stream)
        symtab = elf.get_section_by_name(".symtab")
        if symtab is None:
            return set(), False
        symbols = (
            (symbol.name, symbol["st_shndx"] != "SHN_UNDEF")
            for symbol in symtab.iter_symbols()
        )
        return hooks_from_symbols(symbols)


def scan_tree(roots: list[Path]) -> dict[str, object]:
    by_hook: dict[str, set[str]] = {}
    by_module: dict[str, set[str]] = {}
    rvh_registrants: set[str] = set()
    scanned = 0
    for root in roots:
        for path in sorted(root.rglob("*.ko")):
            scanned += 1
            try:
                hooks, registers_rvh = scan_module(path)
            except Exception as error:  # truncated or non-ELF ko should be visible
                print(f"warning: cannot scan {path}: {error}", file=sys.stderr)
                continue
            if hooks:
                by_module.setdefault(path.name, set()).update(hooks)
                for hook in hooks:
                    by_hook.setdefault(hook, set()).add(path.name)
            if registers_rvh:
                rvh_registrants.add(path.name)
    return {
        "modules_scanned": scanned,
        "hooks": {hook: sorted(modules) for hook, modules in sorted(by_hook.items())},
        "module_hooks": {name: sorted(hooks) for name, hooks in sorted(by_module.items())},
        "rvh_registrants": sorted(rvh_registrants),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("roots", nargs="+", type=Path, metavar="DIR",
                        help="module directory; may be given more than once")
    parser.add_argument("--out", type=Path, help="write JSON to this path")
    args = parser.parse_args()

    if ELFFile is None:
        print("error: pyelftools is required to scan ELF modules", file=sys.stderr)
        return 2
    missing = [str(root) for root in args.roots if not root.is_dir()]
    if missing:
        print(f"error: module directory not found: {missing}", file=sys.stderr)
        return 1

    report = scan_tree(args.roots)
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(text)
    print(f"scanned {report['modules_scanned']} modules, "
          f"{len(report['hooks'])} hooks, "
          f"{len(report['rvh_registrants'])} RVH registrants",
          file=sys.stderr if not args.out else sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
