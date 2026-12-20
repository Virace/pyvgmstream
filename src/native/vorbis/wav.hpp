#pragma once

#include <cfenv>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <limits>
#include <stdexcept>
#include <vector>
#if defined(__x86_64__) || defined(_M_X64)
#include <emmintrin.h>
#endif

// 扩展和独立程序共用的 Wwise Vorbis 量化规则，仅支持小端 IEEE binary32。
namespace wav {
using bytes = std::vector<uint8_t>;
static_assert(sizeof(float) == 4 && std::numeric_limits<float>::is_iec559);

// Python 宿主或其他原生库可能改变调用线程的舍入方式和非正规数处理。
// 每次进入解码器时使用默认环境，异常退出也要还原宿主状态。
class FloatEnvironment {
public:
    FloatEnvironment() {
        if (std::fegetenv(&saved_) || std::fesetenv(FE_DFL_ENV))
            throw std::runtime_error("cannot initialize floating-point environment");
#if defined(__x86_64__) || defined(_M_X64)
        _mm_setcsr(0x1f80);  // 就近取偶，保留非正规数，屏蔽浮点异常。
#endif
    }
    ~FloatEnvironment() {
        std::fesetenv(&saved_);
#if defined(__x86_64__) || defined(_M_X64)
        _mm_setcsr(mxcsr_);
#endif
    }
    FloatEnvironment(const FloatEnvironment&) = delete;
    FloatEnvironment& operator=(const FloatEnvironment&) = delete;
private:
    std::fenv_t saved_;
#if defined(__x86_64__) || defined(_M_X64)
    unsigned mxcsr_ = _mm_getcsr();
#endif
};

inline void put16(uint8_t* p, uint16_t x) {
    p[0] = uint8_t(x);
    p[1] = uint8_t(x >> 8);
}

inline void put32(uint8_t* p, uint32_t x) {
    put16(p, uint16_t(x));
    put16(p + 2, uint16_t(x >> 16));
}

// 缩放是 2 的整次幂。先判断上下界，避免在正满幅处转换为 int32_t 时溢出。
template<int Bits>
inline int32_t quantize(float x) {
    constexpr int64_t scale = int64_t{1} << (Bits - 1);
    if (x >= 1.0f) return int32_t(scale - 1);
    if (x <= -1.0f) return int32_t(-scale);
    const auto q = std::lrintf(x * float(scale));
    return q >= scale ? int32_t(scale - 1) : int32_t(q);
}

#if defined(__x86_64__) || defined(_M_X64)
// SSE2 一次处理八个采样。先限制到 ±1，避免超幅转换溢出，再用饱和打包处理 +32768。
inline void pcm16(uint8_t* dst, const float* src, size_t n) {
    const auto low = _mm_set1_ps(-1.0f);
    const auto high = _mm_set1_ps(1.0f);
    const auto scale = _mm_set1_ps(32768.0f);
    const auto mask = _mm_set1_epi32(0x7fffffff);
    const auto infinity = _mm_set1_epi32(0x7f800000);
    auto valid = _mm_set1_epi32(-1);
    auto four = [&](const float* p) {
        const auto x = _mm_loadu_ps(p);
        const auto mag = _mm_and_si128(mask, _mm_castps_si128(x));
        valid = _mm_and_si128(valid, _mm_cmpgt_epi32(infinity, mag));
        const auto limited = _mm_max_ps(low, _mm_min_ps(x, high));
        return _mm_cvtps_epi32(_mm_mul_ps(scale, limited));
    };
    size_t i = 0;
    for (; i + 8 <= n; i += 8) {
        const auto a = four(src + i);
        const auto b = four(src + i + 4);
        _mm_storeu_si128(reinterpret_cast<__m128i*>(dst + 2*i), _mm_packs_epi32(a, b));
    }
    if (_mm_movemask_epi8(valid) != 0xffff) throw std::runtime_error("non-finite sample");
    for (; i < n; ++i) {
        if (!std::isfinite(src[i])) throw std::runtime_error("non-finite sample");
        put16(dst + 2*i, uint16_t(quantize<16>(src[i])));
    }
}
#endif

inline void convert(uint8_t* dst, const float* src, size_t n, int bits) {
#if defined(__x86_64__) || defined(_M_X64)
    if (bits == 16) return pcm16(dst, src, n);
#endif
    for (size_t i = 0; i < n; ++i)
        if (!std::isfinite(src[i])) throw std::runtime_error("non-finite sample");
    switch (bits) {
    case 0:
        std::memcpy(dst, src, n * 4);
        break;
    case 16:
        for (size_t i = 0; i < n; ++i)
            put16(dst + i*2, uint16_t(quantize<16>(src[i])));
        break;
    case 24:
        for (size_t i = 0; i < n; ++i) {
            uint32_t q = uint32_t(quantize<24>(src[i]));
            put16(dst + i*3, uint16_t(q));
            dst[i*3 + 2] = uint8_t(q >> 16);
        }
        break;
    case 32:
        for (size_t i = 0; i < n; ++i)
            put32(dst + i*4, uint32_t(quantize<32>(src[i])));
        break;
    default:
        throw std::runtime_error("unsupported format");
    }
}

inline bytes header(int rate, int channels, int64_t frames, int bits) {
    if (rate <= 0 || channels <= 0 || channels > UINT16_MAX / 4 || frames < 0 ||
        (bits && bits != 16 && bits != 24 && bits != 32))
        throw std::runtime_error("invalid format");
    const int width = channels * (bits ? bits/8 : 4);
    if (frames > UINT32_MAX / width || uint64_t(rate) * width > UINT32_MAX)
        throw std::overflow_error("WAV exceeds RIFF size limit");
    const uint32_t size = uint32_t(frames * width);
    bytes h(bits ? 44 : 56);
    const uint64_t total = uint64_t(size) + (size & 1) + h.size() - 8;
    if (total > UINT32_MAX) throw std::overflow_error("WAV exceeds RIFF size limit");
    std::memcpy(h.data(), "RIFF....WAVEfmt ", 16);
    put32(&h[4], uint32_t(total));
    put32(&h[16], 16);
    put16(&h[20], bits ? 1 : 3);
    put16(&h[22], uint16_t(channels));
    put32(&h[24], uint32_t(rate));
    put32(&h[28], uint32_t(rate) * width);
    put16(&h[32], uint16_t(width));
    put16(&h[34], uint16_t(bits ? bits : 32));
    if (!bits) {
        std::memcpy(&h[36], "fact", 4);
        put32(&h[40], 4);
        put32(&h[44], uint32_t(frames));
    }
    std::memcpy(h.data() + h.size() - 8, "data", 4);
    put32(h.data() + h.size() - 4, size);
    return h;
}
}
