#include "decoder.hpp"
#include "../vorbis/wav.hpp"

#include <algorithm>
#include <cstdlib>
#include <cstring>
#include <limits>
#include <new>
#include <stdexcept>
#include <utility>

extern "C" {
#include "libvgmstream.h"
#include "libvgmstream_streamfile.h"
}

namespace vgm {
namespace {

using VgmstreamPtr = std::unique_ptr<libvgmstream_t, decltype(&libvgmstream_free)>;
using StreamfilePtr = std::unique_ptr<libstreamfile_t, decltype(&libstreamfile_close)>;

struct MemoryFile {
    std::string name;
    std::string data;
};

struct MemoryStreamfilePriv {
    std::shared_ptr<MemoryFile> file;
};

struct DecoderSnapshot {
    int buf_samples;
    int buf_bytes;
    bool done;
};

struct DecodePolicy {
    int ignore_loop;
    libvgmstream_sfmt_t force_sample_format;
};

VgmstreamPtr create_context_or_throw() {
    VgmstreamPtr lib(libvgmstream_init(), &libvgmstream_free);
    if (!lib) {
        throw std::runtime_error("failed to initialize libvgmstream");
    }
    return lib;
}

StreamfilePtr open_input_streamfile_or_throw(const std::string& source_path) {
    StreamfilePtr streamfile(libstreamfile_open_from_stdio(source_path.c_str()), &libstreamfile_close);
    if (!streamfile) {
        throw std::invalid_argument("could not open input file");
    }
    return streamfile;
}

int memory_streamfile_read(void* user_data, uint8_t* dst, int64_t offset, int length) {
    auto* priv = static_cast<MemoryStreamfilePriv*>(user_data);
    if (!priv || !priv->file || !dst || offset < 0 || length <= 0) {
        return 0;
    }

    const auto& data = priv->file->data;
    const auto data_size = static_cast<int64_t>(data.size());
    if (offset >= data_size) {
        return 0;
    }

    const auto remaining = static_cast<size_t>(data_size - offset);
    const auto to_copy = std::min(remaining, static_cast<size_t>(length));
    std::memcpy(dst, data.data() + offset, to_copy);
    return static_cast<int>(to_copy);
}

int64_t memory_streamfile_get_size(void* user_data) {
    auto* priv = static_cast<MemoryStreamfilePriv*>(user_data);
    if (!priv || !priv->file) {
        return 0;
    }
    return static_cast<int64_t>(priv->file->data.size());
}

const char* memory_streamfile_get_name(void* user_data) {
    auto* priv = static_cast<MemoryStreamfilePriv*>(user_data);
    if (!priv || !priv->file) {
        return "";
    }
    return priv->file->name.c_str();
}

libstreamfile_t* create_memory_streamfile_base(std::shared_ptr<MemoryFile> file);

libstreamfile_t* memory_streamfile_open(void* user_data, const char* filename) {
    auto* priv = static_cast<MemoryStreamfilePriv*>(user_data);
    if (!priv || !priv->file || !filename) {
        return nullptr;
    }

    if (priv->file->name != filename) {
        return nullptr;
    }

    return create_memory_streamfile_base(priv->file);
}

void memory_streamfile_close(libstreamfile_t* libsf) {
    if (!libsf) {
        return;
    }

    auto* priv = static_cast<MemoryStreamfilePriv*>(libsf->user_data);
    delete priv;
    std::free(libsf);
}

libstreamfile_t* create_memory_streamfile_base(std::shared_ptr<MemoryFile> file) {
    if (!file) {
        return nullptr;
    }

    auto* libsf = static_cast<libstreamfile_t*>(std::calloc(1, sizeof(libstreamfile_t)));
    if (!libsf) {
        return nullptr;
    }

    auto* priv = new (std::nothrow) MemoryStreamfilePriv{std::move(file)};
    if (!priv) {
        std::free(libsf);
        return nullptr;
    }
    libsf->user_data = priv;
    libsf->read = memory_streamfile_read;
    libsf->get_size = memory_streamfile_get_size;
    libsf->get_name = memory_streamfile_get_name;
    libsf->open = memory_streamfile_open;
    libsf->close = memory_streamfile_close;
    return libsf;
}

StreamfilePtr open_input_memory_streamfile_or_throw(
    std::string buffer_data,
    const std::string& filename_hint
) {
    if (filename_hint.empty()) {
        throw std::invalid_argument("filename_hint must not be empty");
    }

    auto file = std::make_shared<MemoryFile>(MemoryFile{filename_hint, std::move(buffer_data)});
    libstreamfile_t* libsf = create_memory_streamfile_base(file);
    if (!libsf) {
        throw std::runtime_error("failed to allocate in-memory streamfile");
    }
    return StreamfilePtr(libsf, &libstreamfile_close);
}

DecodePolicy build_default_decode_policy() {
    // 如果以后要调整默认解码语义，优先改这个本地 policy，
    // 不要直接在打开流程里散写 libvgmstream_config_t 字段。
    return DecodePolicy{
        false,
        static_cast<libvgmstream_sfmt_t>(0),
    };
}

libvgmstream_config_t build_default_decode_config(const DecodePolicy& policy) {
    libvgmstream_config_t cfg = {};
    if (policy.ignore_loop >= 0) {
        cfg.ignore_loop = policy.ignore_loop != 0;
    }
    cfg.force_sfmt = policy.force_sample_format;
    return cfg;
}

struct OutputFormat {
    libvgmstream_sfmt_t type;
    int size;
    bool wwise_vorbis;

