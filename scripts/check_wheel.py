"""核对已安装扩展的上游修订、静态依赖与完整 WAV 输出。"""

from __future__ import annotations

from hashlib import sha256
from importlib.metadata import distribution
import json
from pathlib import Path
import subprocess
import sys

import pyvgmstream
from pyvgmstream import _native

ROOT = Path(__file__).resolve().parents[1]


def check_upstream() -> None:
    """用构建源码的锁文件识别版本号相同、内嵌上游不同的旧扩展。"""
    manifest = ROOT / "vendor" / "manifest" / "vgmstream.lock.json"
    expected = json.loads(manifest.read_bytes())["pinned_commit"]
    actual = getattr(_native, "UPSTREAM_COMMIT", None)
    if actual != expected:
        raise RuntimeError(f"vgmstream revision mismatch: expected {expected}, got {actual}")


def check_linkage() -> None:
    """检查扩展的实际依赖，避免调用主机上另一个编译版本的解码器。"""
    binary = Path(_native.__file__)
    if sys.platform == "win32":
        # Windows 发布环境不一定加载了 VS 开发命令行。扩展已导入，可直接查询进程模块。
        import ctypes

        get_module = ctypes.WinDLL("kernel32").GetModuleHandleW
        get_module.argtypes = [ctypes.c_wchar_p]
        get_module.restype = ctypes.c_void_p
        dependencies = "\n".join(
            dll for dll in ("libvorbis.dll", "libvorbisfile.dll", "libogg.dll") if get_module(dll)
        )
    else:
        tool = ["otool", "-L"] if sys.platform == "darwin" else ["readelf", "-d"]
        dependencies = subprocess.check_output([*tool, str(binary)], text=True)

    bundled = [
        str(path)
        for path in distribution("pyvgmstream").files or ()
        if str(path).lower().endswith((".dll", ".dylib", ".so")) or ".so." in path.name
    ]
    for line in [*dependencies.splitlines(), *bundled]:
        if "libvorbis" in line.lower() or "libogg" in line.lower():
            raise RuntimeError(f"unexpected external codec dependency: {line}")


def check_wav_output() -> None:
    """用自制双音样本核对完整文件，覆盖削波、舍入中点和奇数长度补齐。"""
    sample = ROOT / "docs" / "wav-reproduction" / "tone.wem"
    data = sample.read_bytes()
    if sha256(data).hexdigest() != "c94c8656dec2cfbd18a3d3167145fe40f2db4d5a4e414e750241d0b3b058f157":
        raise RuntimeError("unexpected WEM reference input")
    info = pyvgmstream.probe_buffer(data, filename_hint=sample.name)
    if info.wav_rule != pyvgmstream.WWISE_VORBIS_WAV_RULE:
        raise RuntimeError("missing Wwise Vorbis rule for the reference input")
    # 以官方 CLI 导出的浮点数据单独量化、封装并与独立 C API 程序逐字节核对。
    expected = {
        pyvgmstream.SampleFormat.PCM16: "cfef41dcef78d922a13261d1a083abda92bc99c94e59d57afe89c77535f52a4d",
        pyvgmstream.SampleFormat.PCM24: "a7828ae9cec3dd162c6861518b7d9ad111d53ebcd9c8d2bf58a7aab385f231f6",
        pyvgmstream.SampleFormat.PCM32: "6a4e02a5565604287412ebe2d8cf7821964971187017847852651b42f8605bb0",
        pyvgmstream.SampleFormat.FLOAT: "6f8acf2fe1129e1ca8b61f5f20239f5b3a5e2db99d03077cfacd39889135b19a",
    }
    for fmt, digest in expected.items():
        config = pyvgmstream.DecodeConfig(sample_format=fmt, ignore_loop=True)
        wav = pyvgmstream.decode_buffer_to_wav_bytes(data, filename_hint=sample.name, config=config)
        actual = sha256(wav).hexdigest()
        if actual != digest:
            raise RuntimeError(f"{fmt.name} WAV mismatch: expected {digest}, got {actual}")


if __name__ == "__main__":
    check_upstream()
    check_linkage()
    if pyvgmstream.__version__ != distribution("pyvgmstream").version:
        raise RuntimeError("package version differs from installed metadata")
    if _native.backend_name() != "pyvgmstream-libvgmstream":
        raise RuntimeError("unexpected native backend")
    if pyvgmstream.WWISE_VORBIS_WAV_RULE != "wwise-vorbis-v1":
        raise RuntimeError("unexpected Wwise Vorbis output rule")
    check_wav_output()
    print(_native.__file__, pyvgmstream.__version__, _native.NATIVE_VERSION,
          _native.UPSTREAM_COMMIT, pyvgmstream.WWISE_VORBIS_WAV_RULE)
