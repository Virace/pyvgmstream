cmake_minimum_required(VERSION 3.20)
project(vgmstream_lite LANGUAGES C CXX)

include("../cmake/resolve_vgmstream.cmake")
include("../cmake/native.cmake")
pyvgmstream_prepare_sources()
set(PYVGMSTREAM_XIPH_ONLY ON)
add_subdirectory("../src/native/vorbis" xiph-libs EXCLUDE_FROM_ALL)

set(src "${VGM_SOURCE_DIR}/src")
set(generated "${CMAKE_CURRENT_BINARY_DIR}/generated")
find_package(Python3 3.10 REQUIRED COMPONENTS Interpreter)
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS
    "${CMAKE_CURRENT_SOURCE_DIR}/generate.py" "${CMAKE_CURRENT_SOURCE_DIR}/profile.json"
    "${CMAKE_CURRENT_SOURCE_DIR}/sources.txt")
execute_process(
    COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/generate.py" "${src}" "${generated}"
    COMMAND_ERROR_IS_FATAL ANY OUTPUT_VARIABLE selected OUTPUT_STRIP_TRAILING_WHITESPACE)
file(STRINGS "${CMAKE_CURRENT_SOURCE_DIR}/sources.txt" units)
# libvgmstream 1.1.1 将原有路径和码率辅助函数拆到两个新编译单元。
if(EXISTS "${src}/util/string_utils.c" OR EXISTS "${src}/util/hashes.c")
    list(APPEND units util/string_utils.c util/hashes.c)
endif()
set(sources)
foreach(unit IN LISTS units)
    if(unit IN_LIST selected)
        list(APPEND sources "${generated}/${unit}")
    else()
        list(APPEND sources "${src}/${unit}")
    endif()
endforeach()

add_library(libvgmstream STATIC ${sources})
target_include_directories(libvgmstream PUBLIC "${src}" PRIVATE
    "${CMAKE_CURRENT_SOURCE_DIR}"
    "${VGM_SOURCE_DIR}/ext_includes" "${src}/base" "${src}/coding" "${src}/layout"
    "${src}/meta" "${src}/util")
target_compile_definitions(libvgmstream PRIVATE VGM_USE_VORBIS VGM_LOG_OUTPUT)
target_link_libraries(libvgmstream PUBLIC vorbisfile)
if(WIN32)
    target_compile_definitions(libvgmstream PRIVATE VGM_STDIO_UNICODE _CRT_SECURE_NO_WARNINGS)
endif()
if(MSVC)
    target_compile_options(libvgmstream PRIVATE /O2 /utf-8 /fp:precise /Gy /Gw)
else()
    target_compile_options(libvgmstream PRIVATE
        -O2 -fno-fast-math -ffp-contract=off -ffunction-sections -fdata-sections)
endif()
pyvgmstream_add_native(libvgmstream)

if(CMAKE_CURRENT_SOURCE_DIR STREQUAL CMAKE_SOURCE_DIR)
    add_executable(vgmstream-render "../src/native/render.cpp")
    target_link_libraries(vgmstream-render PRIVATE pyvgmstream::native)
    if(MSVC)
        target_link_options(vgmstream-render PRIVATE /OPT:REF /MAP)
    elseif(APPLE)
        target_link_options(vgmstream-render PRIVATE -Wl,-dead_strip)
    else()
        target_link_options(vgmstream-render PRIVATE -Wl,--gc-sections)
    endif()
endif()
