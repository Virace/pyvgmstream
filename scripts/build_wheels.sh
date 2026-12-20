#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

uv sync --reinstall-package pyvgmstream
uv run --no-sync python -I scripts/check_wheel.py
uv build
