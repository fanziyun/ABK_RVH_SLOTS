#!/usr/bin/env python3

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/patch_tracepoint.py"
SAMPLE = """\
static void *rvh_zalloc_funcs(int count)
{
\treturn kzalloc(sizeof(struct tracepoint_func) * count, GFP_KERNEL);
}

#define ANDROID_RVH_NR_PROBES_MAX\t2
static int rvh_func_add(struct tracepoint *tp, struct tracepoint_func *func)
{
\ttp->funcs = rvh_zalloc_funcs(ANDROID_RVH_NR_PROBES_MAX + 1);
}

for (i = 0; i < ANDROID_RVH_NR_PROBES_MAX; i++) {
\tif (!tp->funcs[i].func)
}
"""


class PatchTracepointTest(unittest.TestCase):
    def run_patch(self, path: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(path)],
            check=False,
            capture_output=True,
            text=True,
        )

    def test_patch_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tracepoint.c"
            path.write_text(SAMPLE, encoding="utf-8")

            first = self.run_patch(path)
            self.assertEqual(first.returncode, 0, first.stderr)
            patched = path.read_text(encoding="utf-8")
            self.assertIn("#define ANDROID_RVH_NR_PROBES_MAX\t3", patched)
            self.assertIn("oplus_ux_scheduler", patched)

            second = self.run_patch(path)
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertIn("already patched", second.stdout)
            self.assertEqual(path.read_text(encoding="utf-8"), patched)

    def test_rejects_unknown_source_shape(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tracepoint.c"
            path.write_text("#define ANDROID_RVH_NR_PROBES_MAX 7\n", encoding="utf-8")

            result = self.run_patch(path)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("expected one", result.stderr)


if __name__ == "__main__":
    unittest.main()
