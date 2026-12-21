# pyvgmstream API 参考

本文档记录 `pyvgmstream` 的全部公开接口、核心模型与行为契约。安装与源码构建见 [构建与开发指南](building.md)。

## 1. 核心类型与异常

### `SampleFormat(IntEnum)`

| 成员 | 数值 | 含义 |
| --- | ---: | --- |
| `SampleFormat.PCM16` | `1` | 16 位有符号小端整数 PCM（每采样 2 字节） |
| `SampleFormat.PCM24` | `2` | 24 位有符号小端整数 PCM（每采样 3 字节） |
| `SampleFormat.PCM32` | `3` | 32 位有符号小端整数 PCM（每采样 4 字节） |
| `SampleFormat.FLOAT` | `4` | 32 位 IEEE 浮点 PCM（每采样 4 字节） |

### `DecodeConfig`

```python
@dataclass(frozen=True, slots=True)
class DecodeConfig:
    sample_format: SampleFormat | None = None
    ignore_loop: bool | None = None
```

- `sample_format`：为 `None` 时，单声道和立体声 Wwise Vorbis 默认输出 `SampleFormat.FLOAT`，其他输入沿用上游默认格式。对前者指定整数格式时，直接从 Float32 按目标位深就近取偶并饱和（无抖动）。
- `ignore_loop`：`True` 忽略循环（可保留循环终点后的尾音）；`False` 保留循环处理；`None` 沿用上游默认策略。

### 常量、异常与输入约定

- `WWISE_VORBIS_WAV_RULE`：包支持的 Wwise Vorbis WAV 规则标识，当前值为 `"wwise-vorbis-v1"`。
- `PyVGMStreamError`：基础异常类型；`pyvgmstream.errors.OptionalDependencyError` 继承自该异常，在缺失可选后端依赖时抛出。
- 路径参数接受 `str | os.PathLike[str]`；内存输入参数接受 `bytes | bytearray | memoryview`，并要求非空 `filename_hint`（其扩展名参与上游格式识别）。

## 2. 元信息探测

- `probe(path, *, subsong=0, config=None) -> StreamInfo`
- `probe_buffer(data, *, filename_hint, subsong=0, config=None) -> StreamInfo`

