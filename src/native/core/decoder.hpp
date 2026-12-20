#pragma once

#include <cstddef>
#include <cstdint>
#include <functional>
#include <memory>
#include <string>
#include <vector>

namespace vgm {

inline constexpr const char* kWwiseVorbisWavRule = "wwise-vorbis-v1";

// 与上游公开的 libvgmstream_sfmt_t 一致。0 表示由解码策略选择。
struct DecodeOptions {
    int subsong = 0;
    int sample_format = 0;
    int ignore_loop = -1;
};

struct FormatSnapshot {
    int sample_rate;
    int sample_format;
    int sample_size;
    int channels;
    int input_channels;
    uint32_t channel_layout;
    int subsong_index;
    int subsong_count;
    int64_t stream_samples;
    int64_t play_samples;
    int stream_bitrate;
    int64_t loop_start;
    int64_t loop_end;
    bool loop_flag;
    bool play_forever;
    std::string codec_name;
    std::string layout_name;
    std::string meta_name;
    const char* wav_rule;
};

// 每个实例持有输入及解码状态。内存输入在打开后不再引用调用方的缓冲。
class Decoder {
public:
    static Decoder from_path(const std::string& path, DecodeOptions options = {});
    static Decoder from_memory(std::string data, const std::string& hint, DecodeOptions options = {});

    ~Decoder();
    Decoder(Decoder&&) noexcept;
    Decoder& operator=(Decoder&&) noexcept;
    const FormatSnapshot& format() const;
    bool done() const;
    int64_t tell_samples() const;
    void seek_samples(int64_t position);
    void reset();
    void close();

    // 末块可能短于请求。分配回调只在有数据时调用一次，长度是实际输出字节数。
    using Allocate = std::function<uint8_t*(size_t)>;
    void read_frames(int count, const Allocate& allocate);
    void read_frames(int count, std::vector<uint8_t>& block);

private:
    struct State;
    explicit Decoder(std::unique_ptr<State> state);
    State& state() const;
    std::unique_ptr<State> state_;
};

}  // namespace vgm
