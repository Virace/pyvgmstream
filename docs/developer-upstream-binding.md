# pyvgmstream 上游绑定与维护说明

本文档面向仓库维护者，记录 `pyvgmstream` 的架构分层、vendored 上游修订映射、运行时与构建耦合点、维护入口及后续待接入的 `libvgmstream` 公共接口。源码编译与本地测试命令见 [构建与开发指南](building.md)。

## 1. 分层与边界

### 1.1 一个仓库，两种构建规格

本仓库维护一个 C++17 Native 模块。Standard 与 Lite 在不同构建目录编译，Python 与 Web 分别交付。公共实现版本由 `cmake/native.cmake` 定义，产品版本分别见 `pyproject.toml` 和 `web/package.json`。

| 构建规格 | 编译范围 | 交付物 |
| --- | --- | --- |
| Standard | 直接编译未打补丁的上游，保留当前 Python 构建的格式注册与可用解码能力 | Python 绑定和 `pyvgmstream` wheel，供桌面调用方使用 |
| Lite | 按容器、编码、布局和码本清单，在独立构建目录生成精简源码 | JS/WASM 包 `vgmstream-lite`，供浏览器调用方使用 |

构建规格决定编入哪些能力，绑定决定怎样调用。两种规格共享输入适配、解码策略、浮点约束、量化与分块 WAV 封装。Native Lite 可作为本机验证目标，用于单独检查裁剪影响。Python 默认构建不读取 Lite 配置、生成源码或补丁，不需要 Web 工具链。两条构建路径各用自己的编译参数、缓存和输出目录，产品可以独立发版。

### 1.2 职责分配

- **公共 Native** 使用 `libvgmstream.h` 与 `libvgmstream_streamfile.h`。`core/decoder.cpp` 负责路径与内存输入、策略、格式快照和会话状态。`vorbis/wav.hpp` 负责浮点环境、量化和文件头，`core/writer.hpp` 负责帧边界、RIFF 大小限制、尾块、对齐与回填。
- **Python** 的 `src/native/module.cpp` 适配 pybind11、日志、字节及文件对象。`src/pyvgmstream/` 负责参数、模型、异常、临时文件和原子替换、批处理及播放会话。
- **Web** 的 `web/binding.cpp` 适配内存输入与分块回调。`web/index.js` 负责资源释放、独立试听、Blob 组装和文件句柄异步写入。

运行时仅依赖公开结构字段。对上游内部实现的裁剪限定在 Lite 生成阶段，两个绑定都不访问私有结构。

## 2. 上游修订与直接依赖

### 2.1 vendored 修订与文件映射

当前构建使用以下版本。

- `vendor/vgmstream @ cd98dc3337de202a7bf641a3e6e718546f1ecb99`

- 公共实现 `1.0.0`，Python `0.2.1`，Web `0.1.0`。扩展的 `UPSTREAM_COMMIT`、`NATIVE_VERSION` 和 Web 实例的 `upstreamCommit`、`nativeVersion` 来自本次实际构建。缓存按生效规则和有效参数区分。

`wwise-vorbis-v1` 的量化、封装与校验基线见 [WAV 规范与独立复现](wav-reproduction/README.md)，独立参考程序与 Python 扩展共用同一套 CMake 配方与量化函数。

| 本地文件 | 角色 | 上游文件 | 说明 |
| --- | --- | --- | --- |
| `CMakeLists.txt` | 顶层构建入口 | 无 | 编排 Python 扩展构建，不直接硬编码上游路径 |
| `cmake/resolve_vgmstream.cmake` | 源码与依赖解析 | `vendor/vgmstream/src/CMakeLists.txt` | 定位子模块，校验并解压 `vendor/xiph/` 两份源码包 |
| `src/native/vorbis/CMakeLists.txt` | 原生编译配方 | `vendor/vgmstream/cmake/vgmstream.cmake`、`vendor/vgmstream/src/CMakeLists.txt` | 编译静态 `ogg`/`vorbis`/`vorbisfile` 与 `libvgmstream`，同时支持独立构建 CLI 与参考程序 |
| `src/native/vorbis/wav.hpp` | 量化与复现辅助 | 无 | 各入口共用浮点环境、量化与 WAV 文件头 |
| `src/native/module.cpp` | 原生桥接层 | `vendor/vgmstream/src/libvgmstream.h` | 基于上游公开 API 导出 pybind11 模块 `_native` |
| `src/native/core/decoder.cpp` | 公共解码与 IO | `vendor/vgmstream/src/libvgmstream.h`、`vendor/vgmstream/src/libvgmstream_streamfile.h` | 持有 `stdio` 或内存输入，打开并管理公共句柄 |
| `src/native/core/writer.hpp` | 分块 WAV 写入 | 无 | 按偏移发出采样、补齐字节和最终文件头 |
| `cmake/verify_vgmstream.cmake` | 校验上游身份 | `vendor/vgmstream` 与父仓索引 | 核对锁文件、Git 检出或 sdist 源码摘要 |
| `lite/generate.py` | Lite 源码生成 | `src/vgmstream_init.c`、`src/formats.c`、`src/base/`、`src/meta/wwise.c`、`src/coding/`、`src/vgmstream.c` | 选择入口、描述和分派，核对码本、补丁上下文 |
| `web/binding.cpp` | Web 桥接 | 无 | 通过公共模块投影格式、会话和分块写操作 |

