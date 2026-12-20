"""通过指定解释器中已安装的 pyvgmstream 测量内存输入。"""

from base64 import b64decode
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import platform
import sys
from time import perf_counter_ns

import pyvgmstream as vgm
from pyvgmstream import _native


def main() -> None:
    """预热后计时，在计时区间外对照独立 PCM 摘要和顺序解码窗口。"""
    spec = json.load(sys.stdin)
    times = defaultdict(list)
    windows = []
    frames, block = spec["frames"], spec["block"]
    options = {"filename_hint": "score.wem"}
    pcm16 = vgm.DecodeConfig(sample_format=vgm.SampleFormat.PCM16, ignore_loop=True)
    floating = vgm.DecodeConfig(sample_format=vgm.SampleFormat.FLOAT, ignore_loop=True)

    def record(key: str, iteration: int, start: int) -> None:
        elapsed = perf_counter_ns() - start
        if iteration:
            times[key].append(elapsed / 1e6)

    for name, encoded in spec["inputs"].items():
        data = b64decode(encoded)
        for iteration in range(spec["rounds"] + 1):
            start = perf_counter_ns()
            stream = vgm.open_stream_from_buffer(data, config=pcm16, **options)
            record(f"{name}.open", iteration, start)
            with stream:
                if stream.play_samples != frames:
                    raise ValueError("Unexpected frame count")
                for percent in [0, *spec["seek"]]:
                    pos = frames * percent // 100
                    start = perf_counter_ns()
                    if percent:
                        stream.seek_samples(pos)
                    chunk = stream.read_frames(block)
                    record(f"{name}.seek{percent}" if percent else f"{name}.first", iteration, start)
                    if stream.tell_samples() != pos + block:
                        raise ValueError(f"{name}: wrong position after frame {pos}")
                    windows.append((name, pos, chunk))

    data = b64decode(spec["inputs"]["indexed"])
    for fmt, config, offset in (("pcm16", pcm16, 44), ("float", floating, 56)):
        for iteration in range(spec["rounds"] + 1):
            start = perf_counter_ns()
            wav = vgm.decode_buffer_to_wav_bytes(data, config=config, **options)
            record(f"indexed.wav-{fmt}", iteration, start)
            payload = memoryview(wav)[offset:]
            if sha256(payload).hexdigest() != spec["digests"][fmt]:
                raise ValueError(f"Invalid {fmt} WAV payload")
            if fmt == "pcm16" and not iteration:
                for name, pos, chunk in windows:
                    if chunk != payload[2 * pos:2 * (pos + block)]:
                        raise ValueError(f"{name}: wrong PCM window at frame {pos}")

    binary = Path(_native.__file__)
    digest = sha256(binary.read_bytes())
    for module in sorted(Path(vgm.__file__).parent.rglob("*.py")):
        digest.update(module.read_bytes())
    print(json.dumps({
        "version": vgm.__version__, "runtime": platform.python_version(),
        "upstream": getattr(_native, "UPSTREAM_COMMIT", None),
        "sha256": digest.hexdigest(), "samples_ms": times,
    }))


if __name__ == "__main__":
    main()
