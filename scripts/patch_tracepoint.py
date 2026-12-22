#!/usr/bin/env python3
"""Expand Android RVH callbacks from two to three in kernel/tracepoint.c."""

from __future__ import annotations

import re
import sys
from pathlib import Path


OLD = "#define ANDROID_RVH_NR_PROBES_MAX\t2\n"
NEW = (
    "/* oplus_ux_scheduler: allow three Android RVH callbacks per tracepoint */\n"
    "#define ANDROID_RVH_NR_PROBES_MAX\t3\n"
)
DEFINE_RE = re.compile(r"^#define ANDROID_RVH_NR_PROBES_MAX\s+(\d+)\s*$", re.MULTILINE)


def patch(path: Path) -> bool:
    text = path.read_text(encoding="utf-8")
    matches = DEFINE_RE.findall(text)
    if matches == ["3"]:
        return False
    if matches != ["2"]:
        raise ValueError(
            f"{path}: expected one ANDROID_RVH_NR_PROBES_MAX definition with value 2, got {matches}"
        )
    if OLD not in text:
        raise ValueError(f"{path}: RVH definition does not have the expected tabbed form")

    required = (
        "rvh_zalloc_funcs(ANDROID_RVH_NR_PROBES_MAX + 1)",
        "for (i = 0; i < ANDROID_RVH_NR_PROBES_MAX; i++)",
    )
    missing = [anchor for anchor in required if anchor not in text]
    if missing:
        raise ValueError(f"{path}: RVH allocator implementation is missing: {missing}")

    path.write_text(text.replace(OLD, NEW, 1), encoding="utf-8", newline="\n")
    return True


def main() -> int:
    if len(sys.argv) != 2:
        print(f"usage: {sys.argv[0]} TRACEPOINT_C", file=sys.stderr)
        return 2

    path = Path(sys.argv[1])
    if not path.is_file():
        print(f"error: file not found: {path}", file=sys.stderr)
        return 1
    try:
        changed = patch(path)
    except (OSError, UnicodeError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    print("patched" if changed else "already patched")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
