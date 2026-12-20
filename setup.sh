#!/usr/bin/env bash
set -euo pipefail

MODULE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

if [ -f "$MODULE_DIR/module.conf" ]; then
  # shellcheck disable=SC1091
  source "$MODULE_DIR/module.conf"
fi

# shellcheck disable=SC1091
source "$MODULE_DIR/scripts/libabk.sh"

abk_require_env KERNEL_ROOT CUSTOM_EXTERNAL_MODULE_STAGE

case "$CUSTOM_EXTERNAL_MODULE_STAGE" in
  after_patch|before_build)
    python3 "$MODULE_DIR/scripts/patch_tracepoint.py" \
      "$KERNEL_ROOT/common/kernel/tracepoint.c"
    ;;
  *)
    abk_die "unsupported CUSTOM_EXTERNAL_MODULE_STAGE: $CUSTOM_EXTERNAL_MODULE_STAGE"
    ;;
esac

abk_log "done"
