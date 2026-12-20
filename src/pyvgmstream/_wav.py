"""管理 WAV 输出的 Python 文件对象、临时文件和原子替换。"""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import BinaryIO

from ._paths import replace_output
from .models import DecodeResult
from .stream import StreamHandle


def build_wav_payload(stream: StreamHandle) -> bytes:
    """把解码流写入内存并返回完整 WAV。"""

    with BytesIO() as output:
        _write_stream(output, stream, 4096)
        return output.getvalue()


def write_wav_file(
    target: Path, stream: StreamHandle, chunk_frames: int = 4096
) -> DecodeResult:
    """接管解码流，关闭输入和临时文件后再替换预先解析的目标。"""

    pending = None
    try:
        with stream:
            target.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=target.parent, delete=False) as output:
                pending = Path(output.name)
                frames = _write_stream(output, stream, chunk_frames)
                result = DecodeResult(
                    output_path=target,
                    sample_rate=stream.sample_rate,
                    channels=stream.channels,
                    frame_count=frames,
                    byte_count=output.tell(),
                    wav_rule=stream.wav_rule,
                )
        replace_output(pending, target)
        return result
    except BaseException:
        if pending is not None:
            pending.unlink(missing_ok=True)
        raise


def _write_stream(output: BinaryIO, stream: StreamHandle, chunk_frames: int) -> int:
    """用公共写入器消费当前流，返回实际写入的帧数。"""

    from . import _native

    return _native.write_wav(output, stream, chunk_frames)