### 2.2 公开头文件与调用函数

`src/native/core/decoder.cpp` 使用下列公开头。`src/native/module.cpp` 仅为版本和日志调用引入第一个头。

- `vendor/vgmstream/src/libvgmstream.h`
- `vendor/vgmstream/src/libvgmstream_streamfile.h`

实际调用的上游公开函数：

- 上下文与版本：`libvgmstream_get_version`、`libvgmstream_init`、`libvgmstream_free`
- 配置与打开：`libvgmstream_setup`、`libvgmstream_open_stream`
- 解码与定位：`libvgmstream_fill`、`libvgmstream_get_play_position`、`libvgmstream_seek`、`libvgmstream_reset`
- 全局日志：`libvgmstream_set_log`
- 流文件 IO：`libstreamfile_open_from_stdio`、`libstreamfile_close`

### 2.3 读取的公开结构字段

公共层通过 `snapshot_format()` 与 `snapshot_decoder()` 集中读取以下公开结构字段：

- `libvgmstream_t`：`format`、`decoder`
- `libvgmstream_format_t`：`sample_rate`、`sample_format`、`sample_size`、`channels`、`input_channels`、`channel_layout`、`subsong_index`、`subsong_count`、`stream_samples`、`play_samples`、`stream_bitrate`、`loop_start`、`loop_end`、`loop_flag`、`play_forever`、`codec_name`、`layout_name`、`meta_name`
- `libvgmstream_decoder_t`：`buf_samples`、`buf_bytes`、`done`

### 2.4 构建与静态依赖

Git 构建依赖 `vendor/vgmstream` 子模块，sdist 内置同版编译所需子集。两者均校验 `vendor/xiph/` 内的 `libogg 1.3.5` 与 `libvorbis 1.3.7` 源码包 SHA-256 后静态链接进扩展。Standard 配方启用 Vorbis，关闭 MPEG、FFmpeg、G7221、G719、ATRAC9、CELT 和 SPEEX 等可选依赖，保留上游的格式注册表。升级依赖版本时需同步核对归档、校验值、许可证文本、浮点编译选项与 `tone.wem` 四种 WAV 摘要。

Git 构建按父仓索引的 gitlink 核对子模块检出和 `vendor/manifest/vgmstream.lock.json`。制作 sdist 时也运行 [CMake 校验](../cmake/verify_vgmstream.cmake)，将同版清单与源码子集一起打包。摘要输入为完整提交号加换行，随后按相对路径排序，每行依次为文件内容的 SHA-256、两个空格、以 `/` 分隔的相对路径和换行。文本换行统一为 LF，再对整个清单计算 SHA-256。解包后直接核对所有上游文件，无需 Git。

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

文件导出由 `_paths.py` 先排除原地覆盖。`_wav.py` 将输出文件对象和输入流交给 `_native.write_wav`，默认每次 4,096 帧。公共 `vgm::WavWriter` 按实际 PCM 字节数回填 RIFF/WAVE 和浮点 `fact` 块，整个 `data` 为奇数字节时在末尾补一个零字节。关闭输入与同目录临时文件后，Python 原子替换目标。Web 的 `saveWav` 逐块等待文件写入完成，`decodeWav` 在内存组装 Blob。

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

### 同步上游

在具备 Git、CMake、uv 和本机编译器的仓库根目录执行。省略操作时等同于 `--check`。只有显式指定 `--fetch` 才从官方仓库取对象，已在本机的完整提交号可直接比较或验证。

