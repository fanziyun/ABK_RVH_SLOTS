#!/usr/bin/env python3
"""Export the Python graft registry as an ABK declarative module.

ABK now consumes ``module.prop`` + ``patchpack.json`` (ops: replace, copy,
append, config) and no longer runs an external module's setup.sh.  This tool
replays the existing Python children and file overlays on a pristine
reference tree and records the resulting edits as patchpack steps, one child
tag per module-set entry (stable_backport_core / stable_perf_backport /
stable_display_fix).

Usage:
  python3 tools/export_patchpack.py --tree build/abk-trees/226 --write
  python3 tools/export_patchpack.py --tree build/abk-trees/226 --check
  python3 tools/export_patchpack.py --tree build/abk-trees/226 --verify
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "scripts"
sys.path.insert(0, str(SCRIPTS))

import abk_common as common  # noqa: E402
from abk_backport_engine import GraftContext  # noqa: E402

CHILDREN = (
    ("stable_backport_core", "abk_stable_core"),
    ("stable_perf_backport", "abk_stable_perf"),
    ("stable_display_fix", "abk_stable_display"),
    ("oplus_ux_sched", "abk_oplus_ux"),
    ("oplus_ux_walt", "abk_oplus_ux"),
)

DEFCONFIG_REL = "arch/arm64/configs/gki_defconfig"
# Changes closer than 2 * MERGE_LINES belong to one step.
MERGE_LINES = 3


class ExportError(RuntimeError):
    pass


class RecordingContext(GraftContext):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.ops = []

    @staticmethod
    def _rel(rel):
        return rel.replace("\\", "/")

    def path(self, rel):
        return super().path(self._rel(rel))

    def read(self, rel):
        return super().read(self._rel(rel))

    def write(self, rel, text):
        rel = self._rel(rel)
        before = self._texts.get(rel)
        if before is None:
            before = common.read_text(self.path(rel))
        if before != text:
            self.ops.append((rel, before, text))
        super().write(rel, text)


def _default_env():
    saved = {}
    wanted = {
        "SAIL_515_XR_ZRAM": "1",
        "ABK_515_DEFCONFIG_ALIGN": None,
        "SAIL_515_DEFCONFIG_ROM": None,
        "ABK_515_DEFCONFIG_ROM": None,
        "ABK_515_DEFCONFIG_PSI": None,
    }
    for key, value in wanted.items():
        saved[key] = os.environ.get(key)
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
    return saved


def _restore_env(saved):
    for key, value in saved.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


def copy_tree(src, dst):
    for path in Path(src).rglob("*"):
        if not path.is_file() or path.name.endswith(".abk-orig"):
            continue
        rel = path.relative_to(src)
        target = Path(dst) / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)


def snapshot(root):
    files = {}
    for path in sorted(Path(root).rglob("*")):
        if path.is_file() and not path.name.endswith(".abk-orig"):
            files[path.relative_to(root).as_posix()] = path.read_bytes()
    return files


def config_settings(text):
    settings = {}
    for line in text.splitlines():
        if line.startswith("CONFIG_") and "=" in line:
            key, _, value = line.partition("=")
            settings[key] = value
        elif line.startswith("# CONFIG_") and line.endswith(" is not set"):
            key = line[2:].split(" ", 1)[0]
            settings[key] = None
    return settings


def config_delta(rel, before, after):
    old = config_settings(before)
    new = config_settings(after)
    changed = {}
    for key, value in new.items():
        if value is not None and old.get(key) != value:
            changed[key] = value
    for key in old:
        if key not in new or new[key] is None:
            if old[key] is not None:
                raise ExportError(f"{rel}: unexpected config removal {key}")
    return changed


def _merge_clusters(changes, context):
    clusters = []
    for change in changes:
        if clusters:
            prev = clusters[-1]
            if (change[0] - prev[1] < 2 * context
                    and change[2] - prev[3] < 2 * context):
                clusters[-1] = (prev[0], change[1], prev[2], change[3])
                continue
        clusters.append(change)
    return clusters


def diff_to_replaces(before, after):
    if before == after:
        return []
    old_lines = before.splitlines(keepends=True)
    new_lines = after.splitlines(keepends=True)
    matcher = difflib.SequenceMatcher(None, old_lines, new_lines, autojunk=False)
    opcodes = matcher.get_opcodes()
    changes = [(i1, i2, j1, j2) for tag, i1, i2, j1, j2 in opcodes if tag != "equal"]
    if not changes:
        return []
    clusters = _merge_clusters(changes, MERGE_LINES)

    # Context available immediately before/after each cluster lives in the
    # equal opcode bordering it.  Track the equal blocks by scanning opcodes.
    equal_before = {}
    equal_after = {}
    prev_change_end = 0
    for index, opcode in enumerate(opcodes):
        tag, i1, i2, j1, j2 = opcode
        if tag == "equal":
            continue
        # equal block immediately before this change opcode
        if index > 0 and opcodes[index - 1][0] == "equal":
            eq = opcodes[index - 1]
            equal_before[(i1, i2, j1, j2)] = (i1 - eq[1], j1 - eq[3])
        else:
            equal_before[(i1, i2, j1, j2)] = (0, 0)
        if index + 1 < len(opcodes) and opcodes[index + 1][0] == "equal":
            eq = opcodes[index + 1]
            equal_after[(i1, i2, j1, j2)] = (eq[2] - i2, eq[4] - j2)
        else:
            equal_after[(i1, i2, j1, j2)] = (0, 0)

    def bounds(cluster):
        i1, i2, j1, j2 = cluster
        first = next(c for c in changes if c[0] == i1 and c[2] == j1)
        last = next(c for c in changes if c[1] == i2 and c[3] == j2)
        before_a, before_b = equal_before[first]
        after_a, after_b = equal_after[last]
        return min(before_a, before_b), min(after_a, after_b)

    current = before
    steps = []
    for cluster in clusters:
        i1, i2, j1, j2 = cluster
        max_before, max_after = bounds(cluster)
        chosen = None
        for extra in range(0, max(max_before, max_after) + 1):
            cb = min(extra, max_before)
            ca = min(extra, max_after)
            old = "".join(old_lines[i1 - cb:i2 + ca])
            new = "".join(new_lines[j1 - cb:j2 + ca])
            if old and old != new and current.count(old) == 1:
                chosen = (old, new)
                break
        if chosen is None:
            steps.append((current, after))
            current = after
            break
        old, new = chosen
        current = current.replace(old, new, 1)
        steps.append((old, new))
    if current != after:
        steps = [(before, after)]
    return steps


class StepBuilder:
    def __init__(self):
        self.steps = []
        self.configs = {}

    def add_replace(self, rel, old, new, child, guard=None):
        step = {
            "op": "replace",
            "path": "common/" + rel,
            "old": old,
            "new": new,
            "child": child,
        }
        if guard is not None:
            step["when"] = guard
        self.steps.append(step)

    def add_copy(self, rel, child):
        source = REPO / "files" / rel
        if not source.is_file():
            raise ExportError(f"{rel}: new file has no files/ payload: {source}")
        self.steps.append({
            "op": "copy",
            "source": "files/" + rel,
            "path": "common/" + rel,
            "child": child,
        })

    def add_configs(self, values, child):
        if values:
            for key, value in values.items():
                previous = self.configs.get(key)
                if previous is not None and previous[0] != value:
                    raise ExportError(
                        f"conflicting config {key}: {previous[1]} vs {child}")
                self.configs[key] = (value, child)
            self.steps.append({
                "op": "config",
                "path": "common/" + DEFCONFIG_REL,
                "values": dict(values),
                "child": child,
            })

    def add_append(self, rel, text, child):
        self.steps.append({
            "op": "append",
            "path": "common/" + rel,
            "text": text,
            "child": child,
        })

    def add_diff(self, rel, before, after, child, guard=None, whole_file=False):
        if whole_file:
            self.add_replace(rel, before, after, child, guard=guard)
            return
        for old, new in diff_to_replaces(before, after):
            self.add_replace(rel, old, new, child, guard=guard)


def run_child_engine(module_name, child, work):
    module = __import__(module_name)
    defconfig = Path(work) / DEFCONFIG_REL
    ctx = RecordingContext(work, "", "android13-5.15", defconfig=defconfig)
    for group in module.PATCH_GROUPS:
        ctx.ops = []
        result = group.run(ctx)
        status = result["status"]
        if status not in ("applied", "already_present", "partial"):
            raise ExportError(
                f"{child}/{group.key}: {status}: {result['detail']}")
        if status in ("applied", "partial") and not ctx.ops:
            raise ExportError(f"{child}/{group.key}: reported {status} without writes")
        yield group.key, ctx.ops


def apply_overlay(child, work, builder):
    before = snapshot(work)
    if child == "stable_backport_core":
        # of/address.c pre-rework ranges parser (gated like stable_backport.sh).
        target = Path(work) / "drivers/of/address.c"
        overlay = REPO / "files/drivers/of/address.c"
        text = target.read_bytes().decode("utf-8")
        if "flag_cells" in text or '"default-flags"' in text:
            if overlay.read_bytes() != target.read_bytes():
                target.write_bytes(overlay.read_bytes())
        # iorap2
        import abk_iorap2_overlay
        abk_iorap2_overlay.overlay(work, Path(work) / DEFCONFIG_REL, "y")
        # dynamic readahead
        import abk_dynamic_readahead_overlay
        abk_dynamic_readahead_overlay.overlay(
            work, Path(work) / DEFCONFIG_REL, "y")
        # smart cache (XR tier is the default)
        import abk_smart_cache_overlay
        abk_smart_cache_overlay.overlay(work, Path(work) / DEFCONFIG_REL, "y")
    elif child == "stable_perf_backport":
        target = Path(work) / "drivers/input/moon_kmsg.c"
        overlay = REPO / "files/drivers/input/moon_kmsg.c"
        target.write_bytes(overlay.read_bytes())
        makefile = Path(work) / "drivers/input/Makefile"
        marker = "# sailboat_moon_kmsg: power-key kernel log dump"
        text = makefile.read_bytes().decode("utf-8")
        if marker not in text:
            text += "\n" + marker + "\nobj-y += moon_kmsg.o\n"
            makefile.write_bytes(text.encode("utf-8"))
    elif child in ("oplus_ux_sched", "oplus_ux_walt"):
        source = REPO / "files/kernel/oplus_cpu"
        target = Path(work) / "kernel/oplus_cpu"
        copy_tree(source, target)
        builder.add_append(
            "kernel/Makefile",
            "# sailboat_oplus_ux_sched: OPPO/OnePlus scheduler modules\n"
            "obj-y += oplus_cpu/\n",
            child)
        builder.add_append(
            "init/Kconfig",
            "# sailboat_oplus_ux_sched: OPPO/OnePlus scheduler options\n"
            'source "kernel/oplus_cpu/Kconfig"',
            child)
        builder.add_configs({
            "CONFIG_OPLUS_FEATURE_SCHED_ASSIST": "m",
            "CONFIG_OPLUS_BINDER_STRATEGY": "m",
        }, child)
        if child == "oplus_ux_walt":
            copy_tree(
                REPO / "files/kernel/sched/walt",
                Path(work) / "kernel/sched/walt")
            copy_tree(
                REPO / "files/include/linux",
                Path(work) / "include/linux")
            builder.add_append(
                "kernel/sched/Makefile",
                "# sailboat_oplus_ux_walt: WALT scheduling support\n"
                "obj-$(CONFIG_SCHED_WALT) += walt/\n",
                child)
            builder.add_append(
                "init/Kconfig",
                "# sailboat_oplus_ux_walt: WALT scheduler options\n"
                'source "kernel/sched/walt/Kconfig"',
                child)
            builder.add_configs({
                "CONFIG_SCHED_WALT": "m",
            }, child)
    after = snapshot(work)

    def guard_for(rel):
        if child == "stable_backport_core" and rel == "drivers/of/address.c":
            return {"file": rel, "contains": "flag_cells"}
        return None

    for rel in sorted(set(before) | set(after)):
        if rel not in before:
            builder.add_copy(rel, child)
            continue
        if rel not in after:
            raise ExportError(f"{child}: overlay deleted {rel}")
        if before[rel] == after[rel]:
            continue
        old_text = before[rel].decode("utf-8")
        new_text = after[rel].decode("utf-8")
        if rel == DEFCONFIG_REL:
            builder.add_configs(config_delta(rel, old_text, new_text), child)
        elif child == "stable_backport_core" and rel == "drivers/of/address.c":
            # One guarded step: the first hunk deletes flag_cells, so per-hunk
            # guards would skip the rest.
            builder.add_diff(rel, old_text, new_text, child,
                             guard=guard_for(rel), whole_file=True)
        else:
            builder.add_diff(rel, old_text, new_text, child, guard=guard_for(rel))


def build_module_prop():
    conf = {}
    for line in (REPO / "module.conf").read_text(encoding="utf-8").splitlines():
        if line.startswith("ABK_MODULE_") and "=" in line:
            key, _, value = line.partition("=")
            conf[key.strip()] = value.strip().strip('"')
    version = conf.get("ABK_MODULE_VERSION", "0.0.0")
    parts = [int(x) for x in version.split(".") if x.isdigit()]
    while len(parts) < 3:
        parts.append(0)
    version_code = parts[0] * 10000 + parts[1] * 100 + parts[2]
    lines = [
        f"id={conf.get('ABK_MODULE_ID', 'abk_5_15_backport')}",
        f"name={conf.get('ABK_MODULE_NAME', 'ABK 5.15 LTS Backport')}",
        f"version={version}",
        f"versionCode={version_code}",
        "priority=50",
        f"description={conf.get('ABK_MODULE_DESCRIPTION', '上游特性回移')}",
        "abkSchema=1",
        "abkType=feature",
        "abkKernels=5.15",
        "abkTargets=gki,custom_source",
    ]
    return "\n".join(lines) + "\n"


def build_patchpack(tree):
    work_root = Path(tempfile.mkdtemp(prefix="sailboat-export-"))
    try:
        builder = StepBuilder()
        work = work_root / "work"
        copy_tree(tree, work)
        for child, module_name in CHILDREN:
            for _group_key, ops in run_child_engine(module_name, child, work):
                for rel, before, after in ops:
                    if rel == DEFCONFIG_REL:
                        builder.add_configs(
                            config_delta(rel, before, after), child)
                    else:
                        builder.add_diff(rel, before, after, child)
            apply_overlay(child, work, builder)
        spec = {
            "format": 1,
            "kernels": ["5.15"],
            "steps": builder.steps,
        }
        return spec
    finally:
        shutil.rmtree(work_root, ignore_errors=True)


ASSIGN_RE = re.compile(r"^(CONFIG_[A-Za-z0-9_]+)=(.+)$")
UNSET_RE = re.compile(r"^# (CONFIG_[A-Za-z0-9_]+) is not set$")


def setting_name(line):
    match = ASSIGN_RE.fullmatch(line) or UNSET_RE.fullmatch(line)
    return match[1] if match else None


def write_settings(path, settings):
    """ksuhook.patchpack._write_settings: drop managed symbols, append at EOF."""
    lines = [line for line in path.read_text(encoding="utf-8").splitlines()
             if setting_name(line) not in settings]
    path.write_text("\n".join(lines + list(settings.values())) + "\n",
                    encoding="utf-8", newline="\n")


def apply_spec(tree, spec):
    """Replay patchpack steps with the SDK's own semantics (ksuhook/patchpack.py)."""
    root = Path(tree)

    def path_of(name):
        repo, _, rest = name.partition("/")
        if repo != "common" or not rest:
            raise ExportError(f"unsupported pack path: {name}")
        return root / rest

    for step in spec["steps"]:
        op = step["op"]
        if op == "host":
            raise ExportError(f"no host handler for {step.get('name')}")
        if op == "reverse":
            patch = REPO / step["source"]
            subprocess.run(["git", "apply", "-R", "-p1", "--check", str(patch)],
                           cwd=root, check=True)
            subprocess.run(["git", "apply", "-R", "-p1", str(patch)],
                           cwd=root, check=True)
            continue
        dest = path_of(step["path"])
        if op == "config":
            values = step["values"]
            write_settings(dest, {k: f"{k}={v}" for k, v in values.items()})
            continue
        if op == "copy":
            source = REPO / step["source"]
            if dest.exists():
                raise ExportError(f"copy target exists: {step['path']}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, dest)
            continue
        skip = False
        for key in ("when", "unless"):
            if key in step:
                guard = step[key]
                found = guard["contains"] in path_of(
                    "common/" + guard["file"]).read_text(encoding="utf-8")
                if found == (key == "unless"):
                    skip = True
        if skip:
            continue
        text = dest.read_text(encoding="utf-8")
        if op == "append":
            if step["text"] in text:
                continue
            text = text.rstrip("\n") + "\n" + step["text"] + "\n"
        elif op == "replace":
            if step["old"] not in text:
                if step.get("optional"):
                    continue
                raise ExportError(f"{step['path']}: anchor missing: {step['old'][:80]!r}")
            if text.count(step["old"]) != 1:
                raise ExportError(
                    f"{step['path']}: anchor not unique ({text.count(step['old'])})")
            text = text.replace(step["old"], step["new"], 1)
        elif op == "drop_continuation":
            lines = text.splitlines(keepends=True)
            for index in range(1, len(lines)):
                if step["after"] in lines[index - 1] and step["contains"] in lines[index]:
                    lines[index - 1], count = re.subn(r",\s*\\\s*$", ")\n", lines[index - 1])
                    if not count:
                        raise ExportError(f"{step['path']}: unrecognised continuation")
                    del lines[index]
                    break
            text = "".join(lines)
        else:
            raise ExportError(f"unknown op {op}")
        dest.write_text(text, encoding="utf-8", newline="\n")


def run_python_path(tree, work):
    """The old compose: every child engine plus the shell overlays."""
    copy_tree(tree, work)
    for child, module_name in CHILDREN:
        module = __import__(module_name)
        defconfig = Path(work) / DEFCONFIG_REL
        ctx = GraftContext(work, "", "android13-5.15", defconfig=defconfig)
        for group in module.PATCH_GROUPS:
            group.run(ctx)
        apply_overlay(child, work, StepBuilder())


def verify(tree, spec):
    work_root = Path(tempfile.mkdtemp(prefix="sailboat-verify-"))
    try:
        old_tree = work_root / "python"
        new_tree = work_root / "patchpack"
        saved = _default_env()
        try:
            run_python_path(tree, old_tree)
        finally:
            _restore_env(saved)
        copy_tree(tree, new_tree)
        apply_spec(new_tree, spec)
        old = snapshot(old_tree)
        new = snapshot(new_tree)
        problems = []
        for rel in sorted(set(old) | set(new)):
            if rel not in old:
                problems.append(("only-in-patchpack", rel))
            elif rel not in new:
                problems.append(("only-in-python", rel))
            elif rel == DEFCONFIG_REL:
                old_cfg = config_settings(old[rel].decode("utf-8"))
                new_cfg = config_settings(new[rel].decode("utf-8"))
                for key in sorted(set(old_cfg) | set(new_cfg)):
                    if old_cfg.get(key) != new_cfg.get(key):
                        problems.append(("config-differs",
                                         f"{key}: python={old_cfg.get(key)} "
                                         f"patchpack={new_cfg.get(key)}"))
            elif old[rel] != new[rel]:
                problems.append(("differs", rel))
        for kind, rel in problems:
            print(f"{kind}: {rel}", file=sys.stderr)
        if problems:
            return 1
        print(f"verify: {len(spec['steps'])} steps reproduce {len(old)} files")
        return 0
    finally:
        shutil.rmtree(work_root, ignore_errors=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tree", required=True,
                        help="pristine reference kernel common tree")
    parser.add_argument("--out", default=str(REPO),
                        help="module repository root to write into")
    parser.add_argument("--check", action="store_true",
                        help="verify committed artifacts match the export")
    parser.add_argument("--write", action="store_true",
                        help="write patchpack.json and module.prop into --out")
    parser.add_argument("--verify", action="store_true",
                        help="replay the export on the tree and compare with the Python path")
    args = parser.parse_args(argv)

    tree = Path(args.tree).resolve()
    if not (tree / "Makefile").is_file():
        raise SystemExit(f"not a kernel common tree: {tree}")
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)

    saved = _default_env()
    try:
        spec = build_patchpack(tree)
    finally:
        _restore_env(saved)

    patchpack_text = json.dumps(spec, ensure_ascii=False, indent=1) + "\n"
    module_prop_text = build_module_prop()

    if args.check:
        failed = False
        for name, text in (("patchpack.json", patchpack_text),
                           ("module.prop", module_prop_text)):
            target = out / name
            if not target.is_file() or target.read_text(encoding="utf-8") != text:
                print(f"{name}: stale; run tools/export_patchpack.py --tree {tree} --write",
                      file=sys.stderr)
                failed = True
        if failed:
            return 1
        print(f"patchpack.json: {len(spec['steps'])} steps, up to date")
        return 0

    if args.verify:
        return verify(tree, spec)

    if not args.write:
        raise SystemExit("nothing to do: pass --write, --check or --verify")

    (out / "patchpack.json").write_text(patchpack_text, encoding="utf-8", newline="\n")
    (out / "module.prop").write_text(module_prop_text, encoding="utf-8", newline="\n")
    print(f"wrote {out / 'patchpack.json'} ({len(spec['steps'])} steps)")
    print(f"wrote {out / 'module.prop'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
