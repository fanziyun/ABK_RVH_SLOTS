# ABK RVH Slots

Independent ABK external module that expands the Android restricted vendor hook
array from two callbacks to three.

The patch changes only:

```c
kernel/tracepoint.c:
#define ANDROID_RVH_NR_PROBES_MAX 3
```

The existing allocator already uses `ANDROID_RVH_NR_PROBES_MAX + 1`, so the
extra slot only adds one zero-initialized sentinel entry.

The relevant Android 13 / 5.15 tracepoints accept three callbacks after this
change:

- `android_rvh_enqueue_task`: metis, vendor WALT, SchedAssist
- `android_rvh_wake_up_new_task`: metis, vendor WALT, SchedAssist

## Integration

Add this repository to ABK as a custom external module. The declarative
`patchpack.json` supports the current NyaSU SDK path, while `setup.sh` provides
the same idempotent patch for legacy ABK builds.

Supported stages:

- `after_patch`
- `before_build`

## Verification

```bash
python3 -m py_compile scripts/patch_tracepoint.py tests/test_patch_tracepoint.py
python3 -m unittest discover -s tests -v
```

On a patched kernel, verify that `kernel/tracepoint.c` contains value `3` and
that a build log shows `ANDROID_RVH_NR_PROBES_MAX` expanded before compilation.
