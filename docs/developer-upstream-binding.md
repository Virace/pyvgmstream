# pyvgmstream 上游绑定与维护说明

本文档面向仓库维护者，记录 `pyvgmstream` 的架构分层、vendored 上游修订映射、运行时与构建耦合点、维护入口及后续待接入的 `libvgmstream` 公共接口。源码编译与本地测试命令见 [构建与开发指南](building.md)。

## 1. 分层与边界

当前实现分为三层：

1. **Python 公共 API 层**（`src/pyvgmstream/*.py`）：参数校验、对象模型投影、异常语义、WAV 封装、批量转码与播放会话编排。
2. **原生绑定与 Wwise Vorbis 转换层**（`src/native/module.cpp`、`src/native/vorbis/`）：仅包含上游公开头 `libvgmstream.h` 与 `libvgmstream_streamfile.h`，实现解码策略、内存 IO 桥接、日志桥接与 `wwise-vorbis-v1` 量化。
3. **上游输入与构建编排层**（`CMakeLists.txt`、`cmake/resolve_vgmstream.cmake`、`vendor/vgmstream`、`vendor/xiph/`）：准备 vendored 源码并静态链接依赖。

已保持的核心边界：不引入上游内部头 `vgmstream.h`，不访问上游私有 `priv` 数据，不在 Python 层暴露上游复杂配置结构或承接格式兼容特判。运行时耦合主要来自公开结构字段读取，而主要脆弱点落在构建层对上游目录布局与 CMake 目标名的依赖。

## 2. 上游修订与直接依赖

### 2.1 vendored 修订与文件映射

当前锁定的 vendored 上游提交：

- `vendor/vgmstream @ 5d01f5717c1489101918258fbed97659a390c356`

`wwise-vorbis-v1` 的量化、封装与校验基线见 [WAV 规范与独立复现](wav-reproduction/README.md)，独立参考程序与 Python 扩展共用同一套 CMake 配方与量化函数。

| 本地文件 | 角色 | 上游文件 | 说明 |
| --- | --- | --- | --- |
| `CMakeLists.txt` | 顶层构建入口 | 无 | 编排 Python 扩展构建，不直接硬编码上游路径 |
| `cmake/resolve_vgmstream.cmake` | 源码与依赖解析 | `vendor/vgmstream/src/CMakeLists.txt` | 定位子模块，校验并解压 `vendor/xiph/` 两份源码包 |
| `src/native/vorbis/CMakeLists.txt` | 原生编译配方 | `vendor/vgmstream/cmake/vgmstream.cmake`、`vendor/vgmstream/src/CMakeLists.txt` | 编译静态 `ogg`/`vorbis`/`vorbisfile` 与 `libvgmstream`，同时支持独立构建 CLI 与参考程序 |
| `src/native/vorbis/wav.hpp` | 量化与复现辅助 | 无 | 扩展共用浮点环境校验与量化实现，独立程序额外使用 WAV 头生成函数 |
| `src/native/module.cpp` | 原生桥接层 | `vendor/vgmstream/src/libvgmstream.h` | 基于上游公开 API 导出 pybind11 模块 `_native` |
| `src/native/module.cpp` | 原生桥接层 | `vendor/vgmstream/src/libvgmstream_streamfile.h` | 桥接 `stdio` 路径输入与本地内存 `libstreamfile_t` |

### 2.2 公开头文件与调用函数

`src/native/module.cpp` 仅包含两份上游公开头文件：

- `vendor/vgmstream/src/libvgmstream.h`
- `vendor/vgmstream/src/libvgmstream_streamfile.h`

实际调用的上游公开函数：

- 上下文与版本：`libvgmstream_get_version`、`libvgmstream_init`、`libvgmstream_free`
- 配置与打开：`libvgmstream_setup`、`libvgmstream_open_stream`
- 解码与定位：`libvgmstream_fill`、`libvgmstream_get_play_position`、`libvgmstream_seek`、`libvgmstream_reset`
- 全局日志：`libvgmstream_set_log`
- 流文件 IO：`libstreamfile_open_from_stdio`、`libstreamfile_close`

