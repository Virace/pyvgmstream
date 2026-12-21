#include <pybind11/pybind11.h>
#include "core/decoder.hpp"
#include "core/writer.hpp"

#include <mutex>

extern "C" {
#include "libvgmstream.h"
}

namespace py = pybind11;

namespace {

constexpr const char* kBackendName = "pyvgmstream-libvgmstream";

std::mutex g_log_callback_mutex;
PyObject* g_python_log_callback = nullptr;

void clear_python_log_callback_unlocked() {
    Py_XDECREF(g_python_log_callback);
    g_python_log_callback = nullptr;
}

libvgmstream_loglevel_t coerce_log_level(int level) {
    switch (level) {
        case LIBVGMSTREAM_LOG_LEVEL_ALL:
            return LIBVGMSTREAM_LOG_LEVEL_ALL;
        case LIBVGMSTREAM_LOG_LEVEL_DEBUG:
            return LIBVGMSTREAM_LOG_LEVEL_DEBUG;
        case LIBVGMSTREAM_LOG_LEVEL_INFO:
            return LIBVGMSTREAM_LOG_LEVEL_INFO;
        case LIBVGMSTREAM_LOG_LEVEL_NONE:
            return LIBVGMSTREAM_LOG_LEVEL_NONE;
        default:
            throw py::value_error("unsupported libvgmstream log level");
    }
}

void python_log_callback_bridge(int level, const char* str) {
    py::gil_scoped_acquire gil;

    PyObject* callback = nullptr;
    {
        std::scoped_lock lock(g_log_callback_mutex);
        callback = g_python_log_callback;
        Py_XINCREF(callback);
    }
    if (!callback) {
        return;
    }

    PyObject* result = PyObject_CallFunction(callback, "is", level, str ? str : "");
    if (!result) {
        PyErr_WriteUnraisable(callback);
    }
    else {
        Py_DECREF(result);
    }
    Py_DECREF(callback);
}

void set_log_callback(int level, py::object callback) {
    const auto log_level = coerce_log_level(level);

    if (!callback.is_none() && !PyCallable_Check(callback.ptr())) {
        throw py::type_error("callback must be callable or None");
    }

    std::scoped_lock lock(g_log_callback_mutex);
    clear_python_log_callback_unlocked();

    if (log_level == LIBVGMSTREAM_LOG_LEVEL_NONE) {
        libvgmstream_set_log(log_level, nullptr);
        return;
    }

    if (callback.is_none()) {
        libvgmstream_set_log(log_level, nullptr);
        return;
    }

    Py_INCREF(callback.ptr());
    g_python_log_callback = callback.ptr();
    libvgmstream_set_log(log_level, &python_log_callback_bridge);
}

void disable_log_callback() {
    std::scoped_lock lock(g_log_callback_mutex);
    clear_python_log_callback_unlocked();
    libvgmstream_set_log(LIBVGMSTREAM_LOG_LEVEL_NONE, nullptr);
}

void emit_test_log_for_tests(int level, const std::string& message) {
    python_log_callback_bridge(level, message.c_str());
}

py::dict make_probe_result(const std::string& source_path, const vgm::FormatSnapshot& format) {
    py::dict result;
    result["source_path"] = source_path;
    result["subsong"] = format.subsong_index;
    result["backend_name"] = kBackendName;
    result["sample_rate"] = format.sample_rate;
    result["sample_format"] = format.sample_format;
    result["sample_size"] = format.sample_size;
    result["wav_rule"] = format.wav_rule;
    result["channels"] = format.channels;
    result["input_channels"] = format.input_channels;
    result["channel_layout"] = format.channel_layout;
    result["subsong_count"] = format.subsong_count;
    result["stream_samples"] = format.stream_samples;
    result["play_samples"] = format.play_samples;
    result["duration_seconds"] = format.sample_rate > 0
        ? static_cast<double>(format.play_samples) / static_cast<double>(format.sample_rate)
        : 0.0;
    result["stream_bitrate"] = format.stream_bitrate;
    result["loop_start"] = format.loop_start;
    result["loop_end"] = format.loop_end;
    result["loop_flag"] = format.loop_flag;
    result["play_forever"] = format.play_forever;
    result["codec_name"] = format.codec_name;
    result["layout_name"] = format.layout_name;
    result["meta_name"] = format.meta_name;
    return result;
}

const char* backend_name() {
    return kBackendName;
}

struct NativeStreamHandle {
    vgm::Decoder decoder;
    NativeStreamHandle(const std::string& path, int subsong, int format, int ignore_loop)
        : decoder(vgm::Decoder::from_path(path, {subsong, format, ignore_loop})) {}
};

struct NativeBufferStreamHandle {
    vgm::Decoder decoder;
    NativeBufferStreamHandle(py::bytes data, const std::string& hint, int subsong, int format, int ignore_loop)
        : decoder(vgm::Decoder::from_memory(static_cast<std::string>(data), hint,
                                           {subsong, format, ignore_loop})) {}
};

unsigned int vgmstream_version() {
    return libvgmstream_get_version();
}

py::dict probe(const std::string& path, int subsong, int sample_format, int ignore_loop) {
    const auto stream = vgm::Decoder::from_path(path, {subsong, sample_format, ignore_loop});
    return make_probe_result(path, stream.format());
}

py::dict probe_buffer(py::bytes data, const std::string& hint, int subsong, int sample_format, int ignore_loop) {
    const auto stream = vgm::Decoder::from_memory(static_cast<std::string>(data), hint,
                                                 {subsong, sample_format, ignore_loop});
    return make_probe_result(hint, stream.format());
}

// 文件对象与流仍由 Python 掌管。保持块级读写，连同尾块一起交给公共写入器计数。
int64_t write_wav(py::object output, py::object stream, int chunk_frames) {
    if (chunk_frames <= 0) throw py::value_error("chunk_frames must be positive");
    py::bytes block;
    auto read = [&]() {
        if (stream.attr("done").cast<bool>()) return vgm::PcmBlock{nullptr, 0, true};
        block = stream.attr("read_frames")(chunk_frames).cast<py::bytes>();
        return vgm::PcmBlock{reinterpret_cast<const uint8_t*>(PyBytes_AS_STRING(block.ptr())),
                             size_t(PyBytes_GET_SIZE(block.ptr())), stream.attr("done").cast<bool>()};
    };
    uint64_t position = 0;
    auto write = [&](uint64_t offset, const uint8_t* data, size_t length) {
        if (position != offset) output.attr("seek")(offset);
        const auto* ptr = reinterpret_cast<const char*>(data);
        const auto bytes = ptr == PyBytes_AS_STRING(block.ptr()) ? block : py::bytes(ptr, length);
        if (output.attr("write")(bytes).cast<size_t>() != length)
            throw std::runtime_error("short WAV write");
        position = offset + length;
    };
    auto frames = vgm::write_wav(stream.attr("sample_rate").cast<int>(), stream.attr("channels").cast<int>(),
                                 stream.attr("sample_format").cast<int>(), stream.attr("sample_size").cast<int>(),
                                 read, write);
    output.attr("seek")(0, 2);
    return frames;
}

int64_t write_wav_sequential(py::function write, py::object stream, py::bytes block, int chunk_frames) {
    if (chunk_frames <= 0) throw py::value_error("chunk_frames must be positive");
    const int channels = stream.attr("channels").cast<int>();
    const int size = stream.attr("sample_size").cast<int>();
    vgm::WavWriter writer(stream.attr("sample_rate").cast<int>(), channels,
                          stream.attr("sample_format").cast<int>(), size);
    const auto expected = stream.attr("play_samples").cast<int64_t>();
    const auto header = writer.header(expected);
    const size_t width = size_t(channels) * size;
    const size_t first = PyBytes_GET_SIZE(block.ptr());
    // 上游可能预读，tell_samples() 不能用于核对已交付帧数。
    if (first % width || first / width > uint64_t(expected))
        throw py::value_error("invalid first_block frame count");

    write(py::bytes(reinterpret_cast<const char*>(header.data()), header.size()));
    auto emit = [&](uint64_t offset, const uint8_t* data, size_t length) {
        if (!offset) return;  // 已按声明帧数写头，尾部只交付对齐字节。
        const auto* ptr = reinterpret_cast<const char*>(data);
        write(ptr == PyBytes_AS_STRING(block.ptr()) ? block : py::bytes(ptr, length));
    };
    if (!first) block = stream.attr("read_frames")(chunk_frames).cast<py::bytes>();
    for (;;) {
        const size_t length = PyBytes_GET_SIZE(block.ptr());
        if (length / width > uint64_t(expected - writer.frames()))
            throw std::runtime_error("decoded more frames than play_samples");
        // 即使首块已含全部帧，也要读到空块并确认 EOF，才能完成封装。
        if (!length && (!stream.attr("done").cast<bool>() || writer.frames() != expected))
            throw std::runtime_error("incomplete WAV stream");
        writer.append({reinterpret_cast<const uint8_t*>(PyBytes_AS_STRING(block.ptr())),
                       length, !length}, emit);
        if (!length) return writer.frames();
        block = stream.attr("read_frames")(chunk_frames).cast<py::bytes>();
    }
}

template <typename T>
void bind_stream_handle_common(py::class_<T>& cls) {
    cls.def("read_frames", [](T& h, int count) {
            py::bytes result;
            h.decoder.read_frames(count, [&](size_t length) {
                // 直接写入尚未交给 Python 的 bytes，避免复制整块量化结果。
                PyObject* bytes = PyBytes_FromStringAndSize(nullptr, length);
                if (!bytes) throw py::error_already_set();
                result = py::reinterpret_steal<py::bytes>(bytes);
                return reinterpret_cast<uint8_t*>(PyBytes_AS_STRING(bytes));
            });
            return result;
        }, py::arg("frame_count"))
        .def("tell_samples", [](const T& h) { return h.decoder.tell_samples(); })
        .def("seek_samples", [](T& h, int64_t pos) { h.decoder.seek_samples(pos); }, py::arg("position"))
        .def("reset", [](T& h) { h.decoder.reset(); })
        .def("close", [](T& h) { h.decoder.close(); })
        .def_property_readonly("sample_rate", [](const T& h) { return h.decoder.format().sample_rate; })
        .def_property_readonly("sample_format", [](const T& h) { return h.decoder.format().sample_format; })
        .def_property_readonly("sample_size", [](const T& h) { return h.decoder.format().sample_size; })
        .def_property_readonly("wav_rule", [](const T& h) { return h.decoder.format().wav_rule; })
        .def_property_readonly("channels", [](const T& h) { return h.decoder.format().channels; })
        .def_property_readonly("input_channels", [](const T& h) { return h.decoder.format().input_channels; })
        .def_property_readonly("channel_layout", [](const T& h) { return h.decoder.format().channel_layout; })
        .def_property_readonly("stream_samples", [](const T& h) { return h.decoder.format().stream_samples; })
        .def_property_readonly("play_samples", [](const T& h) { return h.decoder.format().play_samples; })
        .def_property_readonly("stream_bitrate", [](const T& h) { return h.decoder.format().stream_bitrate; })
        .def_property_readonly("loop_start", [](const T& h) { return h.decoder.format().loop_start; })
        .def_property_readonly("loop_end", [](const T& h) { return h.decoder.format().loop_end; })
        .def_property_readonly("play_forever", [](const T& h) { return h.decoder.format().play_forever; })
        .def_property_readonly("done", [](const T& h) { return h.decoder.done(); });
}

}  // namespace