```bash
uv run --no-sync python scripts/update_upstream.py --check
git ls-remote --symref https://github.com/vgmstream/vgmstream HEAD
uv run --no-sync python scripts/update_upstream.py --compare <完整SHA> --fetch
uv run --no-sync python scripts/update_upstream.py --verify <完整SHA>
uv run --no-sync python scripts/update_upstream.py --adopt <完整SHA> --candidate <验证目录>
```

`--verify` 在 `.temp/native-profiles/` 的新目录用当前包装层与指定提交构造候选源码，独立构建、安装 wheel 并运行 `scripts/check_wheel.py`。检查候选的公共接口、Wwise 分派、码本、许可证、实际 WAV 和 Lite 对照后才执行 `--adopt`。采用时核对验证记录与当前基线，切换子模块的分离 HEAD，更新锁文件并只暂存 gitlink。复核 `git diff --cached -- vendor/vgmstream` 和其余未暂存修改，更新修订引用，再从正式入口重建 wheel 与 sdist。回退时对原完整 SHA 从当前基线重新验证和采用，同步恢复其版本说明。

### 5.1 本地入口

1. **构建接入层**：`cmake/resolve_vgmstream.cmake`（源码路径与 SHA-256 校验）与 `src/native/vorbis/CMakeLists.txt`（编译目标、浮点选项与独立程序）。
2. **公共层与绑定** 见 `src/native/core/`、`src/native/module.cpp` 和 `web/binding.cpp`。
3. **Python 壳层**：`src/pyvgmstream/api.py`、`stream.py`、`models.py`、`_wav.py`、`transcode.py`。
4. **Lite 清单与裁剪** 见 `lite/sources.txt`、`lite/profile.json` 和 `lite/generate.py`。
5. **结构守门测试**：`tests/test_package_layout.py`（校验仓库布局、上游修订锚点与分层约束）。

### 5.2 常见变更场景

| 场景 | 先看哪个本地文件 | 再看哪个上游文件 | 验证方式 |
| --- | --- | --- | --- |
| 同一输入与参数下 WAV 摘要变化 | `src/native/vorbis/wav.hpp`、`src/native/core/writer.hpp`、`src/native/core/decoder.cpp` | `vendor/vgmstream/src/base/api_decode_play.c`、锁定版 Xiph 源码 | 按 [WAV 规范](wav-reproduction/README.md) 依次比对浮点采样、量化与文件头，再核对 `wav_rule` |
| 调整日志桥接 | `src/native/module.cpp`、`src/pyvgmstream/log.py` | `vendor/vgmstream/src/libvgmstream.h` | `uv run pytest -q tests/test_log_api.py` |
| 调整内存输入适配或 `*_buffer` API | `src/native/core/decoder.cpp`、`src/pyvgmstream/api.py` | `vendor/vgmstream/src/libvgmstream_streamfile.h` | `uv run pytest -q tests/test_buffer_api.py tests/test_buffer_real_wem.py` |
| 上游目录布局变更导致构建失败 | `cmake/resolve_vgmstream.cmake` | `vendor/vgmstream/CMakeLists.txt`、`vendor/vgmstream/cmake/vgmstream.cmake`、`vendor/vgmstream/src/CMakeLists.txt` | `uv run pytest -q tests/test_package_layout.py` 及实际构建验证 |
| 上游目标名或 include 路径变更 | `src/native/vorbis/CMakeLists.txt` | 同上 | `uv run pytest -q tests/test_package_layout.py` 及实际构建验证 |
| 调整默认解码策略（循环或采样格式） | `src/native/core/decoder.cpp`（`DecodePolicy` / `build_default_decode_policy()` / `apply_decode_policy()`） | `vendor/vgmstream/src/libvgmstream.h` | `uv run pytest -q tests` |
| 上游公开结构字段变化 | `src/native/core/decoder.cpp`（`snapshot_format()` / `snapshot_decoder()`） | `vendor/vgmstream/src/libvgmstream.h` | `uv run pytest -q tests` |
| 新增 Python 公开能力 | `src/pyvgmstream/api.py`、`models.py`、`stream.py` | 按需回看 `vendor/vgmstream/src/libvgmstream.h` | 补测后运行 `uv run pytest -q tests` |
| 更新上游修订与文档锚点 | `docs/developer-upstream-binding.md`、`tests/test_package_layout.py` | 对应变更的上游文件 | `uv run pytest -q tests/test_package_layout.py` |