### 2.3 读取的公开结构字段

绑定层通过 `snapshot_format()` 与 `snapshot_decoder()` 集中读取以下公开结构字段：

- `libvgmstream_t`：`format`、`decoder`
- `libvgmstream_format_t`：`sample_rate`、`sample_format`、`sample_size`、`channels`、`input_channels`、`channel_layout`、`subsong_index`、`subsong_count`、`stream_samples`、`play_samples`、`stream_bitrate`、`loop_start`、`loop_end`、`loop_flag`、`play_forever`、`codec_name`、`layout_name`、`meta_name`
- `libvgmstream_decoder_t`：`buf_bytes`、`done`

### 2.4 构建与静态依赖

Git 构建依赖 `vendor/vgmstream` 子模块，sdist 内置同版编译所需子集。两者均校验 `vendor/xiph/` 内的 `libogg 1.3.5` 与 `libvorbis 1.3.7` 源码包 SHA-256 后静态链接进扩展。升级依赖版本时需同步核对归档、校验值、许可证文本、浮点编译选项与 `tone.wem` 四种 WAV 摘要。

## 3. 核心路径工作原理

### 3.1 `probe()` / `probe_buffer()`

通过 `open_configured_stream()` 执行真实打开与策略应用，再由 `snapshot_format()` 读取公开元信息。`OutputFormat` 描述调用方实际收到的采样格式、位宽与 `wav_rule`（上游内部 Float32 缓冲区与请求输出的整数位宽可不同）。Python 包导入时会校验 `_native.WWISE_VORBIS_WAV_RULE` 与包常量一致。

### 3.2 `open_stream()` / `open_stream_from_buffer()`

路径与内存入口共用打开流程：先调用 `libvgmstream_open_stream()`，再由 `apply_decode_policy()` 根据公开格式判定策略并在首次读取前调用一次 `libvgmstream_setup()`。

- `build_default_decode_policy()` 默认保留上游循环语义（`ignore_loop=false`），调用方可经 `DecodeConfig(ignore_loop=...)` 覆盖。
- 仅当 `codec_name == "Custom Vorbis"`、`meta_name == "Audiokinetic Wwise RIFF header"` 且 `channels in (1, 2)` 时，向上游请求 `LIBVGMSTREAM_SFMT_FLOAT` 并命中 `wwise-vorbis-v1`（默认交付 Float32，请求整数时本地量化）。升级上游时必须复核这两处公开描述字符串。
- 其他输入直接将请求格式传给上游，未指定时沿用上游默认。

### 3.3 `StreamHandle`

`StreamHandle` 将调用直接转发至原生句柄：`read_frames()` → `libvgmstream_fill()`，`read_pcm16()` 在 `SampleFormat.PCM16` 下复用 `read_frames()`，`tell_samples()` / `seek_samples()` / `reset()` / `done` 对应上游同名能力。

`read_frames()` 每次校验返回帧数与字节数并消费同时标记 `done` 的尾块。Wwise Vorbis 在句柄内复用浮点缓冲区并直接写出目标字节串；从起点连续读取有限流时校验总帧数，发生非零跳转后停止累计。元信息字段除 `duration_seconds`（`play_samples / sample_rate`）外均直接投影自上游 `format`。

### 3.4 `decode_to_wav_*()`

文件导出由 `_paths.py` 先排除原地覆盖；路径与内存输入共用 `_wav.py` 分块写入器（单文件每次 4,096 帧）。写入器按实际写入的 PCM 字节数回填 RIFF/WAVE 头与浮点 `fact` 块，并在 `data` 为奇数字节时于末尾补 1 零字节；文件导出在关闭输入与同目录临时文件后原子替换目标。项目支持 Python `>=3.10`，因此统一使用自维护的最小 WAV 写入器而不依赖 Python 3.15 新增的 `wave.Wave_write.setformat`。

### 3.5 `transcode_many()` / `transcode_tree()`

