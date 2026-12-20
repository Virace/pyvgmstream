$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot

try {
    & uv sync --reinstall-package pyvgmstream
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }

    & uv run --no-sync python -I scripts/check_wheel.py
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }

    & uv build
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
