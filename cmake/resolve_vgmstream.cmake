include_guard(GLOBAL)

# sdist 和 Git 构建都从同一份已校验源码解包，无需配置系统编解码库。
function(pyvgmstream_extract_xiph archive expected destination)
    file(SHA256 "${archive}" actual)
    if(NOT actual STREQUAL expected)
        message(FATAL_ERROR "SHA-256 mismatch for ${archive}: ${actual}")
    endif()
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${archive}")
    file(ARCHIVE_EXTRACT INPUT "${archive}" DESTINATION "${destination}")
endfunction()

function(pyvgmstream_resolve_vgmstream)
    set(VGM_SOURCE_DIR "${CMAKE_CURRENT_SOURCE_DIR}/vendor/vgmstream")
    if(NOT EXISTS "${VGM_SOURCE_DIR}/src/CMakeLists.txt")
        message(FATAL_ERROR "Missing vendor/vgmstream. Run git submodule update --init --recursive.")
    endif()
    set(xiph "${CMAKE_CURRENT_SOURCE_DIR}/vendor/xiph")
    set(SOURCES "${CMAKE_CURRENT_BINARY_DIR}/xiph")
    pyvgmstream_extract_xiph("${xiph}/libogg-1.3.5.tar.xz"
        c4d91be36fc8e54deae7575241e03f4211eb102afb3fc0775fbbc1b740016705 "${SOURCES}")
    pyvgmstream_extract_xiph("${xiph}/libvorbis-1.3.7.tar.xz"
        b33cc4934322bcbf6efcbacf49e3ca01aadbea4114ec9589d1b1e9d20f72954b "${SOURCES}")

    # 同一入口也能单独构建官方 CLI。扩展只需要静态库。
    add_subdirectory(src/native/vorbis vgmstream-local EXCLUDE_FROM_ALL)
    add_library(pyvgmstream::vgmstream ALIAS libvgmstream)
endfunction()
