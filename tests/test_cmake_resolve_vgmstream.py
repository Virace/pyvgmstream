from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[1]
RESOLVE_VGMSTREAM = REPO_ROOT / "cmake" / "resolve_vgmstream.cmake"


def test_rejects_replaced_codec_archive(tmp_path: Path) -> None:
    """模拟下载错误或本地误替换，必须在开始构建前拒绝错误源包。"""
    cmake = shutil.which("cmake")
    if cmake is None:
        pytest.skip("cmake 不在当前 PATH 中，跳过该构建配置测试。")

    archive = tmp_path / "libvorbis-1.3.7.tar.xz"
    archive.write_bytes(b"not the pinned source")
    script = tmp_path / "configure.cmake"
    script.write_text(
        f'include("{RESOLVE_VGMSTREAM.as_posix()}")\n'
        f'pyvgmstream_extract_xiph("{archive.as_posix()}" '
        'b33cc4934322bcbf6efcbacf49e3ca01aadbea4114ec9589d1b1e9d20f72954b '
        f'"{tmp_path.as_posix()}")\n',
        encoding="utf-8",
    )
    result = subprocess.run(
        [cmake, "-P", str(script)], capture_output=True, text=True, check=False
    )
    assert result.returncode != 0
    assert "SHA-256 mismatch" in result.stderr
