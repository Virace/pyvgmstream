# pyvgmstream

[![PyPI version](https://img.shields.io/pypi/v/pyvgmstream)](https://pypi.org/project/pyvgmstream/)

[中文](README.md)

`pyvgmstream` is a native Python binding and thin wrapper over the public `libvgmstream` C API, focused on probing, streaming decode, WAV export, and batch transcoding of `.wem` audio, with an optional local playback session layer. Mono and stereo Wwise Vorbis inputs support byte-reproducible WAV output under the [`wwise-vorbis-v1`](docs/wav-reproduction/README.md) specification.

The [`vgmstream-lite`](web/README.md) package in this repository builds the same decoder for JS/WASM. It reads local Wwise Vorbis, Wwise PCM16 and ordinary Ogg Vorbis audio in a browser, with separate streaming and WAV export APIs.

## Key Features

- **Metadata & Streaming Decode**: Supports both file paths and in-memory buffers, reading interleaved `Float32` / `PCM16` / `PCM24` / `PCM32` frames with `seek`, `reset`, and upstream log callbacks.
- **WAV Export & Batch Transcoding**: Provides `decode_to_wav_file()`, `decode_to_wav_bytes()`, in-memory variants, and multiprocess `transcode_tree()` / `transcode_many()` with asynchronous progress callbacks.
- **Deterministic Wwise Vorbis Output**: Decodes mono and stereo Wwise Vorbis to Float32 by default; integer outputs quantize directly from Float32 using round-to-nearest ties-to-even with saturation, identified via `wav_rule`.
- **Optional Playback Control**: Backend-agnostic `PlaybackSession` / `PCM16Sink` core with an optional `sounddevice` backend.

## Installation

Supports Python `>=3.10` with prebuilt wheels for Windows `x64`, Linux `x86_64`, and macOS `arm64`:

```bash
pip install pyvgmstream

# Optional local playback backend (sounddevice)
pip install "pyvgmstream[playback]"
```

For source builds, wheel packaging, and local development setup, see the [Build & Development Guide](docs/building.md) (Chinese).

## Quick Start

### Probe Metadata & Stream Frames

```python
from pyvgmstream import open_stream, probe

info = probe("example.wem")
print(info.sample_rate, info.channels, info.duration_seconds, info.codec_name, info.wav_rule)

with open_stream("example.wem") as stream:
    chunk = stream.read_frames(4096)
    print(stream.sample_format, stream.sample_size, len(chunk), stream.tell_seconds())
```

### Export WAV Files & Bytes

```python
from pyvgmstream import (
    DecodeConfig,
    SampleFormat,
    WWISE_VORBIS_WAV_RULE,
    decode_to_wav_bytes,
    decode_to_wav_file,
)

# Default output (Float32 for mono/stereo Wwise Vorbis; upstream default otherwise)
result = decode_to_wav_file("example.wem", "example.wav")
print(result.output_path, result.frame_count, result.wav_rule)

# Explicit PCM16 without looping under wwise-vorbis-v1
config = DecodeConfig(sample_format=SampleFormat.PCM16, ignore_loop=True)
pcm16 = decode_to_wav_file("example.wem", "pcm16.wav", config=config)
assert pcm16.wav_rule == WWISE_VORBIS_WAV_RULE

# Export directly to WAV bytes
payload = decode_to_wav_bytes("example.wem", config=config)
print(len(payload))
```

### Recursive Batch Transcoding

```python
from pyvgmstream import BatchTranscodeProgress, transcode_tree


def on_progress(progress: BatchTranscodeProgress) -> None:
    print(f"{progress.completed_count}/{progress.total_count} (failed={progress.failed_count})")


if __name__ == "__main__":
    summary = transcode_tree("input_wem", "output_wav", workers=4, progress_callback=on_progress)
    print(summary.success_count, summary.failed_count)
```

### Local Playback (Optional)

```python
from pyvgmstream.playback.backends.sounddevice import create_sounddevice_session

session = create_sounddevice_session("example.wem", volume_percent=25.0)
session.start()
session.wait()
print(session.snapshot().duration_seconds)
```

## Documentation

The internal docs below are maintained in Chinese:

- [API Reference](docs/api.md): Complete public API signatures, models, buffer inputs, logging, and `PCM16Sink`
- [Capability & Platform Matrix](docs/capability-matrix.md): Supported/unsupported features, platform targets, and format scope
- [Wwise Vorbis WAV Specification & Reproduction](docs/wav-reproduction/README.md): `wwise-vorbis-v1` quantization/RIFF rules, Python-free reproduction, and cache keys
- [Build & Development Guide](docs/building.md): Build prerequisites, submodule/sdist layout, wheel packaging, and local verification
- The [Upstream Binding & Maintainer Guide](docs/developer-upstream-binding.md) covers the shared native module, Standard and Lite builds, upstream revisions, and maintenance.

## License

- Wrapper code is licensed under `BSD-3-Clause`; see [LICENSE](LICENSE)
- Third-party components and license index: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)
- Bundled third-party license texts:
  - `LICENSES/pybind11.txt`
  - `LICENSES/libogg-1.3.5.txt`
  - `LICENSES/libvorbis-1.3.7.txt`
  - `vendor/vgmstream/COPYING`
  - `vendor/vgmstream/ext_libs/licenses/*`
