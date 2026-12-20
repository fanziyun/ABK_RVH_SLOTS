#!/usr/bin/env bash

abk_log() {
  printf '[ABK RVH Slots] %s\n' "$*"
}

abk_die() {
  printf '[ABK RVH Slots][error] %s\n' "$*" >&2
  exit 1
}

abk_require_env() {
  local name
  for name in "$@"; do
    [ -n "${!name:-}" ] || abk_die "required environment variable is empty: $name"
  done
}
