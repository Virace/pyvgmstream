# pyvgmstream

[![PyPI version](https://img.shields.io/pypi/v/pyvgmstream)](https://pypi.org/project/pyvgmstream/)

[English](README.en.md)

`pyvgmstream` 是 `vgmstream` 公共 C API（`libvgmstream`）的 Python 原生绑定与薄封装，面向 `.wem` 音频的元信息探测、流式解码、WAV 导出与批量转码，并提供可选的本地播放会话层。单声道与立体声 Wwise Vorbis 支持按 [`wwise-vorbis-v1`](docs/wav-reproduction/README.md) 规范复现逐字节一致的 WAV 输出。

同仓的 [`vgmstream-lite`](web/README.md) 将公共解码器编译成 JS/WASM，供浏览器读取本地 Wwise Vorbis、Wwise PCM16 与普通 Ogg Vorbis，支持独立试听和 WAV 保存。

## 核心能力

- **元信息与流式解码**：支持本地文件与内存字节输入，按需读取 `Float32` / `PCM16` / `PCM24` / `PCM32` 交错帧，支持 `seek`、`reset` 与上游日志回调。
- **WAV 导出与批量转码**：提供 `decode_to_wav_file()`、`decode_to_wav_bytes()` 及内存输入变体，以及支持多进程与进度回调的 `transcode_tree()` / `transcode_many()`。
- **Wwise Vorbis 确定性输出**：默认将单声道和立体声 Wwise Vorbis 解码为 Float32；请求整数位深时从 Float32 直接就近取偶量化并饱和，通过 `wav_rule` 标识生效规则。
- **可选播放控制**：提供后端无关的 `PlaybackSession` / `PCM16Sink`，并内置基于 `sounddevice` 的默认播放后端。

## 安装

支持 Python `>=3.10`，提供 Windows `x64`、Linux `x86_64` 与 macOS `arm64` 预编译 wheel：

```bash
pip install pyvgmstream

# 如需默认本地播放后端（sounddevice）
pip install "pyvgmstream[playback]"
```

需要从源码编译、打包 wheel 或配置本地开发环境，见 [构建与开发指南](docs/building.md)。

## 快速上手

### 探测元信息与流式读取

```python
from pyvgmstream import open_stream, probe

info = probe("example.wem")
print(info.sample_rate, info.channels, info.duration_seconds, info.codec_name, info.wav_rule)

with open_stream("example.wem") as stream:
    chunk = stream.read_frames(4096)
    print(stream.sample_format, stream.sample_size, len(chunk), stream.tell_seconds())
```

### 导出 WAV 文件与字节

```python
from pyvgmstream import (
    DecodeConfig,
    SampleFormat,
    WWISE_VORBIS_WAV_RULE,
    decode_to_wav_bytes,
    decode_to_wav_file,
)

# 默认输出（单/双声道 Wwise Vorbis 默认 Float32，其他格式沿用上游默认）
result = decode_to_wav_file("example.wem", "example.wav")
print(result.output_path, result.frame_count, result.wav_rule)

# 显式指定 PCM16 并忽略循环，按 wwise-vorbis-v1 规则导出
config = DecodeConfig(sample_format=SampleFormat.PCM16, ignore_loop=True)
pcm16 = decode_to_wav_file("example.wem", "pcm16.wav", config=config)
assert pcm16.wav_rule == WWISE_VORBIS_WAV_RULE

# 直接获取完整 WAV 字节
payload = decode_to_wav_bytes("example.wem", config=config)
print(len(payload))
```

### 递归批量转码为 WAV

```python
from pyvgmstream import BatchTranscodeProgress, transcode_tree


def on_progress(progress: BatchTranscodeProgress) -> None:
    print(f"{progress.completed_count}/{progress.total_count} (failed={progress.failed_count})")


if __name__ == "__main__":
    summary = transcode_tree("input_wem", "output_wav", workers=4, progress_callback=on_progress)
    print(summary.success_count, summary.failed_count)
```

### 本地播放（可选）

```python
from pyvgmstream.playback.backends.sounddevice import create_sounddevice_session

session = create_sounddevice_session("example.wem", volume_percent=25.0)
session.start()
session.wait()
print(session.snapshot().duration_seconds)
```

## 文档

- [API 参考](docs/api.md)：完整公开接口、模型定义、参数与行为契约（含内存输入、日志桥接与自定义 `PCM16Sink`）
- [能力与平台边界](docs/capability-matrix.md)：已支持与未支持能力、平台与格式范围速查
- [Wwise Vorbis WAV 规范与独立复现](docs/wav-reproduction/README.md)：`wwise-vorbis-v1` 量化与封装定义、无 Python 复现步骤与缓存约定
- [构建与开发指南](docs/building.md)：三平台编译前提、submodule/sdist 差异、wheel 打包与本地测试验证
- [上游绑定与维护说明](docs/developer-upstream-binding.md) 介绍公共 Native 模块、Standard 与 Lite 构建、上游修订和维护入口。

## 许可证

- 包装层自有代码使用 `BSD-3-Clause`，见 [LICENSE](LICENSE)
- 第三方组件与许可证索引见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)
- 收录的第三方许可证文本：
  - `LICENSES/pybind11.txt`
  - `LICENSES/libogg-1.3.5.txt`
  - `LICENSES/libvorbis-1.3.7.txt`
  - `vendor/vgmstream/COPYING`
  - `vendor/vgmstream/ext_libs/licenses/*`