父进程先消费全部输入并校验 `input_root` 边界、目标重名、文件/目录冲突及覆盖输入；通过预检后，串行与进程池共用 `_run_transcode_job()`（传递完整 `DecodeConfig` 与 `chunk_frames`），默认每次派发 1 个文件，父进程按输入顺序收集结果并经后台队列异步通知 `progress_callback`。

### 3.6 `PlaybackSession`

播放会话在后台线程中以 `SampleFormat.PCM16` 打开 `StreamHandle`，循环读取帧数据、按 `volume_percent` 线性缩放后写入 `PCM16Sink`，并通过 `PlaybackSnapshot` 暴露状态与上游元数据，不依赖任何上游播放器实现。

## 4. 耦合点与后续演进

### 4.1 公开结构字段耦合

`snapshot_format()` 与 `snapshot_decoder()` 已收口上游结构字段读取，`OutputFormat` 收口输出格式与 `wav_rule` 判定。新增元信息应沿用这两个入口；升级上游时需同时核对 `apply_decode_policy()` 依赖的 `codec_name` 与 `meta_name` 字符串。

### 4.2 IO 适配耦合

当前路径输入走 `libstreamfile_open_from_stdio()`，单文件内存输入走本地 memory-backed `libstreamfile_t`（拷贝为 `std::string` 交由 `shared_ptr<MemoryFile>` 共享，支持内部重开且不借用 Python 缓冲区）。通用 file-like 对象、自定义文件系统与伴生文件（companion-file）重开尚未抽象为独立 IO 适配模块。

### 4.3 全局日志回调耦合

`libvgmstream_set_log()` 为进程级全局回调而非实例级，维护 `src/native/module.cpp` 中日志桥接时需保证 GIL 获取、全局回调指针并发安全与生命周期清理。

### 4.4 仓库布局与 CMake 目标耦合

构建层直接依赖 `vendor/vgmstream` 的目录结构、`cmake/vgmstream.cmake`、`src/CMakeLists.txt`、`libvgmstream` 目标名及 `vendor/xiph/` 校验值。上游升级时应优先核查构建入口。

### 4.5 待接入的 `libvgmstream` 公共接口

以下条目均来自公开头文件 `libvgmstream.h` / `libvgmstream_streamfile.h`：

| 接口 / 结构 | 当前状态 | 接入价值 | 优先级 |
| --- | --- | --- | --- |
| `libvgmstream_setup` / `libvgmstream_config_t` | `部分支持` | 已接入 `ignore_loop` 与 `sample_format`；尚未开放淡出、音轨选择与混音控制 | 高 |
| `libstreamfile_open_buffered` / 自定义 `libstreamfile_t` | `部分支持` | 已支持单文件内存输入；尚未支持通用 file-like 与自定义文件系统 | 高 |
| `libvgmstream_close_stream` | `未支持` | 复用同一 context 切换多流 | 中 |
| `libvgmstream_get_title` | `未支持` | 提供流显示标题 | 中 |
| `libvgmstream_format_describe` | `未支持` | 输出上游格式摘要字符串 | 中 |
| `libvgmstream_is_valid` | `未支持` | 快速筛选有效音频文件 | 中 |
| `libvgmstream_get_extensions` / `libvgmstream_get_common_extensions` | `未支持` | 生成文件选择器扩展名过滤列表 | 低 |
| `libvgmstream_tags_*` | `未支持` | 接入上游标签读取 | 低 |

## 5. 维护入口

### 5.1 四个本地入口

1. **构建接入层**：`cmake/resolve_vgmstream.cmake`（源码路径与 SHA-256 校验）与 `src/native/vorbis/CMakeLists.txt`（编译目标、浮点选项与独立程序）。
2. **原生桥接层**：`src/native/module.cpp`（解码策略、公开结构快照、日志/内存桥接与 pybind11 导出）。
3. **Python 壳层**：`src/pyvgmstream/api.py`、`stream.py`、`models.py`、`_wav.py`、`transcode.py`。
4. **结构守门测试**：`tests/test_package_layout.py`（校验仓库布局、上游修订锚点与分层约束）。

