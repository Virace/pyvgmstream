include_guard(GLOBAL)

# 绑定、独立程序和两种构建规格均链接同一公共层。上游目标由调用方指定。
function(pyvgmstream_add_native upstream)
    if(TARGET pyvgmstream_check_checkout)
        add_dependencies(libvgmstream pyvgmstream_check_checkout)
    endif()
    set(core "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/../src/native/core")
    add_library(pyvgmstream_native STATIC "${core}/decoder.cpp")
    add_library(pyvgmstream::native ALIAS pyvgmstream_native)
    target_compile_features(pyvgmstream_native PUBLIC cxx_std_17)
    target_compile_definitions(pyvgmstream_native PUBLIC
        PYVGMSTREAM_UPSTREAM_SHA="${PYVGMSTREAM_UPSTREAM_SHA}"
        PYVGMSTREAM_NATIVE_VERSION="1.0.0")
    target_include_directories(pyvgmstream_native PUBLIC "${core}")
    target_link_libraries(pyvgmstream_native PUBLIC ${upstream})
    set_target_properties(pyvgmstream_native PROPERTIES
        POSITION_INDEPENDENT_CODE ON CXX_VISIBILITY_PRESET hidden)
    if(MSVC)
        target_compile_options(pyvgmstream_native PUBLIC /utf-8 /fp:precise)
    else()
        target_compile_options(pyvgmstream_native PUBLIC -fno-fast-math -ffp-contract=off)
    endif()
endfunction()
