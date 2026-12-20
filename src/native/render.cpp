// 通过公共层验证两种构建规格。沿用正式导出的默认子流和忽略循环设置。
#include "decoder.hpp"
#include "writer.hpp"

#include <cstdio>
#include <filesystem>
#include <fstream>
#include <iostream>

namespace {
namespace fs = std::filesystem;

int parse_format(const std::string& name) {
    if (name == "auto") return 0;
    if (name == "pcm16") return 1;
    if (name == "pcm24") return 2;
    if (name == "pcm32") return 3;
    if (name == "float") return 4;
    throw std::invalid_argument("expected auto, pcm16, pcm24, pcm32 or float");
}

vgm::Decoder open_input(const fs::path& path, vgm::DecodeOptions options, bool memory) {
    if (!memory) return vgm::Decoder::from_path(path.u8string(), options);
    std::ifstream input(path, std::ios::binary | std::ios::ate);
    input.exceptions(std::ios::failbit | std::ios::badbit);
    std::string bytes(static_cast<size_t>(input.tellg()), '\0');
    input.seekg(0);
    input.read(bytes.data(), bytes.size());
    return vgm::Decoder::from_memory(std::move(bytes), path.filename().u8string(), options);
}

int render(const fs::path& path, const fs::path& output, int format, bool memory) {
    auto decoder = open_input(path, {0, format, true}, memory);
    const auto& f = decoder.format();
#ifdef _WIN32
    auto* file = _wfopen(output.c_str(), L"wbx");
#else
    auto* file = std::fopen(output.c_str(), "wbx");
#endif
    if (!file) throw std::runtime_error("cannot create a new output file");
    const auto close_file = [](FILE* handle) { std::fclose(handle); };
    std::unique_ptr<FILE, decltype(close_file)> target(file, close_file);
    uint64_t position = 0;
    auto write = [&](uint64_t offset, const uint8_t* data, size_t length) {
        // 只需首次跳过文件头、结束时回到 0，兼容 long 仍为 32 位的平台。
        if (position != offset && std::fseek(file, long(offset), SEEK_SET))
            throw std::runtime_error("seek failed");
        if (std::fwrite(data, 1, length, file) != length)
            throw std::runtime_error("write failed");
        position = offset + length;
    };
    const auto frames = vgm::write_wav(decoder, 4096, write);
    if (std::fclose(target.release())) throw std::runtime_error("close failed");
    std::cout << PYVGMSTREAM_UPSTREAM_SHA << " native=" << PYVGMSTREAM_NATIVE_VERSION
              << " frames=" << frames << " channels=" << f.channels << " rate=" << f.sample_rate
              << " format=" << f.sample_format << " layout=" << f.channel_layout
              << " rule=" << (f.wav_rule ? f.wav_rule : "-") << '\n';
    return 0;
}
}  // namespace

#ifdef _WIN32
int wmain(int argc, wchar_t** argv) {
#else
int main(int argc, char** argv) {
#endif
    try {
        if ((argc != 4 && argc != 5) || (argc == 5 && fs::path(argv[4]) != "--memory")) {
            std::cerr << "usage: vgmstream-render INPUT NEW.wav auto|pcm16|pcm24|pcm32|float [--memory]\n";
            return 2;
        }
        return render(argv[1], argv[2], parse_format(fs::path(argv[3]).u8string()), argc == 5);
    } catch (const std::exception& exc) {
        std::cerr << exc.what() << '\n';
        return 1;
    }
}
