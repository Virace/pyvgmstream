# 能力与平台边界

本文档面向选型评估与库使用者，汇总 `pyvgmstream` 当前已支持的能力、未覆盖范围及平台边界。

## 状态定义

| 状态 | 含义 |
| --- | --- |
| `已支持` | 已实现并具备自动化验证覆盖 |
| `部分支持` | 已提供基础能力或可选扩展入口，完整场景需额外配置或自行接入 |
| `未支持` | 当前版本未提供 |

## 能力矩阵

| 类别 | 能力 | 状态 | 入口 | 说明 |
| --- | --- | --- | --- | --- |
| 探测与日志 | 文件 / 内存元信息探测 | `已支持` | `probe()` / `probe_buffer()` | 返回 `StreamInfo`，投影上游公开 `format` 字段与 `wav_rule` |
| 探测与日志 | 上游全局日志回调 | `已支持` | `set_log_callback()` / `disable_log_callback()` | 进程级桥接 `libvgmstream_set_log()` |
| 流式解码 | 文件 / 内存解码流 | `已支持` | `open_stream()` / `open_stream_from_buffer()` | 内存输入接受 `bytes` / `bytearray` / `memoryview` + `filename_hint` |
| 流式解码 | 通用格式与 PCM16 读帧 | `已支持` | `StreamHandle.read_frames()` / `read_pcm16()` | `DecodeConfig` 指定 `PCM16`/`PCM24`/`PCM32`/`FLOAT` 与 `ignore_loop` |
| 流式解码 | 位置查询、跳转与重置 | `已支持` | `tell_*()` / `seek_*()` / `reset()` / `done` | 解码流级进度与定位（非播放设备时钟） |
| WAV 导出 | 文件 / 字节 / 顺序输出流 | `已支持` | `decode_to_wav_*()` / `decode_buffer_to_wav_*()` / `StreamHandle.write_wav()` | [文件导出](api.md#4-单文件-wav-导出)采用临时文件原子替换，顺序输出支持不可定位的二进制流 |
| WAV 导出 | Wwise Vorbis 确定性 WAV | `已支持` | `WWISE_VORBIS_WAV_RULE` / `wav_rule` | 单/双声道 Wwise Vorbis 遵循 [`wwise-vorbis-v1`](wav-reproduction/README.md) |
| 批量转码 | 递归目录 / 列表批量转 WAV | `已支持` | `transcode_tree()` / `transcode_many()` | 支持多进程、写入前路径预检与异步进度回调 `BatchTranscodeProgress` |
| 导出格式 | OGG 或其他容器导出 | `未支持` | — | 仅支持 WAV 导出 |
| 播放控制 | 会话状态控制（暂停/恢复/停止/跳转/音量） | `已支持` | `PlaybackSession` / `PlaybackSnapshot` | 独立于 UI，基于 PCM16 解码流与线性音量缩放 |
| 播放控制 | 音频设备输出 | `部分支持` | `create_sounddevice_session()` / `PCM16Sink` | 默认设备输出需安装 `playback` extra，也可实现自定义 `PCM16Sink` |
| 播放控制 | 倍速 / 变速不变调 | `未支持` | — | 无时间拉伸或重采样层 |
| 格式覆盖 | `.wem` 主路径 | `已支持` | 全部公开 API | 正式支持与持续验证的主要目标格式 |
| 格式覆盖 | 其他 `vgmstream` 支持格式 | `部分支持` | 全部公开 API | 沿同一公开路径可自然打开，但不做单独格式适配或兼容承诺 |

## Web Lite

[`vgmstream-lite`](../web/README.md) 接收本地原件，使用默认子流并忽略循环。试听通过 `openStream` 独立读取。正式导出使用 `saveWav` 分块写入文件句柄，或由 `decodeWav` 返回完整 Blob。

下表为 Windows x64 Chromium 159 的实际保存范围。对照 V4 `a651078`、`pyvgmstream` 发布版 `v0.2.0` 的原写盘入口，逐份固定输入字节和文件名提示。PCM16、PCM24、PCM32、Float32 与 `auto` 五种选择均在关闭浏览器文件后回读比较，包含头、采样、尾帧和对齐字节。

| 输入 | 回读覆盖 | `auto` 实际格式 | 可交付范围 |
| --- | --- | --- | --- |
| Wwise Vorbis，单声道与立体声 | 400 份完整 aoTuV 603 输入和 1 份 v34 三头包，含循环与奇数帧 | Float32 | `wwise-vorbis-v1` |
| Wwise Vorbis，六声道 | 1 份完整 aoTuV 603 输入 | Float32 | 实测文件一致，`wavRule` 为 `null` |
| Wwise PCM16 | 19 份单声道、2 份立体声，小端 | PCM16 | 沿用上游转换，`wavRule` 为 `null` |
| 普通 Ogg Vorbis | 2 份单声道、5 份立体声 | Float32 | 沿用上游转换，`wavRule` 为 `null` |
| Wwise Vorbis 预加载片段 | 2 份单声道、3 份立体声 | Float32 | 仅对应实际可解码部分，`partialRiff` 为 `true` |

另以 4 份保留原有 Vorbis 码本内容、仅替换索引的构造样本验证 standard 外部码本分支。其 20 份成品与 V4 一致。完整 setup、精简内联码本和大端 PCM16 尚未用实际成品对照。其他上游解码器不在 Lite 清单内。浏览器需要支持 WebAssembly 异常处理，按块保存还需可写的文件句柄。

## 平台与验证边界

- **Python 版本**：支持 Python `>=3.10`；发布 workflow 覆盖 CPython `3.10`–`3.15`。
- **目标架构**：提供 Windows `x64`、Linux `x86_64`、macOS `arm64` 预编译 wheel；不提供 32 位及 macOS `x64` wheel。
- **跨平台 WAV 一致性**：`wwise-vorbis-v1` 已在 Windows `x64` 与 Linux `x86_64` 完成交叉实测验证；macOS `arm64` 尚未在本机实测逐字节一致性。

源码构建与本地开发见 [构建与开发指南](building.md)；面向维护者的上游公开接口接入状态见 [上游绑定与维护说明](developer-upstream-binding.md#45-待接入的-libvgmstream-公共接口)。
