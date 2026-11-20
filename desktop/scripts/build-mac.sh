#!/bin/bash
set -euo pipefail
DESKTOP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if ! command -v cargo >/dev/null 2>&1; then
  . "$HOME/.cargo/env"
fi
cd "$DESKTOP_DIR"
exec python3 -B scripts/build.py "$@"