PYBIND11_MODULE(_native, module, py::mod_gil_not_used()) {
    module.doc() = "Native libvgmstream bindings for pyvgmstream.";
    module.attr("WWISE_VORBIS_WAV_RULE") = vgm::kWwiseVorbisWavRule;
    module.attr("UPSTREAM_COMMIT") = PYVGMSTREAM_UPSTREAM_SHA;
    module.attr("NATIVE_VERSION") = PYVGMSTREAM_NATIVE_VERSION;
    module.def("write_wav", &write_wav, py::arg("output"), py::arg("stream"), py::arg("chunk_frames"));
    module.def("write_wav_sequential", &write_wav_sequential);
    module.def("backend_name", &backend_name, "Return the current native backend marker.");
    module.def("vgmstream_version", &vgmstream_version, "Return the linked libvgmstream version.");
    module.def(
        "set_log_callback",
        &set_log_callback,
        py::arg("level"),
        py::arg("callback") = py::none(),
        "Configure libvgmstream global log callback."
    );
    module.def("disable_log_callback", &disable_log_callback, "Disable current libvgmstream log callback.");
    module.def(
        "_emit_test_log_for_tests",
        &emit_test_log_for_tests,
        py::arg("level"),
        py::arg("message"),
        "Testing helper that triggers the currently installed Python log bridge."
    );
    module.def(
        "probe",
        &probe,
        py::arg("source_path"),
        py::arg("subsong") = 0,
        py::arg("sample_format") = 0,
        py::arg("ignore_loop") = -1,
        "Return probe information from libvgmstream."
    );
    module.def(
        "probe_buffer",
        &probe_buffer,
        py::arg("buffer_data"),
        py::arg("filename_hint"),
        py::arg("subsong") = 0,
        py::arg("sample_format") = 0,
        py::arg("ignore_loop") = -1,
        "Return probe information from in-memory input."
    );
    auto native_stream_handle = py::class_<NativeStreamHandle>(module, "NativeStreamHandle");
    native_stream_handle
        .def(
            py::init<const std::string&, int, int, int>(),
            py::arg("source_path"),
            py::arg("subsong") = 0,
            py::arg("sample_format") = 0,
            py::arg("ignore_loop") = -1
        );
    bind_stream_handle_common(native_stream_handle);

    auto native_buffer_stream_handle = py::class_<NativeBufferStreamHandle>(module, "NativeBufferStreamHandle");
    native_buffer_stream_handle
        .def(
            py::init<py::bytes, const std::string&, int, int, int>(),
            py::arg("buffer_data"),
            py::arg("filename_hint"),
            py::arg("subsong") = 0,
            py::arg("sample_format") = 0,
            py::arg("ignore_loop") = -1
        );
    bind_stream_handle_common(native_buffer_stream_handle);
}