`subsong=0` 表示上游默认子流。返回只读数据类 `StreamInfo`：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `source_path` | `str` | 源文件路径（内存输入为 `filename_hint`） |
| `subsong` / `subsong_count` | `int` | 当前子流编号与子流总数 |
| `backend_name` | `str` | 原生后端标识 |
| `sample_rate` | `int` | 输出采样率（Hz） |
| `sample_format` / `sample_size` | `SampleFormat` / `int` | 实际输出采样格式与单采样字节数 |
| `channels` / `input_channels` | `int` | 输出声道数与原始输入声道数 |
| `channel_layout` | `int` | 输出声道布局位掩码 |
| `stream_samples` / `play_samples` | `int` | 原始流样本数与当前配置下的可播放样本数 |
| `duration_seconds` | `float` | 当前配置下的总时长（秒） |
| `stream_bitrate` | `int` | 平均码率 |
| `loop_start` / `loop_end` | `int` | 循环起止样本位置 |
| `loop_flag` / `play_forever` | `bool` | 是否含循环点 / 当前配置是否无限循环 |
| `codec_name` / `layout_name` / `meta_name` | `str` | 上游公开的编码、布局与容器描述 |
| `wav_rule` | `str \| None` | 适用的 WAV 转换规则，见 [4.1](#41-wav_rule-与可复现输出) |

```python
from pyvgmstream import probe, probe_buffer

info = probe("example.wem")
print(info.sample_rate, info.channels, info.duration_seconds, info.codec_name, info.wav_rule)

buf_info = probe_buffer(wem_bytes, filename_hint="sound.wem")
print(buf_info.sample_format, buf_info.sample_size)
```

## 3. 解码流读取

- `open_stream(path, *, subsong=0, config=None) -> StreamHandle`
- `open_stream_from_buffer(data, *, filename_hint, subsong=0, config=None) -> StreamHandle`

`StreamHandle` 支持上下文管理器协议（`with ... as stream:`），主要方法与只读属性：

- `read_frames(frame_count: int) -> bytes`：按当前输出格式读取交错音频帧。
- `write_wav(output, *, first_block: bytes = b"", chunk_frames: int = 4096) -> int`：从有限流顺序输出完整 WAV，返回含首块的实际帧数。封装规则见[单文件 WAV 导出](#4-单文件-wav-导出)。
- `read_pcm16(frame_count: int) -> bytes`：PCM16 便捷层；当前流输出格式非 `SampleFormat.PCM16` 时抛出 `ValueError`。
- `tell_samples() -> int` / `tell_seconds() -> float`：查询当前解码器位置。
- `seek_samples(position: int) -> None` / `seek_seconds(position: float) -> None` / `reset() -> None`：跳转位置或重置至起点。
- `close() -> None`：释放底层解码句柄。
- 只读属性：`done`、`sample_rate`、`sample_format`、`sample_size`、`wav_rule`（需在关闭流前读取）、`channels`、`input_channels`、`channel_layout`、`stream_samples`、`play_samples`、`duration_seconds`、`stream_bitrate`、`loop_start`、`loop_end`、`play_forever`。

**位置计数说明**：上游解码器存在内部预读，`tell_samples()` 可能领先于调用方已收到的帧数。需要精确统计已消费帧数时，按每次返回块累加 `len(chunk) // (stream.channels * stream.sample_size)`（包含 `done` 变为 `True` 时返回的尾块）。

```python
from pyvgmstream import DecodeConfig, SampleFormat, open_stream, open_stream_from_buffer

with open_stream("example.wem") as stream:
    chunk = stream.read_frames(4096)
    print(stream.sample_format, stream.wav_rule, len(chunk), stream.done)
    frames = stream.write_wav(output, first_block=chunk)

with open_stream_from_buffer(
    wem_bytes,
    filename_hint="sound.wem",
    config=DecodeConfig(sample_format=SampleFormat.PCM16),
) as stream:
    pcm16_chunk = stream.read_pcm16(4096)
```

**0.3.0 新增** `StreamHandle.write_wav()`，可复用已读首块向不可定位的输出流交付完整 WAV。现有文件和字节导出接口及 `wwise-vorbis-v1` 规则保持不变。

`write_wav` 先按 `play_samples` 写头，再写首块和后续各块。新打开的流可省略 `first_block`。已读时传入从起点到当前为止的全部原始帧，期间不要跳转。调用方负责首块来源和内容，方法只检查帧对齐与数量。后续按正整数 `chunk_frames` 请求帧，直到读到空块。超出声明帧数、提前结束或空块时 `done` 仍为假会导致写入失败。

`output` 可为二进制文件或只实现 `write(data: bytes) -> int` 的对象。写入从当前位置开始，无需定位。正数短写会续写未接收部分，无进展或返回无效计数会抛出 `OSError`。读取、写入及取消异常原样传播。方法不关闭任一对象，不刷新或截断输出。失败时输入可能已推进，部分输出由调用方处理。

## 4. 单文件 WAV 导出

- `decode_to_wav_file(in_path, out_path, *, config=None) -> DecodeResult`
- `decode_to_wav_bytes(path, *, config=None) -> bytes`
- `decode_buffer_to_wav_file(data, out_path, *, filename_hint, config=None) -> DecodeResult`
- `decode_buffer_to_wav_bytes(data, *, filename_hint, config=None) -> bytes`

文件导出返回 `DecodeResult`：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `output_path` | `Path` | 解析后的输出 WAV 路径 |
| `sample_rate` / `channels` | `int` | 导出 WAV 的采样率与声道数 |
| `frame_count` | `int` | 有效音频总帧数 |
| `byte_count` | `int` | 完整 WAV 文件字节数（含头部与对齐补齐字节） |
| `wav_rule` | `str \| None` | 本次导出采用的规则标识 |

**行为契约**：

- 四个导出入口均使用默认子流（`subsong=0`）。
- 文件导出先分块写入目标目录的临时文件，关闭输入与临时文件后原子替换目标；允许覆盖已有普通文件，解码或写入失败时保留旧文件。`decode_to_wav_file()` 在打开输入前校验路径，输出与输入指向同一文件时抛出 `ValueError`。
- 封装采用小端 RIFF/WAVE：`SampleFormat.FLOAT` 写入 IEEE 浮点格式码 `3` 与记录帧数的 `fact` 块；奇数长度的 `data` 块按 [RIFF 规范](https://learn.microsoft.com/en-us/windows/win32/xaudio2/resource-interchange-file-format--riff-) 在末尾补 1 个零字节。`frame_count` 与 `data` 长度字段不含该补齐字节；`byte_count`、RIFF 长度字段及 32 位上限检查计入该字节，超限抛出 `OverflowError`。

### 4.1 `wav_rule` 与可复现输出

`wav_rule: str | None` 在打开流时由解码器根据实际编码与声道数判定。命中单声道或立体声 Wwise Vorbis 时返回 `WWISE_VORBIS_WAV_RULE`（`"wwise-vorbis-v1"`），其余编码或布局返回 `None`。该字段只作为 API 元数据返回，不写入 WAV 文件。

| 场景 | 读取位置 | 契约说明 |
| --- | --- | --- |
| 元信息探测 | `StreamInfo.wav_rule` | `probe()` / `probe_buffer()` 直接返回 |
| 流式读取 | `StreamHandle.wav_rule` | 在关闭流前读取 |
| 单文件导出 | `DecodeResult.wav_rule` | 成功写出后返回；失败抛出异常 |
| 批量导出 | `BatchTranscodeItemResult.wav_rule` | 仅成功且命中规则时非 `None`；失败项与未命中项均为 `None` |
| 字节导出 | 无（仅返回 `bytes`） | 如需同时记录规则，以相同输入、默认子流与配置调用 `probe()` / `probe_buffer()` |

```python
from pyvgmstream import DecodeConfig, SampleFormat, WWISE_VORBIS_WAV_RULE, decode_to_wav_file

config = DecodeConfig(sample_format=SampleFormat.PCM16, ignore_loop=True)
result = decode_to_wav_file("input.wem", "output.wav", config=config)
if result.wav_rule == WWISE_VORBIS_WAV_RULE:
    print(result.output_path, result.byte_count)
```

完整的量化公式、封装规则、无 Python 复现步骤与缓存键设计见 [WAV 规范与独立复现](wav-reproduction/README.md#规则标识与缓存)。

## 5. 批量转码

```python
transcode_many(
    sources,
    output_root,
    *,
    input_root=None,
    workers=min(os.cpu_count() or 1, 8),
    chunk_frames=65536,
    dispatch_chunksize=1,
    config=None,
    progress_callback=None,
) -> BatchTranscodeSummary

transcode_tree(
    input_root,
    output_root,
    *,
    workers=min(os.cpu_count() or 1, 8),
    chunk_frames=65536,
    dispatch_chunksize=1,
    limit=None,
    pattern="*.wem",
    config=None,
    progress_callback=None,
) -> BatchTranscodeSummary
```

### 返回类型

- `BatchTranscodeSummary`：`input_root: Path | None`、`output_root: Path | None`、`processed_count: int`、`failed_count: int`、`results: tuple[BatchTranscodeItemResult, ...]`，只读属性 `success_count: int`。
- `BatchTranscodeItemResult`：`source_path: Path`、`output_path: Path`、`frame_count: int`、`byte_count: int`、`error: str | None`、`wav_rule: str | None`，只读属性 `success: bool`。
- `BatchTranscodeProgress`：`completed_count: int`、`total_count: int`、`failed_count: int`。

### 行为契约

- **目录映射**：`transcode_many()` 在 `input_root=None` 时平铺输出到 `output_root`；传入共同 `input_root` 或调用 `transcode_tree()` 时保留相对目录结构。
- **写入前整批预检**：父进程在启动工作进程前解析并校验全部路径（覆盖相对路径、符号链接、已有文件硬链接及 Windows 大小写）。若任一输入越出 `input_root`、多个目标重合、目标路径与另一目标的父目录冲突，或目标指向任意输入文件，整批抛出 `ValueError`，不写入任何文件也不触发进度回调。`transcode_tree()` 的 `input_root` 不存在或不是目录时抛出 `FileNotFoundError`。
- **单条失败隔离**：预检通过后，单条缺文件、解码或写入错误只记录在对应条目的 `error` 中。`results` 保持输入顺序，`processed_count` 包含失败项，原子替换以单个文件为单位。
- **多进程与进度回调**：串行与多进程均传递完整 `DecodeConfig`。父进程按输入顺序收集结果，通过后台线程异步调用 `progress_callback`（前置长任务可能推迟后续完成项的进度推送）；回调异常被忽略，不中断转码。

```python
from pyvgmstream import BatchTranscodeProgress, transcode_tree


def on_progress(progress: BatchTranscodeProgress) -> None:
    print(progress.completed_count, progress.total_count, progress.failed_count)


if __name__ == "__main__":
    summary = transcode_tree("input_wem", "output_wav", workers=4, progress_callback=on_progress)
    for item in summary.results:
        if item.success:
            print(item.output_path, item.wav_rule)
        else:
            print(item.source_path, item.error)
```

## 6. 上游日志桥接

- `LogLevel(IntEnum)`：`ALL` (`0`)、`DEBUG` (`20`)、`INFO` (`30`)、`NONE` (`100`)
- `set_log_callback(callback=None, *, level=LogLevel.INFO) -> None`
- `disable_log_callback() -> None`

直接桥接上游 `libvgmstream_set_log()`，作用域为进程级全局状态而非单个 `StreamHandle`。`callback` 签名为 `(level: LogLevel | int, message: str) -> None`；传入 `callback=None` 时回退到上游默认 stdout 输出。

```python
from pyvgmstream import LogLevel, disable_log_callback, set_log_callback

set_log_callback(lambda level, message: print(level, message), level=LogLevel.DEBUG)
# 执行 probe / open_stream / decode 等操作
disable_log_callback()
```

## 7. 播放控制与可选后端

### 核心类型

- `PlaybackState(Enum)`：`IDLE`、`PLAYING`、`PAUSED`、`STOPPED`、`FINISHED`、`ERROR`。
- `PCM16Sink(Protocol)`：自定义音频输出后端需实现三个方法：
  - `open(*, sample_rate: int, channels: int) -> None`
  - `write(chunk: bytes) -> None`
  - `close() -> None`
- `PlaybackSession(source_path, *, sink, volume_percent=100.0, block_frames=4096)`：
  - 后台线程以 `DecodeConfig(sample_format=SampleFormat.PCM16)` 打开流，按 `volume_percent` 做线性音量缩放后写入 `sink`。
  - 方法：`start()`（已启动时抛 `PyVGMStreamError`）、`pause()`、`resume()`、`stop()` / `close()`（等待后台线程退出）、`wait(timeout=None) -> bool`、`seek_samples(position: int)`、`seek_seconds(position: float)`、`snapshot() -> PlaybackSnapshot`。
- `PlaybackSnapshot`：只读快照，包含 `source_path`、`state`、`position_samples`、`position_seconds`、`sample_rate`、`channels`、`input_channels`、`channel_layout`、`stream_samples`、`play_samples`、`duration_seconds`、`stream_bitrate`、`loop_start`、`loop_end`、`play_forever`、`done`、`recent_error`。

### 默认可选后端（`sounddevice`）

- `pyvgmstream.playback.backends.sounddevice.create_sounddevice_session(source_path, *, volume_percent=100.0, block_frames=4096) -> PlaybackSession`
- `pyvgmstream.playback.backends.sounddevice.SoundDeviceSink`

未安装 `playback` extra 不影响核心包导入；调用 `SoundDeviceSink.open()` 且缺少 `sounddevice` 时抛出 `OptionalDependencyError`。

```python
from pyvgmstream.playback.backends.sounddevice import create_sounddevice_session

session = create_sounddevice_session("example.wem", volume_percent=25.0)
session.start()
session.wait()
print(session.snapshot().duration_seconds)
```
