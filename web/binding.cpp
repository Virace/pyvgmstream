#include "decoder.hpp"
#include "writer.hpp"

#include <emscripten/bind.h>
#include <optional>
#include <utility>

namespace {
using emscripten::val;

// 让异常在 C++ 内展开。JS 负责把错误抛给调用方并释放本次会话。
template<class Operation>
val checked(Operation operation) {
    try {
        return operation();
    } catch (const std::exception& error) {
        return val::global("Error").new_(std::string(error.what()));
    }
}

val snapshot(const vgm::FormatSnapshot& f) {
    auto m = val::object();
    m.set("sampleRate", f.sample_rate);
    m.set("sampleFormat", f.sample_format);
    m.set("sampleSize", f.sample_size);
    m.set("channels", f.channels);
    m.set("inputChannels", f.input_channels);
    m.set("channelLayout", f.channel_layout);
    m.set("subsong", f.subsong_index);
    m.set("subsongCount", f.subsong_count);
    m.set("streamSamples", double(f.stream_samples));
    m.set("playSamples", double(f.play_samples));
    m.set("streamBitrate", f.stream_bitrate);
    m.set("loopStart", double(f.loop_start));
    m.set("loopEnd", double(f.loop_end));
    m.set("loopFlag", f.loop_flag);
    m.set("playForever", f.play_forever);
    m.set("codecName", f.codec_name);
    m.set("layoutName", f.layout_name);
    m.set("metaName", f.meta_name);
    m.set("wavRule", f.wav_rule ? val(std::string(f.wav_rule)) : val::null());
    return m;
}

// 填充和文件头只在写回调期间有效。跨 await 或 WASM 扩容前必须取得独立副本。
val copy_bytes(const uint8_t* data, size_t size) {
    if (!size) return val::global("Uint8Array").new_(0);
    return val(emscripten::typed_memory_view(size, data)).call<val>("slice");
}

class Session {
public:
    val open(std::string data, const std::string& hint, int format, bool exporting) {
        return checked([&] {
            decoder_.emplace(vgm::Decoder::from_memory(std::move(data), hint, {0, format, 1}));
            const auto& f = decoder_->format();
            if (exporting)
                writer_.emplace(f.sample_rate, f.channels, f.sample_format, f.sample_size);
            return snapshot(f);
        });
    }

    val read(int frames) {
        return checked([&] {
            decoder_->read_frames(frames, block_);
            if (!writer_) return copy_bytes(block_.data(), block_.size());
            auto writes = val::array();
            int count = 0;
            writer_->append({block_.data(), block_.size(), decoder_->done()},
                            [&](uint64_t offset, const uint8_t* data, size_t size) {
                auto part = val::object();
                part.set("position", double(offset));
                part.set("data", copy_bytes(data, size));
                writes.set(count++, part);
            });
            return writes;
        });
    }

    bool done() const { return writer_ ? writer_->finished() : decoder_->done(); }
    double tell() const { return double(decoder_->tell_samples()); }

    val seek(double position) {
        return checked([&] {
            decoder_->seek_samples(int64_t(position));
            return val::undefined();
        });
    }

    val reset() {
        return checked([&] {
            decoder_->reset();
            return val::undefined();
        });
    }

private:
    std::optional<vgm::Decoder> decoder_;
    std::optional<vgm::WavWriter> writer_;
    std::vector<uint8_t> block_;
};
}  // namespace

EMSCRIPTEN_BINDINGS(vgmstream_lite) {
    emscripten::constant("upstreamCommit", std::string(PYVGMSTREAM_UPSTREAM_SHA));
    emscripten::constant("nativeVersion", std::string(PYVGMSTREAM_NATIVE_VERSION));
    emscripten::constant("wavRule", std::string(vgm::kWwiseVorbisWavRule));
    emscripten::class_<Session>("Session")
        .constructor<>()
        .function("open", &Session::open)
        .function("read", &Session::read)
        .function("done", &Session::done)
        .function("tell", &Session::tell)
        .function("seek", &Session::seek)
        .function("reset", &Session::reset);
}
