"""WAV 封装辅助工具。"""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
import struct
from tempfile import NamedTemporaryFile
from typing import BinaryIO

from ._paths import replace_output
from .models import DecodeResult, SampleFormat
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


def _riff_size(header_size: int, data_size: int) -> int:
    """计算包含 WORD 对齐字节、扣除 RIFF 标识和长度字段的块大小。"""

    size = header_size - 8 + data_size + (data_size & 1)
    if size > 0xFFFFFFFF:
        raise OverflowError("WAV exceeds RIFF size limit")
    return size


def _write_stream(output: BinaryIO, stream: StreamHandle, chunk_frames: int) -> int:
    """按实际写入量回填 RIFF 头和浮点 fact 帧数。"""

    if chunk_frames <= 0:
        raise ValueError("chunk_frames must be positive")
    channels = stream.channels
    sample_size = stream.sample_size
    frame_size = channels * sample_size
    sample_format = stream.sample_format
    header_size = 56 if sample_format is SampleFormat.FLOAT else 44
    output.seek(header_size)
    size = 0
    while not stream.done:
        chunk = stream.read_frames(chunk_frames)
        if not chunk:
            if stream.done:
                break
            raise RuntimeError("decoder returned no frames before EOF")
        if len(chunk) % frame_size:
            raise ValueError("incomplete PCM frame")
        size += len(chunk)
        _riff_size(header_size, size)
        output.write(chunk)

    # 只在整个 data 块结束时对齐，不能在相邻两次读取之间插入静音。
    if size & 1:
        output.write(b"\x00")
    frames = size // frame_size
    output.seek(0)
    output.write(build_wav_header(
        sample_format=sample_format,
        sample_rate=stream.sample_rate,
        channels=channels,
        sample_size=sample_size,
        frame_count=frames,
        data_size=size,
    ))
    output.seek(0, 2)
    return frames


def build_wav_header(
    *,
    sample_format: SampleFormat,
    sample_rate: int,
    channels: int,
    sample_size: int,
    frame_count: int,
    data_size: int,
) -> bytes:
    """构造最小 WAV 头。"""

    format_code = _resolve_wav_format_code(sample_format)
    bits_per_sample = sample_size * 8
    block_align = channels * sample_size
    byte_rate = sample_rate * block_align

    fmt_chunk = (
        b"fmt "
        + struct.pack(
            "<IHHIIHH",
            16,
            format_code,
            channels,
            sample_rate,
            byte_rate,
            block_align,
            bits_per_sample,
        )
    )
    fact_chunk = (
        b"fact" + struct.pack("<II", 4, frame_count)
        if sample_format is SampleFormat.FLOAT
        else b""
    )
    chunks = b"WAVE" + fmt_chunk + fact_chunk + b"data"
    riff_size = _riff_size(8 + len(chunks) + 4, data_size)
    return b"RIFF" + struct.pack("<I", riff_size) + chunks + struct.pack("<I", data_size)


def _resolve_wav_format_code(sample_format: SampleFormat) -> int:
    """把采样格式映射到 WAV format code。"""

    if sample_format is SampleFormat.FLOAT:
        return 3
    return 1