### 5.3 维护 WAV 规则

包版本与规则版本独立管理。仅重构绑定、优化性能或常规升级依赖时，应保持同一规则下的输出逐字节不变。确需调整量化或封装约定时，同步更新 `src/native/core/decoder.hpp` 中的 `kWwiseVorbisWavRule`、`src/pyvgmstream/__init__.py` 中的 `WWISE_VORBIS_WAV_RULE`、[API 参考](api.md#41-wav_rule-与可复现输出)与 [WAV 规范](wav-reproduction/README.md)，经独立参考路径确认后再刷新 `tone.wem` 的预期摘要与标识。

安装扩展或 wheel 后执行 `python -I scripts/check_wheel.py`，核对扩展内嵌的上游 SHA、包常量、`tone.wem` 的 `StreamInfo.wav_rule` 与四种完整 WAV 摘要；`tests/test_decode_wav_real_wem.py` 额外验证同为 `.wem` 的 Vorbis 与 PCM 输入的规则区分及批量失败项行为。

### 5.4 Lite 裁剪与升级约束

两种规格使用同一份上游修订和 Xiph 归档。上游目录保持只读，Lite 的生成文件不回写子模块，也不进入 Python 源码包。按以下顺序选择裁剪方式。

1. 先用构建选项和编译单元清单排除无关依赖。按名称从上游注册表选取入口，保留相对顺序。`lite/sources.txt` 和 `lite/profile.json` 覆盖 Wwise Vorbis、Wwise PCM16 和普通 Ogg Vorbis。生成器只展开已识别的条件宏，用 Tree-sitter C 解析函数与数组。版本选择中的五种 Wwise setup 和内置 standard、aoTuV 603 码本表均需与清单对应。
2. 对仍引用无关实现的分派，按函数、分派表达式和分支结构选取。保留连续标签、共享分支、错误路径和公共收尾逻辑。禁止按固定行号删除代码。保留 Wwise 码本及规则识别需要的 `codec_name`、`meta_name`。
3. 必须改动源码时，只在 Lite 构建副本中应用带上下文的小补丁。逐项记录用途与撤销条件。目标缺失、匹配不唯一、分派语义不明或补丁失配时，停止 Lite 构建并报告位置。Standard 必须仍能独立构建。

`lite/generate.py` 对以下三处做特殊处理。循环定位仅接受两种已核对的分派位置，旧版 `decode_do_loop` 或新版 `seek_layout`。

- `_reject_xma` 在 Wwise 主分派之前把两处 XMA 头解析引导到原有失败路径。上游把解析移入可排除的 XMA 分支后可撤销。
- `_open_stream` 为平坦与交错布局排除分块初始化和 EA-MT 刷新。上游能关闭这两处调用后可撤销。
- `_indexed_seek` 在 `seek_force_render` 丢弃采样前调用 [indexed_seek.h](../lite/indexed_seek.h)。仅平坦布局、无循环和起始裁剪、带预滚定位表的 Wwise Vorbis 使用绝对帧号调用上游 `decode_seek`。无可用表项时保留顺序解码，包含首个表项之前的窗口。上游默认支持等价跳播后，用[性能对比](building.md#发版前性能对比)和真实 WEM 的顺序解码窗口核对耗时与落点，再撤销该补丁。

上游升级时先对照新旧 Standard，再用同一修订比较 Standard 与 Native Lite、Native Lite 与 WASM。前者若有变化，查明原因并按第 5.3 节判断是否需要新规则。后两组在共同支持范围内须逐字节一致，不得用升级规则掩盖裁剪或平台差异。

浏览器正式导出以目标 V4 实际交付的完整 WAV 为准。固定原件字节、文件类型提示、有效子流、循环策略和实际输出格式，核对文件头、全部采样、末帧与补齐。未命中 `wwise-vorbis-v1` 的输入单独对照。试听允许使用其他路径，保存时重新从用户提供的本地原件读取，不能交付试听副本。

### 5.5 重入顺序

1. 阅读本文件的修订映射表与维护入口。
2. 阅读 `tests/test_package_layout.py`，确认仓库当前守门约束。
3. 构建问题看 `cmake/resolve_vgmstream.cmake` 与 `src/native/vorbis/CMakeLists.txt`；解码、元数据与定位问题看 `src/native/core/decoder.cpp`。
4. 仅在本地适配层定位到上游行为差异时，再查阅对应的 `vendor/vgmstream` 文件。
