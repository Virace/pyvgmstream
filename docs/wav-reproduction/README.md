# Wwise Vorbis WAV 规范与无 Python 复现

`wwise-vorbis-v1` 自 `pyvgmstream` 0.2.0 起生效，定义了单声道与立体声 Wwise Vorbis WEM 在同一输入、默认子流、忽略循环与指定输出格式下的完整 WAV 字节。规则在 Windows `x64` 与 Linux `x86_64`（WSL 2）上已完成交叉实测验证；macOS `arm64` 尚未在实机验证逐字节一致性。其他编码与多声道布局不在本规范覆盖范围内。

无 Python 独立复现提供两条路径（均基于官方上游源码构建，不依赖 `pyvgmstream` 或修改上游代码）：

- **仅需 PCM16**：按本文编译官方 `vgmstream-cli` 导出 Float32，再经 FFmpeg 量化一次。只需取走 [CMakeLists.txt](../../src/native/vorbis/CMakeLists.txt)。
- **需要 PCM16、PCM24、PCM32 或 Float32**：一并取走 [render.cpp](../../src/native/vorbis/render.cpp) 与 [wav.hpp](../../src/native/vorbis/wav.hpp)，与上述 CMake 文件同目录放置。参考程序 `wem-reference` 直接调用 `libvgmstream` 公共 C 接口分块输出成品，无需浮点中间文件；其他语言可直接按[输出规则](#输出规则)实现。

系统发行版包或官方预编译二进制无法保证与本文一致的编译期浮点与数学库行为，复现时需按以下构建配置自行编译。

## 构建

准备独立工作目录，将所需本地文件与三份解压后的上游源码目录并列放置（保留各自完整目录结构）。下表校验值针对原始压缩包，请在解压前核对；GitHub 快照解压后将顶层目录改名为 `vgmstream`。

| 解压后的目录名 | 源码 | 校验值 |
| --- | --- | --- |
| `vgmstream` | [vgmstream 快照](https://github.com/vgmstream/vgmstream/archive/cd98dc3337de202a7bf641a3e6e718546f1ecb99.tar.gz) | Git 提交 `cd98dc3337de202a7bf641a3e6e718546f1ecb99` |
| `libogg-1.3.5` | [Xiph libogg](https://downloads.xiph.org/releases/ogg/libogg-1.3.5.tar.xz) | tar.xz SHA-256 `c4d91be36fc8e54deae7575241e03f4211eb102afb3fc0775fbbc1b740016705` |
| `libvorbis-1.3.7` | [Xiph libvorbis](https://downloads.xiph.org/releases/vorbis/libvorbis-1.3.7.tar.xz) | tar.xz SHA-256 `b33cc4934322bcbf6efcbacf49e3ca01aadbea4114ec9589d1b1e9d20f72954b` |

复现 `pyvgmstream` 发布版 [v0.2.0](https://github.com/Virace/pyvgmstream/tree/v0.2.0/src/native/vorbis) 时，使用该标签的三个复现文件与 [vgmstream 5d01f571](https://github.com/vgmstream/vgmstream/archive/5d01f5717c1489101918258fbed97659a390c356.tar.gz)（`5d01f5717c1489101918258fbed97659a390c356`）。两份 Xiph 归档、`wwise-vorbis-v1` 和下文四个完整 WAV 摘要相同。

需要 CMake `>=3.20` 与 C / C++17 工具链。在放置 `CMakeLists.txt` 的干净构建目录中执行（若三份源码位于其他目录，在配置命令末尾追加 `-DSOURCES:PATH=<三份源码共同父目录的绝对路径>`）：

Windows（x64 Native Tools 命令行或 VS DevShell，配备 MSVC、Windows SDK、CMake、Ninja）：

```powershell
cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel
```

Linux（GCC、G++、Make）：

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel
```

### 自建构建系统要求

1. **静态链接指定源码**：编译上述版本的 `libogg`、`libvorbis`、`libvorbisfile` 与官方 `vgmstream` 的 `src` 目标（启用 `VGM_USE_VORBIS`，保留 Wwise 内置码本；需 CLI 时再编译 `cli`）。将四者静态链接进目标程序，避开 Windows 预编译 DLL 与系统 Vorbis 库；若采用动态链接，需确认运行时加载的正是该构建产物。
2. **浮点编译选项**：保留 Release 优化。GCC / Clang 对上述目标使用 `-O2 -fno-fast-math -ffp-contract=off`。MSVC 使用 `/O2`：仅对 **`libvorbis`** 开启 `/fp:strict /D_USE_MATH_DEFINES`，对 `libvgmstream` 与输出转换使用 `/fp:precise` 并禁用 FMA。不要对整个 `vgmstream` 施加 `/fp:strict`（实测 MSVC 会在随附的 `minimp3.h` 静态初始化处报 `C2099`）。
3. **MSVC 下的 `M_PI` 精度**：[libvorbis `os.h`](https://github.com/xiph/vorbis/blob/v1.3.7/lib/os.h#L43-L45) 在未暴露双精度 `M_PI` 时会回退为单精度常量，直接影响 [`mdct.c`](https://github.com/xiph/vorbis/blob/v1.3.7/lib/mdct.c#L51-L73) 三角函数建表。Windows 构建补齐 `/D_USE_MATH_DEFINES` 后，本文样本在两端之间的 68,002 处 Float32 差异降为零。
4. **运行时浮点环境**：保持标准 IEEE 754 环境（就近取偶、保留非正规数），不在更高层开启快速数学或跨模块运算重排。

## 导出与比对

可直接使用本目录的自制双音测试样本 [tone.wem](tone.wem)（复制为工作目录下的 `input.wem`）。`wem-reference` 拒绝覆盖已有文件，仅在退出码为 `0` 时采用输出；Windows 下可执行文件加 `.exe` 后缀。

### 路径一：官方 CLI + FFmpeg（仅 PCM16）

```sh
./build/vgmstream-cli -i -W 4 -o decoded.wav input.wem
ffmpeg -nostdin -v error -n -i decoded.wav -map 0:a:0 -map_metadata -1 -bitexact -af aresample=dither_method=none -c:a pcm_s16le result.wav
```

`-i` 忽略循环，`-W 4` 输出 Float32。不能用 `-W 1` 替代第二步（`-W 1` 走上游乘 32767 后向零截断路径）。本命令已在 Windows FFmpeg 9.1 的 PCM16 路径上核对，未验证其他位深或版本。

### 路径二：直接使用 `libvgmstream`（全格式）

```sh
./build/wem-reference input.wem pcm16.wav 16
./build/wem-reference input.wem pcm24.wav 24
./build/wem-reference input.wem pcm32.wav 32
./build/wem-reference input.wem float.wav float
```

### 与 `pyvgmstream` 对照（可选）

```python
from pyvgmstream import DecodeConfig, SampleFormat, decode_to_wav_file

for fmt in SampleFormat:
    config = DecodeConfig(sample_format=fmt, ignore_loop=True)
    result = decode_to_wav_file("input.wem", f"py-{fmt.name.lower()}.wav", config=config)
    if result.wav_rule != "wwise-vorbis-v1":
        raise ValueError(f"复现需要 wwise-vorbis-v1，实际规则为 {result.wav_rule!r}")
    print(result.output_path, result.wav_rule, result.frame_count)
```

Python 侧通过各接口的 [`wav_rule`](../api.md#41-wav_rule-与可复现输出) 读取生效规则；无 Python 独立实现使用当前锁定的上游版本时，按三个公开字段同时判定：`codec_name == "Custom Vorbis"`、`meta_name == "Audiokinetic Wwise RIFF header"` 且 `channels in (1, 2)`。

### 校验样本与基准摘要

`tone.wem` 为 44,100 Hz 单声道、8,193 帧的双音合成信号（997 Hz + 431 Hz，Vorbis 编码后按 Wwise v34 完整三头包封装），覆盖正负超幅、三个整数位深的舍入中点以及 PCM24 的末尾奇字节对齐。

使用 `Get-FileHash -Algorithm SHA256`（Windows）或 `sha256sum`（Linux）核对输入与输出。`result.wav` 应与 `pcm16.wav` 逐字节一致；官方 CLI 写出的 `decoded.wav` 为 44 字节头，与带 12 字节 `fact` 块的 `float.wav` 应比较 `data` 区内容。

| 文件 | SHA-256 |
| --- | --- |
| `input.wem` | `c94c8656dec2cfbd18a3d3167145fe40f2db4d5a4e414e750241d0b3b058f157` |
| `decoded.wav` | `02dee3be88fc501b683a1a0127be7a5dfe677fef32e8813c3815bdea3c2c730e` |
| `pcm16.wav` | `cfef41dcef78d922a13261d1a083abda92bc99c94e59d57afe89c77535f52a4d` |
| `pcm24.wav` | `a7828ae9cec3dd162c6861518b7d9ad111d53ebcd9c8d2bf58a7aab385f231f6` |
| `pcm32.wav` | `6a4e02a5565604287412ebe2d8cf7821964971187017847852651b42f8605bb0` |
| `float.wav` | `6f8acf2fe1129e1ca8b61f5f20239f5b3a5e2db99d03077cfacd39889135b19a` |

**差异定位顺序**：`decoded.wav` 采样不一致 → 排查源码版本、`/D_USE_MATH_DEFINES`、浮点编译选项与运行环境；浮点一致但整数不同 → 排查缩放因子、舍入方式与饱和边界；仅完整文件不同 → 排查 RIFF 长度、`fact` 块、奇字节补齐与额外元数据。

## 输出规则

**解码**：对同一输入使用默认子流 `0`，忽略循环，不做淡出、混音、归一化、增益或重采样。向上游请求 `LIBVGMSTREAM_SFMT_FLOAT`，保留源采样率、声道数与交错顺序。按实际返回帧数消费每一块（含同时报告 `done` 的尾块），总帧数须等于 `play_samples`；遇到非有限浮点值或不完整帧则报错。

**量化**：Float32 原样保留每个有限采样的 32 位比特（含绝对值大于 1 的峰值）。对整数位深 B（16、24、32），令 S = 2^(B−1)，每个 Float32 样本 x 直接量化一次，不加抖动：

```text
q = min(S - 1, max(-S, roundTiesToEven(x * S)))
```

采用 2 的幂作比例因子可在浮点区间内无额外舍入地缩放，并使负满幅恰好可表示、正满幅在窄化前饱和；就近取偶保证非削波区间绝对误差不超过半个量化单位且无单向偏置（例如 PCM16 的 0.5、1.5、−1.5 量化单位分别得到 0、2、−2；输入 −1 与 +1 分别得到 −32768 与 32767）。向量化、分块大小与多进程并行不得改变最终输出。

**封装**：小端 RIFF/WAVE，依次写入 `fmt `、仅 Float32 需要的 `fact` 与 `data`，不写附加元数据。

- `fmt ` 长 16 字节，整数格式码 `1`，Float32 格式码 `3`；`block_align = channels * sample_size`，`byte_rate = sample_rate * block_align`。
- `fact` 负载为 4 字节无符号总帧数；整数 WAV 头长 44 字节，浮点 WAV 头长 56 字节。
- 有符号整数采用二进制补码写入（PCM24 每采样 3 字节）。仅在整个 `data` 长度为奇数字节时追加 1 个零字节；`data` 长度字段不含补齐字节，RIFF 长度字段为文件总长减 8，超过 32 位上限时报错。

## 规则标识与缓存

`WWISE_VORBIS_WAV_RULE` 表示当前包支持的规则版本，独立于包版本号；每次解码或导出实际采用的规则以 `wav_rule` 返回值（`str | None`）为准。由于 `wav_rule` 不写入 WAV 文件，缓存或导出清单应随同记录：

| 目的 | 需记录与核对的键 |
| --- | --- |
| 原件去重与完整性校验 | 完整输入字节的 SHA-256（上游可能将截断输入当作预加载片段，不能仅凭 `play_samples` 确认原件完整） |
| 复用 v1 导出缓存 | 原件 SHA-256、有效 `subsong`、循环设置（`ignore_loop`）、解析后的实际 `SampleFormat`、本次 `wav_rule` |
| 成品验收 | 完整 WAV 的 SHA-256（含文件头与奇字节补齐） |

例如，同一份带循环点的立体声 WEM 导出 PCM16 时，`wav_rule` 均为 `"wwise-vorbis-v1"`，但默认循环策略输出 6,075,109 帧，而 `ignore_loop=True` 输出 6,835,500 帧，二者不能复用同一缓存项。

历史 0.1.x 产物受平台 Vorbis 库与上游截断量化影响，不应直接补标 `wwise-vorbis-v1`；需复核时按相同输入与参数以 v1 重建并比对完整 WAV 摘要。

## 实测基线

验证环境为同一台 Ryzen 9 3950X 下的 Windows `x64`（MSVC 14.51）与 WSL 2 Ubuntu 24.04 `x86_64`（GCC 13.3）：

- **44.1 kHz 无循环批次**：592 份真实 Wwise Vorbis WEM（458 单声道、134 立体声，共 116,714,943 采样）。两端原生程序与安装的 `pyvgmstream` 0.2.0 wheel 分别导出 592 × 4 份完整 WAV（含 247 份奇字节补齐的 PCM24），2,368 组文件与 `data` 区 SHA-256 全部逐字节一致；PCM16 标量与 SSE2 结果一致，且与 FFmpeg 量化结果全部一致。
- **48 kHz 与含循环批次**：60 份真实 WEM（48 kHz 立体声 49 份、单声道 2 份；44.1 kHz 含循环点单声道 8 份、立体声 1 份）。忽略循环下 240 份完整 WAV 在两端全部逐字节一致。
- **独立路径与边界**：三份覆盖奇数帧单声道、立体声及超幅采样的真实输入在官方 CLI + FFmpeg、`wem-reference` 与独立计算间完全一致；量化函数通过 PCM16 全部 65,536 个整数往返与 65,536 个半整数边界检查。

下表为单线程原生程序处理首批 592 份内存预载入输入的中位数耗时（秒；含打开、解码、分块量化与释放，不含启动、磁盘 I/O 与哈希；预热 1 轮后交错运行 5 轮）：

| PCM16 路径 | Windows | WSL Ubuntu |
| --- | ---: | ---: |
| 旧平台依赖 + 上游量化 | 2.276 | 2.515 |
| 统一源码构建 + 上游量化 | 2.607 | 2.191 |
| 统一源码构建 + 就近取偶（标量） | 2.723 | 2.488 |
| 统一源码构建 + 就近取偶（SSE2） | 2.135 | 2.104 |
