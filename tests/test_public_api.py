from __future__ import annotations

import pytest

import pyvgmstream
from pyvgmstream import _native


def test_public_api_exports_expected_entrypoints() -> None:
    assert pyvgmstream.__version__ == "0.3.0"
    assert pyvgmstream.WWISE_VORBIS_WAV_RULE == "wwise-vorbis-v1"
    assert pyvgmstream.__all__ == [
        "WWISE_VORBIS_WAV_RULE",
        "PyVGMStreamError",
        "LogLevel",
        "set_log_callback",
        "disable_log_callback",
        "SampleFormat",
        "DecodeConfig",
        "StreamInfo",
        "DecodeResult",
        "BatchTranscodeItemResult",
        "BatchTranscodeProgress",
        "BatchTranscodeSummary",
        "StreamHandle",
        "PlaybackState",
        "PlaybackSnapshot",
        "PlaybackSession",
        "PCM16Sink",
        "probe",
        "probe_buffer",
        "open_stream",
        "open_stream_from_buffer",
        "decode_to_wav_file",
        "decode_to_wav_bytes",
        "decode_buffer_to_wav_file",
        "decode_buffer_to_wav_bytes",
        "transcode_many",
        "transcode_tree",
    ]


@pytest.mark.parametrize(
    ("func_name", "args", "kwargs"),
    [
        ("open_stream", ("dummy.wem",), {}),
        ("decode_to_wav_file", ("dummy.wem", "dummy.wav"), {}),
        ("decode_to_wav_bytes", ("dummy.wem",), {}),
    ],
)
def test_placeholder_entrypoints_raise_clear_backend_error(
    func_name: str,
    args: tuple[object, ...],
    kwargs: dict[str, object],
) -> None:
    func = getattr(pyvgmstream, func_name)

    assert _native.backend_name() == "pyvgmstream-libvgmstream"
    with pytest.raises(ValueError, match="could not open input file"):
        func(*args, **kwargs)


def test_wav_export_entrypoints_are_documented_as_wav_only() -> None:
    assert pyvgmstream.decode_to_wav_file.__doc__ is not None
    assert pyvgmstream.decode_to_wav_bytes.__doc__ is not None
    assert "WAV" in pyvgmstream.decode_to_wav_file.__doc__
    assert "WAV" in pyvgmstream.decode_to_wav_bytes.__doc__
