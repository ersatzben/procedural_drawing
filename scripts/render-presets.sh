#!/usr/bin/env bash

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON:-python3}"
OUT_DIR="${OUT_DIR:-"$ROOT_DIR/outputs/presets"}"

MODE_ARGS=("--preview")
EXTRA_ARGS=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --full)
      MODE_ARGS=()
      shift
      ;;
    *)
      EXTRA_ARGS+=("$1")
      shift
      ;;
  esac
done

mkdir -p "$OUT_DIR"

for cfg in "$ROOT_DIR"/configs/*.yaml; do
  name="$(basename "$cfg" .yaml)"
  echo "Rendering preset: $name"
  "$PYTHON_BIN" -m src.main \
    --config "$cfg" \
    --output "$OUT_DIR/$name.png" \
    "${MODE_ARGS[@]}" \
    "${EXTRA_ARGS[@]}"
done

echo "Done. Outputs in $OUT_DIR"