    const char* wav_rule() const {
        return wwise_vorbis ? kWwiseVorbisWavRule : nullptr;
    }
};

// 公共 API 允许先打开再设置一次解码策略。这样可按真实编码选择量化路径，
// 无需依赖 WEM 扩展名、读取内部结构或重复打开源文件。
OutputFormat apply_decode_policy(libvgmstream_t* lib, int sample_format, int ignore_loop) {
    if (sample_format < 0 || sample_format > LIBVGMSTREAM_SFMT_FLOAT)
        throw std::invalid_argument("unsupported sample format");
    auto policy = build_default_decode_policy();
    if (ignore_loop >= 0) policy.ignore_loop = ignore_loop;
    const auto& f = *lib->format;
    const bool vorbis = (f.channels == 1 || f.channels == 2)
        && std::strcmp(f.codec_name, "Custom Vorbis") == 0
        && std::strcmp(f.meta_name, "Audiokinetic Wwise RIFF header") == 0;
    const auto requested = static_cast<libvgmstream_sfmt_t>(sample_format);
    policy.force_sample_format = vorbis ? LIBVGMSTREAM_SFMT_FLOAT : requested;
    auto cfg = build_default_decode_config(policy);
    libvgmstream_setup(lib, &cfg);
    if (!vorbis) return {f.sample_format, f.sample_size, false};
    if (f.sample_format != LIBVGMSTREAM_SFMT_FLOAT || f.sample_size != sizeof(float))
        throw std::runtime_error("Wwise Vorbis decoder did not return Float32");
    switch (sample_format) {
        case 0:
        case LIBVGMSTREAM_SFMT_FLOAT: return {LIBVGMSTREAM_SFMT_FLOAT, 4, true};
        case LIBVGMSTREAM_SFMT_PCM16: return {requested, 2, true};
        case LIBVGMSTREAM_SFMT_PCM24: return {requested, 3, true};
        case LIBVGMSTREAM_SFMT_PCM32: return {requested, 4, true};
        default: throw std::invalid_argument("unsupported sample format");
    }
}

OutputFormat open_configured_stream(
    libvgmstream_t* lib, libstreamfile_t* sf, int subsong, int sample_format, int ignore_loop
) {
    wav::FloatEnvironment environment;
    if (libvgmstream_open_stream(lib, sf, subsong) < 0)
        throw std::invalid_argument("not a valid or supported stream");
    return apply_decode_policy(lib, sample_format, ignore_loop);
}

int resolve_subsong_index(int actual, int requested) {
    return actual > 0 ? actual : requested;
}

// 所有绑定从同一份打开后的快照读取实际格式，内部 Float32 不会泄漏为交付位深。
FormatSnapshot snapshot_format(const libvgmstream_t* lib, const OutputFormat& output, int requested) {
    if (!lib || !lib->format) {
        throw std::runtime_error("libvgmstream format is unavailable");
    }

    const auto& format = *lib->format;
    return FormatSnapshot{
        format.sample_rate,
        output.type,
        output.size,
        format.channels,
        format.input_channels,
        format.channel_layout,
        resolve_subsong_index(format.subsong_index, requested),
        format.subsong_count,
        format.stream_samples,
        format.play_samples,
        format.stream_bitrate,
        format.loop_start,
        format.loop_end,
        format.loop_flag,
        format.play_forever,
        std::string(format.codec_name),
        std::string(format.layout_name),
        std::string(format.meta_name),
        output.wav_rule(),
    };
}

DecoderSnapshot snapshot_decoder(const libvgmstream_t* lib) {
    if (!lib || !lib->decoder) {
        throw std::runtime_error("libvgmstream decoder state is unavailable");
    }

    const auto& decoder = *lib->decoder;
    return DecoderSnapshot{
        decoder.buf_samples,
        decoder.buf_bytes,
        decoder.done,
    };
}

}  // namespace

struct Decoder::State {
    VgmstreamPtr lib;
    FormatSnapshot format;
    int64_t sequential_frames = 0;
    std::vector<float> floats;
    std::vector<uint8_t> raw;

