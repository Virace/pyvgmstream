from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import wave

import pytest

from pyvgmstream import (
    WWISE_VORBIS_WAV_RULE,
    DecodeConfig,
    DecodeResult,
    SampleFormat,
    _native,
    decode_buffer_to_wav_file,
    decode_to_wav_bytes,
    decode_to_wav_file,
    open_stream,
    probe,
    probe_buffer,
    transcode_many,
)
from tests.wav_header import inspect_wav_file, inspect_wav_header


def _sample_wem() -> Path:
    wem_dir = Path(".temp") / "wem"
    sample = next(iter(sorted(wem_dir.glob("*.wem"))), None)
    if sample is None:
        pytest.skip("no real .wem sample is available under .temp/wem")
    return sample


def test_wav_rule_follows_input_codec_and_successful_export(tmp_path: Path) -> None:
    """同为 .wem 且都输出 PCM16，只有 Wwise Vorbis 成品能标注 v1。"""
    tone = Path(__file__).resolve().parents[1] / "docs/wav-reproduction/tone.wem"
    pcm = tmp_path / "pcm.wem"
    with wave.open(str(pcm), "wb") as source:
        source.setparams((1, 2, 44100, 0, "NONE", ""))
        source.writeframes(b"\x01\x00" * 1024)

    config = DecodeConfig(sample_format=SampleFormat.PCM16, ignore_loop=True)
    for path, expected in ((tone, WWISE_VORBIS_WAV_RULE), (pcm, None)):
        data = path.read_bytes()
        assert probe(path, config=config).wav_rule == expected
        assert probe_buffer(data, filename_hint=path.name, config=config).wav_rule == expected
        with open_stream(path, config=config) as stream:
            assert stream.wav_rule == expected
        result = decode_buffer_to_wav_file(
            data, tmp_path / f"{path.stem}.wav", filename_hint=path.name, config=config
        )
        assert result.wav_rule == expected

    summary = transcode_many(
        [tone, pcm, tmp_path / "missing.wem"], tmp_path / "batch", workers=1, config=config
    )
    assert [(item.success, item.wav_rule) for item in summary.results] == [
        (True, WWISE_VORBIS_WAV_RULE), (True, None), (False, None)
    ]


def test_wwise_vorbis_v1_matches_standalone_decoder() -> None:
    # 由独立的官方 CLI 浮点输出和量化规则核对，摘要包括 RIFF 头和末帧。
    sample = Path(".temp/wem/117059578.wem")
    if not sample.is_file():
        pytest.skip("缺少本地 Wwise Vorbis 校验样本 117059578.wem")
    assert sha256(sample.read_bytes()).hexdigest() == (
        "1c677e8be890128cc1da1c87d21ef83e7a95ba4884faf6603d98a058da905ade"
    )
    digests = {
        SampleFormat.FLOAT: "09b95ac476f83ad171cdb9965b1b58ac34e8fd7c1fd301decc2eef79b80ebf47",
        SampleFormat.PCM16: "44b39a6f6f864a0c241192665b977239012d3260d258d43a668b295f09c9edbd",
        SampleFormat.PCM24: "7a6c100e4e3c75c3c62db1f58fdb15e8f6640d06c45affb43c725f5974205ba8",
        SampleFormat.PCM32: "8ef84306be527205c540e88da9ade1669d8ad58ad10ff3d5d12e19c5738d8399",
    }
    for fmt, digest in digests.items():
        cfg = DecodeConfig(sample_format=fmt, ignore_loop=True)
        assert sha256(decode_to_wav_bytes(sample, config=cfg)).hexdigest() == digest, fmt


@pytest.mark.parametrize("fmt", [
    SampleFormat.PCM16, SampleFormat.PCM24, SampleFormat.PCM32, SampleFormat.FLOAT,
])
def test_write_wav_with_first_block_matches_direct_export(fmt: SampleFormat) -> None:
    """单声道奇数帧同时覆盖 PCM24 补齐、浮点 fact 和不可定位输出的短写。"""
    sample = Path(__file__).resolve().parents[1] / "docs/wav-reproduction/tone.wem"
    config = DecodeConfig(sample_format=fmt, ignore_loop=True)
    expected = decode_to_wav_bytes(sample, config=config)
    received = bytearray()

    class Sink:
        def write(self, data: bytes) -> int:
            size = min(257, len(data))
            received.extend(data[:size])
            return size

    with open_stream(sample, config=config) as stream:
        first = stream.read_frames(7)
        frames = stream.write_wav(Sink(), first_block=first, chunk_frames=511)
        assert frames == stream.play_samples == stream.tell_samples()
        assert stream.done
    assert received == expected


def test_decode_to_wav_bytes_returns_valid_wav() -> None:
    if _native.backend_name() != "pyvgmstream-libvgmstream":
        pytest.skip("real libvgmstream backend is not enabled")

    with open_stream(_sample_wem()) as stream:
        expected_sample_rate = stream.sample_rate
        expected_channels = stream.channels
        expected_sample_format = stream.sample_format
        expected_sample_size = stream.sample_size

    payload = decode_to_wav_bytes(_sample_wem())

    assert payload.startswith(b"RIFF")
    assert b"WAVE" in payload[:16]
    header = inspect_wav_header(payload)

    expected_format_code = 3 if expected_sample_format is SampleFormat.FLOAT else 1
    assert header["format_code"] == expected_format_code
    assert header["sample_rate"] == expected_sample_rate
    assert header["channels"] == expected_channels
    assert header["bits_per_sample"] == expected_sample_size * 8
    assert header["data_size"] > 0


def test_decode_to_wav_file_writes_output_and_returns_summary(tmp_path: Path) -> None:
    if _native.backend_name() != "pyvgmstream-libvgmstream":
        pytest.skip("real libvgmstream backend is not enabled")

    with open_stream(_sample_wem()) as stream:
        expected_sample_rate = stream.sample_rate
        expected_channels = stream.channels
        expected_sample_format = stream.sample_format
        expected_sample_size = stream.sample_size

    output_path = tmp_path / "decoded.wav"
    result = decode_to_wav_file(_sample_wem(), output_path)

    assert isinstance(result, DecodeResult)
    assert result.output_path == output_path.resolve()
    assert result.sample_rate == expected_sample_rate
    assert result.channels == expected_channels
    assert result.frame_count > 0
    assert result.byte_count == output_path.stat().st_size

    header = inspect_wav_file(output_path)
    expected_format_code = 3 if expected_sample_format is SampleFormat.FLOAT else 1
    assert header["format_code"] == expected_format_code
    assert header["sample_rate"] == result.sample_rate
    assert header["channels"] == result.channels
    assert header["bits_per_sample"] == expected_sample_size * 8
    assert header["data_size"] // header["block_align"] == result.frame_count
