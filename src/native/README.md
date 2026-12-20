# 原生解码层

[core/decoder.hpp](core/decoder.hpp) 提供 C++17 的 `vgm::Decoder`。路径与内存输入共用上游公共 API、格式快照、读帧、定位与重置。单双声道 Wwise Vorbis 从 Float32 按 [wav.hpp](vorbis/wav.hpp) 转换，其余输入由上游转换。[core/writer.hpp](core/writer.hpp) 提供分块 WAV 写入和按偏移回填文件头的接口。

Standard 与 Lite 都链接 `pyvgmstream::native`。[module.cpp](module.cpp) 适配 Python 对象和日志，[Web 绑定](../../web/binding.cpp) 适配 JS 会话和异步写入。独立程序的用法见[构建指南](../../docs/building.md#独立构建-native)。改动解码策略或浮点选项后，按 [WAV 规范](../../docs/wav-reproduction/README.md) 复核完整文件。
