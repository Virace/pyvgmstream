#pragma once

#include "decoder.hpp"
#include "../vorbis/wav.hpp"

namespace vgm {

// 数据只借用到下一次读取。分块写入器只在结束时重写文件头，支持内存、磁盘与浏览器。
struct PcmBlock {
    const uint8_t* data;
    size_t size;
    bool done;
};

// 同步写盘和浏览器异步保存均逐块推进。最后一块可同时含采样、填充和回写的头。
class WavWriter {
public:
    WavWriter(int rate, int channels, int sample_format, int sample_size)
        : rate_(rate), channels_(channels) {
        constexpr int sizes[] = {0, 2, 3, 4, 4};
        if (sample_format < 1 || sample_format > 4 || sizes[sample_format] != sample_size)
            throw std::invalid_argument("invalid WAV sample format or width");
        bits_ = sample_format == 4 ? 0 : sample_size * 8;
        header_size_ = header(0).size();
        width_ = size_t(channels) * sample_size;
    }

    template<class Write>
    void append(PcmBlock block, Write&& write) {
        if (finished_) throw std::logic_error("WAV is already complete");
        if (!block.size && !block.done)
            throw std::runtime_error("decoder returned no frames before EOF");
        if ((block.size && !block.data) || block.size % width_)
            throw std::invalid_argument("incomplete PCM frame");
        if (block.size > UINT32_MAX - size_)
            throw std::overflow_error("WAV exceeds RIFF size limit");
        const uint64_t next = size_ + block.size;
        if (next + (next & 1) + header_size_ - 8 > UINT32_MAX)
            throw std::overflow_error("WAV exceeds RIFF size limit");
        if (block.size) write(header_size_ + size_, block.data, block.size);
        size_ = next;
        if (!block.done) return;

        if (size_ & 1) {
            const uint8_t padding = 0;
            write(header_size_ + size_, &padding, 1);
        }
        const auto final_header = header(frames());
        write(0, final_header.data(), final_header.size());
        finished_ = true;
    }

    wav::bytes header(int64_t count) const { return wav::header(rate_, channels_, count, bits_); }
    int64_t frames() const { return int64_t(size_ / width_); }
    bool finished() const { return finished_; }

private:
    int rate_, channels_, bits_;
    size_t header_size_, width_;
    uint64_t size_ = 0;
    bool finished_ = false;
};

template<class Read, class Write>
int64_t write_wav(int rate, int channels, int sample_format, int sample_size,
                  Read read, Write write) {
    WavWriter writer(rate, channels, sample_format, sample_size);
    while (!writer.finished()) writer.append(read(), write);
    return writer.frames();
}

template<class Write>
int64_t write_wav(Decoder& decoder, int chunk_frames, Write write) {
    if (chunk_frames <= 0) throw std::invalid_argument("chunk_frames must be positive");
    const auto& format = decoder.format();
    wav::bytes buffer;
    auto read = [&]() {
        decoder.read_frames(chunk_frames, buffer);
        return PcmBlock{buffer.data(), buffer.size(), decoder.done()};
    };
    return write_wav(format.sample_rate, format.channels, format.sample_format, format.sample_size,
                     read, write);
}

}  // namespace vgm