    State(StreamfilePtr input, DecodeOptions options)
        : lib(create_context_or_throw()) {
        const auto output = open_configured_stream(lib.get(), input.get(), options.subsong,
                                                  options.sample_format, options.ignore_loop);
        format = snapshot_format(lib.get(), output, options.subsong);
    }

    DecoderSnapshot fill(void* buffer, int frames) {
        if (libvgmstream_fill(lib.get(), buffer, frames) < 0)
            throw std::runtime_error("libvgmstream_fill failed");
        const auto d = snapshot_decoder(lib.get());
        if (d.buf_samples < 0 || d.buf_samples > frames ||
            d.buf_bytes != d.buf_samples * format.channels * lib->format->sample_size)
            throw std::runtime_error("invalid decoded frame count");
        // 末次 fill 可同时交付有效数据和 done。非零定位后不再用全长校验局部读取。
        if (format.wav_rule && sequential_frames >= 0 && !format.play_forever) {
            sequential_frames += d.buf_samples;
            if (sequential_frames > format.play_samples ||
                (d.done && sequential_frames != format.play_samples))
                throw std::runtime_error("unexpected Wwise Vorbis frame count");
        }
        return d;
    }
};

Decoder::Decoder(std::unique_ptr<State> state) : state_(std::move(state)) {}
Decoder::~Decoder() = default;
Decoder::Decoder(Decoder&&) noexcept = default;
Decoder& Decoder::operator=(Decoder&&) noexcept = default;

Decoder Decoder::from_path(const std::string& path, DecodeOptions options) {
    return Decoder(std::make_unique<State>(open_input_streamfile_or_throw(path), options));
}

Decoder Decoder::from_memory(std::string data, const std::string& hint, DecodeOptions options) {
    return Decoder(std::make_unique<State>(
        open_input_memory_streamfile_or_throw(std::move(data), hint), options));
}

Decoder::State& Decoder::state() const {
    if (!state_) throw std::runtime_error("stream handle is closed");
    return *state_;
}

const FormatSnapshot& Decoder::format() const {
    return state().format;
}

void Decoder::read_frames(int frames, const Allocate& allocate) {
    auto& s = state();
    if (frames <= 0) return;
    auto destination = [&](size_t size) {
        auto* output = allocate(size);
        if (!output) throw std::bad_alloc();
        return output;
    };
    const int channels = s.format.channels;
    const int width = s.lib->format->sample_size;
    if (channels <= 0 || width <= 0 ||
        frames > std::numeric_limits<int>::max() / channels / width)
        throw std::invalid_argument("invalid or oversized frame request");
    const size_t count = size_t(frames) * channels;
    wav::FloatEnvironment environment;
    if (s.format.wav_rule) {
        s.floats.resize(count);
        const auto d = s.fill(s.floats.data(), frames);
        if (!d.buf_samples) return;
        const size_t samples = size_t(d.buf_samples) * channels;
        const int bits = s.format.sample_format == LIBVGMSTREAM_SFMT_FLOAT ? 0 : s.format.sample_size * 8;
        wav::convert(destination(samples * s.format.sample_size), s.floats.data(), samples, bits);
    } else {
        s.raw.resize(count * width);
        const auto d = s.fill(s.raw.data(), frames);
        if (d.buf_bytes) std::memcpy(destination(d.buf_bytes), s.raw.data(), d.buf_bytes);
    }
}

void Decoder::read_frames(int frames, std::vector<uint8_t>& block) {
    block.clear();
    read_frames(frames, [&](size_t bytes) {
        block.resize(bytes);
        return block.data();
    });
}

bool Decoder::done() const {
    return snapshot_decoder(state().lib.get()).done;
}

int64_t Decoder::tell_samples() const {
    return libvgmstream_get_play_position(state().lib.get());
}

void Decoder::seek_samples(int64_t position) {
    auto& s = state();
    wav::FloatEnvironment environment;
    libvgmstream_seek(s.lib.get(), position);
    s.sequential_frames = position == 0 ? 0 : -1;
}

void Decoder::reset() {
    auto& s = state();
    wav::FloatEnvironment environment;
    libvgmstream_reset(s.lib.get());
    s.sequential_frames = 0;
}

void Decoder::close() {
    state_.reset();
}

}  // namespace vgm
