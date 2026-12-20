# Third-Party Notices

本文档记录 `pyvgmstream` 使用或引用的第三方组件与许可证文本位置。

`pyvgmstream` 自有包装层代码使用 `BSD-3-Clause`，见根目录 `LICENSE`。

## Components

| 组件 | 用途 | 许可证文本 |
| --- | --- | --- |
| `pybind11` | 原生扩展绑定与构建辅助 | `LICENSES/pybind11.txt` |
| `vgmstream` | 上游音频解码核心（公共 API 来源） | `vendor/vgmstream/COPYING` |
| `libogg 1.3.5` | Xiph Ogg 数据处理，静态链接 | `LICENSES/libogg-1.3.5.txt` |
| `libvorbis 1.3.7` | Xiph Vorbis 解码及 libvorbisfile，静态链接 | `LICENSES/libvorbis-1.3.7.txt` |

源码分发包中的 `vendor/xiph/` 保留 Xiph 发布的源码压缩包及其原始许可。下载地址、SHA-256 和构建参数见[Wwise Vorbis 输出规范](docs/wav-reproduction/README.md)。wheel 在发行元数据的 `licenses/` 下附带上表中的许可文本。
