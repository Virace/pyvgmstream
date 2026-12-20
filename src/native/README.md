# 原生解码层

`module.cpp` 经由 `libvgmstream.h` 与 `libvgmstream_streamfile.h` 打开文件和内存输入。上游负责识别、解码和循环。绑定负责数据生命周期、格式投影和 Python 接口。

单声道和立体声 Wwise Vorbis 取 Float32，再用 [wav.hpp](vorbis/wav.hpp) 转换到调用方请求的格式。其他输入交由上游转换。`OutputFormat::wav_rule()` 与实际转换共用打开时的判定，返回规则标识或空指针，后者在 Python 中为 `None`。

扩展和无 Python 的独立程序使用[同一份构建配置](vorbis/CMakeLists.txt)。变更上游版本、浮点选项或格式识别字段后，按 [WAV 规范](../../docs/wav-reproduction/README.md) 校验数据和完整文件摘要。规则版本的维护与验证见[上游绑定说明](../../docs/developer-upstream-binding.md#53-维护-wav-规则)。