### 5.2 常见变更场景

| 场景 | 先看哪个本地文件 | 再看哪个上游文件 | 验证方式 |
| --- | --- | --- | --- |
| 同一输入与参数下 WAV 摘要变化 | `src/native/vorbis/wav.hpp`、`src/pyvgmstream/_wav.py`、`src/native/module.cpp` | `vendor/vgmstream/src/base/api_decode_play.c`、锁定版 Xiph 源码 | 按 [WAV 规范](wav-reproduction/README.md) 依次比对浮点采样、量化与文件头，再核对 `wav_rule` |
| 调整日志桥接 | `src/native/module.cpp`、`src/pyvgmstream/log.py` | `vendor/vgmstream/src/libvgmstream.h` | `uv run pytest -q tests/test_log_api.py` |
| 调整内存输入适配或 `*_buffer` API | `src/native/module.cpp`、`src/pyvgmstream/api.py` | `vendor/vgmstream/src/libvgmstream_streamfile.h` | `uv run pytest -q tests/test_buffer_api.py tests/test_buffer_real_wem.py` |
| 上游目录布局变更导致构建失败 | `cmake/resolve_vgmstream.cmake` | `vendor/vgmstream/CMakeLists.txt`、`vendor/vgmstream/cmake/vgmstream.cmake`、`vendor/vgmstream/src/CMakeLists.txt` | `uv run pytest -q tests/test_package_layout.py` 及实际构建验证 |
| 上游目标名或 include 路径变更 | `src/native/vorbis/CMakeLists.txt` | 同上 | `uv run pytest -q tests/test_package_layout.py` 及实际构建验证 |
| 调整默认解码策略（循环或采样格式） | `src/native/module.cpp`（`DecodePolicy` / `build_default_decode_policy()` / `apply_decode_policy()`） | `vendor/vgmstream/src/libvgmstream.h` | `uv run pytest -q tests` |
| 上游公开结构字段变化 | `src/native/module.cpp`（`snapshot_format()` / `snapshot_decoder()`） | `vendor/vgmstream/src/libvgmstream.h` | `uv run pytest -q tests` |
| 新增 Python 公开能力 | `src/pyvgmstream/api.py`、`models.py`、`stream.py` | 按需回看 `vendor/vgmstream/src/libvgmstream.h` | 补测后运行 `uv run pytest -q tests` |
| 更新上游修订与文档锚点 | `docs/developer-upstream-binding.md`、`tests/test_package_layout.py` | 对应变更的上游文件 | `uv run pytest -q tests/test_package_layout.py` |

### 5.3 维护 WAV 规则

包版本与规则版本独立管理。仅重构绑定、优化性能或常规升级依赖时，应保持同一规则下的输出逐字节不变。确需调整量化或封装约定时，同步更新 `src/native/module.cpp` 中的 `kWwiseVorbisWavRule`、`src/pyvgmstream/__init__.py` 中的 `WWISE_VORBIS_WAV_RULE`、[API 参考](api.md#41-wav_rule-与可复现输出)与 [WAV 规范](wav-reproduction/README.md)，经独立参考路径确认后再刷新 `tone.wem` 的预期摘要与标识。

安装扩展或 wheel 后执行 `python -I scripts/check_wheel.py`，核对包常量、`tone.wem` 的 `StreamInfo.wav_rule` 与四种完整 WAV 摘要；`tests/test_decode_wav_real_wem.py` 额外验证同为 `.wem` 的 Vorbis 与 PCM 输入的规则区分及批量失败项行为。

### 5.4 重入顺序

1. 阅读本文件的修订映射表与维护入口。
2. 阅读 `tests/test_package_layout.py`，确认仓库当前守门约束。
3. 构建问题看 `cmake/resolve_vgmstream.cmake` 与 `src/native/vorbis/CMakeLists.txt`；解码、元数据与定位问题看 `src/native/module.cpp`。
4. 仅在本地适配层定位到上游行为差异时，再查阅对应的 `vendor/vgmstream` 文件。
