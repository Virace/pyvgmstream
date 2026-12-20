# Third-Party Notices

`pyvgmstream` 与 `vgmstream-lite` 共用解码器。以下列出两种分发物的依赖和随附许可。

本仓库的自有代码使用 `BSD-3-Clause`，见根目录 `LICENSE`。

## Components

| 组件 | 用途 | 许可证文本 |
| --- | --- | --- |
| `pybind11` | Python 原生扩展绑定与构建辅助 | `LICENSES/pybind11.txt` |
| `vgmstream` | 解码核心与公共 API，作者包括 Adam Gashlin、bnnm、EdnessP 等 | 源码和 Python 包中的 `vendor/vgmstream/COPYING`，Web 包中的 `LICENSES/COPYING` |
| `libogg 1.3.5` | Xiph Ogg 数据处理，静态链接 | `LICENSES/libogg-1.3.5.txt` |
| `libvorbis 1.3.7` | Xiph Vorbis 解码及 libvorbisfile，静态链接 | `LICENSES/libvorbis-1.3.7.txt` |
| Emscripten | Web 模块加载及绑定支持 | `LICENSES/Emscripten.txt` |
| musl | WASM C 运行库 | `LICENSES/musl.txt` |
| LLVM 运行库 | WASM C++、异常处理和编译器支持 | `LICENSES/` 中的 `libcxx.txt`、`libcxxabi.txt`、`libunwind.txt`、`compiler-rt.txt` 和 `llvm-libc.txt` |

Python sdist 在 `vendor/xiph/` 保留两份 Xiph 原始归档。wheel 将本项目、pybind11、vgmstream 和 Xiph 的许可放入发行元数据的 `licenses/` 目录，另附上游的外部组件声明。Web 包在根目录提供 `LICENSE`，在 `LICENSES/` 附解码依赖和 WASM 运行库的许可。Lite 生成阶段使用的 Tree-sitter 和 C 语法包仅为构建依赖。
