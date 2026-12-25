#!/usr/bin/env python3
"""Census of Android vendor hook consumers in the root scheduler payload.

The payload registers hooks behind #if guards, so a plain grep over-counts.
This tool evaluates the guards against the configuration our gki_defconfig
enables and reports, per hook, which components register it.
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

COMPONENTS = {
    "SchedAssist": ROOT / "files/kernel/oplus_cpu/sched/sched_assist",
    "FrameBoost": ROOT / "files/kernel/oplus_cpu/sched/frame_boost",
    "SchedBoostHint": ROOT / "files/kernel/oplus_cpu/sched_boost_hint.c",
    "vendor-WALT": ROOT / "tests/data/k70-3.0.307-rvh-hooks.json",
}

# Values produced by files/kernel/oplus_cpu/Kconfig defaults plus the root
# gki_defconfig candidate from patchpack.json.
MODULE_CONFIG = {
    "CONFIG_OPLUS_SYSTEM_KERNEL_QCOM": "y",
    "CONFIG_OPLUS_FEATURE_PERFORMANCE_SCHED": "y",
    "CONFIG_OPLUS_FEATURE_SCHED_ASSIST": "m",
    "CONFIG_OPLUS_FEATURE_SCHED_DDL": "y",
    "CONFIG_OPLUS_SCHED_GROUP_OPT": "y",
    "CONFIG_OPLUS_FEATURE_FRAME_BOOST": "m",
    "CONFIG_OPLUS_FEATURE_MULTI_FBG": "m",
    "CONFIG_OPLUS_CPU_AUDIO_PERF": "m",
    "CONFIG_UA_KERNEL_CPU_IOCTL": "m",
    "CONFIG_OPLUS_FEATURE_ABNORMAL_FLAG": "n",
    "CONFIG_OPLUS_FEATURE_TASK_SCHED": "n",
    "CONFIG_OPLUS_FEATURE_EAS_OPT": "n",
    "CONFIG_OPLUS_CPU_FREQ_GOV_UAG": "n",
    "CONFIG_OPLUS_FEATURE_OCH": "n",
    "CONFIG_SCHED_WALT": "y",
}

# Fallback values for base-kernel symbols used in guards when no real target
# .config is supplied. gcc-style GKI arm64 defaults.
GENERIC_FALLBACK = {
    "CONFIG_HOTPLUG_CPU": "y",
    "CONFIG_FAIR_GROUP_SCHED": "y",
    "CONFIG_CGROUP_SCHED": "y",
}

REGISTER_RE = re.compile(
    r"(?:register_trace_|REGISTER_TRACE_(?:RVH|VH)\()\s*"
    r"(android_(?:rvh|vh)_[a-z0-9_]+)")
HOOK_NAME_RE = re.compile(r"android_(?:rvh|vh)_[a-z0-9_]+")


def strip_comments(text: str) -> str:
    out: list[str] = []
    index = 0
    size = len(text)
    while index < size:
        if text.startswith("/*", index):
            end = text.find("*/", index + 2)
            end = size if end == -1 else end + 2
            out.append("".join(ch if ch == "\n" else " " for ch in text[index:end]))
            index = end
        elif text.startswith("//", index):
            end = text.find("\n", index)
            end = size if end == -1 else end
            out.append(" " * (end - index))
            index = end
        else:
            out.append(text[index])
            index += 1
    return "".join(out)


def eval_condition(expr: str, config: dict[str, str]) -> bool:
    expr = expr.strip()
    if not expr:
        return False

    def replace_enabled(match: re.Match[str]) -> str:
        kind, name = match.group(1), match.group(2)
        value = config.get(name, "n")
        if kind == "IS_MODULE":
            return "1" if value == "m" else "0"
        if kind == "IS_BUILTIN":
            return "1" if value == "y" else "0"
        return "1" if value in {"y", "m"} else "0"

    expr = re.sub(r"\b(IS_ENABLED|IS_BUILTIN|IS_MODULE)\(\s*(\w+)\s*\)",
                  replace_enabled, expr)
    expr = re.sub(r"\bdefined\s*\(?\s*(\w+)\s*\)?",
                  lambda match: "1" if config.get(match.group(1), "n") in {"y", "m"} else "0",
                  expr)
    def replace_identifier(match: re.Match[str]) -> str:
        token = match.group(0)
        if token.isdigit():
            return token
        return "1" if config.get(token, "n") in {"y", "m"} else "0"

    expr = re.sub(r"\b\w+\b", replace_identifier, expr)
    expr = expr.replace("&&", " and ").replace("||", " or ")
    expr = re.sub(r"!(?!=)", " not ", expr)
    if not re.fullmatch(r"[\s01()andnotr]+", expr):
        return False
    return bool(eval(expr, {"__builtins__": {}}, {}))


def defined_in_config(name: str, config: dict[str, str]) -> bool:
    return config.get(name, "n") in {"y", "m"}


def iter_active_lines(text: str, config: dict[str, str]):
    frames: list[list[bool]] = []
    active = True
    for lineno, raw in enumerate(strip_comments(text).splitlines(), 1):
        stripped = raw.strip()
        if stripped.startswith("#"):
            directive = stripped[1:].strip()
            match = re.match(r"(ifdef|ifndef|if)\s+(.*)", directive)
            if match:
                kind, argument = match.group(1), match.group(2).strip()
                if kind == "ifdef":
                    condition = defined_in_config(argument, config)
                elif kind == "ifndef":
                    condition = not defined_in_config(argument, config)
                else:
                    condition = eval_condition(argument, config)
                frames.append([active, active and condition])
                active = active and condition
                continue
            if directive.startswith("elif"):
                parent, taken = frames[-1]
                condition = eval_condition(directive[4:].strip(), config)
                active = parent and not taken and condition
                frames[-1][1] = taken or (parent and condition)
                continue
            if directive == "else" or directive.startswith("else "):
                parent, taken = frames[-1]
                active = parent and not taken
                frames[-1][1] = True
                continue
            if directive.startswith("endif"):
                active = frames.pop()[0]
                continue
        if active:
            yield lineno, raw


def registrations(component_dir: Path, config: dict[str, str]) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    paths = [component_dir] if component_dir.is_file() else sorted(component_dir.rglob("*"))
    for path in paths:
        if path.suffix not in {".c", ".h"} or not path.is_file():
            continue
        text = "\n".join(line for _, line in
                         iter_active_lines(path.read_text(encoding="utf-8", errors="ignore"),
                                           config))
        for hook in REGISTER_RE.findall(text):
            found.setdefault(hook, []).append(path.relative_to(ROOT).as_posix())
    return found


def survey(config: dict[str, str]) -> dict[str, dict[str, object]]:
    per_component = {}
    for name, directory in COMPONENTS.items():
        if name == "vendor-WALT":
            per_component[name] = load_vendor_hooks(directory)
        else:
            per_component[name] = registrations(directory, config)
    hooks = sorted(set().union(*(set(found) for found in per_component.values())))
    table: dict[str, dict[str, object]] = {}
    for hook in hooks:
        consumers = [name for name in COMPONENTS if hook in per_component[name]]
        table[hook] = {
            "consumers": consumers,
            "sites": {name: sorted(set(per_component[name][hook])) for name in consumers},
        }
    return table


def load_hook_names(path: Path) -> set[str]:
    names: set[str] = set()
    if path.is_file():
        with tarfile.open(path) as archive:
            for member in archive.getmembers():
                if "/trace/hooks/" in member.name and member.name.endswith(".h") and member.isfile():
                    handle = archive.extractfile(member)
                    if handle is not None:
                        names |= set(HOOK_NAME_RE.findall(
                            handle.read().decode("utf-8", errors="ignore")))
        return names
    for header in path.rglob("*.h"):
        names |= set(HOOK_NAME_RE.findall(header.read_text(encoding="utf-8", errors="ignore")))
    return names


def parse_overrides(items: list[str], config: dict[str, str]) -> dict[str, str]:
    merged = dict(config)
    for item in items:
        if "=" not in item:
            raise SystemExit(f"error: --config expects NAME=VALUE, got {item!r}")
        name, value = item.split("=", 1)
        merged[name.strip()] = value.strip()
    return merged


def load_kernel_config(path: Path) -> dict[str, str]:
    data = path.read_bytes()
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    values: dict[str, str] = {}
    for line in data.decode("utf-8", errors="ignore").splitlines():
        if line.startswith("CONFIG_") and "=" in line:
            name, _, value = line.partition("=")
            values[name] = value
        elif line.startswith("# CONFIG_") and line.endswith(" is not set"):
            values[line[2:-len(" is not set")]] = "n"
    return values


def load_vendor_hooks(path: Path) -> dict[str, list[str]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    hooks = data.get("hooks", data) if isinstance(data, dict) else {}
    if not isinstance(hooks, dict):
        raise ValueError(f"{path}: expected a hook-to-modules JSON object")
    return {hook: sorted(set(modules)) for hook, modules in hooks.items()
            if isinstance(modules, list)}


def combined_rvh_occupancy(table: dict[str, dict[str, object]],
                           vendor_hooks: dict[str, list[str]],
                           skip_components: set[str],
                           exclude_vendor_modules: set[str]) -> dict[str, list[str]]:
    occupancy: dict[str, list[str]] = {}
    for hook, entry in table.items():
        if not hook.startswith("android_rvh_"):
            continue
        owners = [name for name in entry["consumers"] if name not in skip_components]
        owners.extend(module for module in vendor_hooks.get(hook, [])
                      if module not in exclude_vendor_modules)
        if owners:
            occupancy[hook] = owners
    for hook, modules in vendor_hooks.items():
        if not hook.startswith("android_rvh_") or hook in occupancy:
            continue
        owners = [module for module in modules if module not in exclude_vendor_modules]
        if owners:
            occupancy[hook] = owners
    return occupancy


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=2,
                        help="per-tracepoint RVH callback limit (default: 2)")
    parser.add_argument("--config", action="append", default=[], metavar="NAME=VALUE",
                        help="override CONFIG_* values used for guard evaluation")
    parser.add_argument("--kernel-config", type=Path,
                        help=".config or /proc/config.gz of the target kernel")
    parser.add_argument("--hooks", type=Path,
                        help="header directory or kheaders tarball used to check hook names")
    parser.add_argument("--vendor-hooks", type=Path,
                        help="hook ownership JSON from tools/vendor_hook_owners.py")
    parser.add_argument("--exclude-vendor-module", action="append", default=[],
                        metavar="NAME",
                        help="vendor module replaced by the payload (repeatable)")
    parser.add_argument("--skip-component", action="append", default=[],
                        choices=list(COMPONENTS),
                        help="payload component not loaded in this scenario (repeatable)")
    parser.add_argument("--json", action="store_true", help="emit JSON instead of a table")
    args = parser.parse_args()

    config = dict(GENERIC_FALLBACK)
    if args.kernel_config:
        config.update(load_kernel_config(args.kernel_config))
    config.update(MODULE_CONFIG)
    config = parse_overrides(args.config, config)
    table = survey(config)

    per_component = {name: sum(1 for entry in table.values()
                               if name in entry["consumers"])
                     for name in COMPONENTS}
    shared = {hook: entry for hook, entry in table.items()
              if len(entry["consumers"]) > 1}
    over_limit = {hook: entry["consumers"] for hook, entry in table.items()
                  if len(entry["consumers"]) >= args.limit}

    combined: dict[str, list[str]] | None = None
    exceeding: dict[str, list[str]] = {}
    if args.vendor_hooks:
        vendor_hooks = load_vendor_hooks(args.vendor_hooks)
        combined = combined_rvh_occupancy(
            table, vendor_hooks, set(args.skip_component),
            set(args.exclude_vendor_module))
        exceeding = {hook: owners for hook, owners in combined.items()
                     if len(owners) > args.limit}

    missing: list[str] = []
    if args.hooks:
        known = load_hook_names(args.hooks)
        missing = sorted(set(table) - known)

    if args.json:
        payload = {
            "limit": args.limit,
            "per_component": per_component,
            "hooks": table,
            "over_limit": over_limit,
            "missing": missing,
        }
        if combined is not None:
            payload["vendor_hooks"] = str(args.vendor_hooks)
            payload["combined_rvh"] = combined
            payload["exceeding_limit"] = exceeding
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        print("per-component registrations: " +
              ", ".join(f"{name}={count}" for name, count in per_component.items()))
        print(f"unique hooks: {len(table)}; shared hooks: {len(shared)}; "
              f"at/over limit={args.limit}: {len(over_limit)}")
        for hook in sorted(shared):
            print(f"  {hook}: {', '.join(shared[hook]['consumers'])}")
        if args.hooks:
            print(f"hooks missing from {args.hooks}: {len(missing)}")
            for hook in missing:
                print(f"  {hook}")
        if combined is not None:
            max_owners = max((len(owners) for owners in combined.values()), default=0)
            print(f"combined RVH occupancy: hooks={len(combined)} max={max_owners} "
                  f"limit={args.limit} exceeding={len(exceeding)}")
            for hook in sorted(combined):
                owners = combined[hook]
                if len(owners) >= 2:
                    print(f"  {len(owners)} {hook}: {', '.join(owners)}")

    return 1 if missing or exceeding else 0


if __name__ == "__main__":
    raise SystemExit(main())
