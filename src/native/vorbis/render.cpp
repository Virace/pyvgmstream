// 从官方 C API 读取 Wwise Vorbis。仅用于独立复现，不覆盖已有文件。
#include "wav.hpp"
#include <cstdio>
#include <memory>
#include <string>
extern "C" {
#include "libvgmstream.h"
}

static int parse_format(const std::string& text) {
    if (text == "float") return 0;
    if (text == "16") return 16;
    if (text == "24") return 24;
    if (text == "32") return 32;
    throw std::runtime_error("expected 16, 24, 32 or float");
}

static void write_block(FILE* out, const wav::bytes& b) {
    if (std::fwrite(b.data(), 1, b.size(), out) != b.size())
        throw std::runtime_error("write failed");
}

static void render(const char* path, const char* output, int bits) {
    using File = std::unique_ptr<libstreamfile_t, decltype(&libstreamfile_close)>;
    using Stream = std::unique_ptr<libvgmstream_t, decltype(&libvgmstream_free)>;
    File input(libstreamfile_open_from_stdio(path), libstreamfile_close);
    if (!input) throw std::runtime_error("cannot open input");
    libvgmstream_config_t cfg{};
    cfg.ignore_loop = true;
    cfg.force_sfmt = LIBVGMSTREAM_SFMT_FLOAT;
    Stream s(libvgmstream_create(input.get(), 0, &cfg), libvgmstream_free);
    if (!s) throw std::runtime_error("cannot decode input");
    const auto& f = *s->format;
    if ((f.channels != 1 && f.channels != 2) || f.play_samples <= 0 ||
        f.sample_format != LIBVGMSTREAM_SFMT_FLOAT || f.sample_size != 4 ||
        std::strcmp(f.codec_name, "Custom Vorbis") != 0 ||
        std::strcmp(f.meta_name, "Audiokinetic Wwise RIFF header") != 0)
        throw std::runtime_error("expected a Wwise Vorbis WEM");
    const auto h = wav::header(f.sample_rate, f.channels, f.play_samples, bits);
    auto close_file = [](FILE* file) { std::fclose(file); };
    std::unique_ptr<FILE, decltype(close_file)> out(std::fopen(output, "wbx"), close_file);
    if (!out) throw std::runtime_error("cannot create a new output file");
    write_block(out.get(), h);
    const int width = f.channels * (bits ? bits/8 : 4);
    int64_t frames = 0;
    wav::bytes block;
    while (!s->decoder->done) {
        if (libvgmstream_render(s.get()) < 0) throw std::runtime_error("decode failed");
        // done 和最后一块有效采样可能在同一次调用中返回。
        const auto& d = *s->decoder;
        if (d.buf_samples == 0 && d.done) break;
        if (d.buf_samples <= 0 || !d.buf || frames + d.buf_samples > f.play_samples ||
            d.buf_bytes != int64_t(d.buf_samples) * f.channels * 4)
            throw std::runtime_error("invalid block");
        block.resize(size_t(d.buf_samples) * width);
        wav::convert(block.data(), static_cast<const float*>(d.buf),
                     size_t(d.buf_samples) * f.channels, bits);
        write_block(out.get(), block);
        frames += d.buf_samples;
    }
    if (frames != f.play_samples) throw std::runtime_error("incomplete output");
    if ((frames * width) & 1) write_block(out.get(), wav::bytes{0});
    if (std::fclose(out.release()) != 0) throw std::runtime_error("close failed");
}

int main(int argc, char** argv) {
    if (argc != 4) {
        std::fprintf(stderr, "usage: wem-reference INPUT.wem NEW.wav 16|24|32|float\n");
        return 2;
    }
    try {
        wav::FloatEnvironment environment;
        render(argv[1], argv[2], parse_format(argv[3]));
        return 0;
    } catch (const std::exception& e) {
        std::fprintf(stderr, "%s\n", e.what());
        return 1;
    }
}
