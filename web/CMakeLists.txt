cmake_minimum_required(VERSION 3.20)
project(vgmstream_lite_web LANGUAGES C CXX)

if(NOT EMSCRIPTEN)
    message(FATAL_ERROR "Use emcmake cmake -S web -B <build> with the Emscripten SDK.")
endif()

# Web 仅接受内存输入。关闭 JS 虚拟文件系统，保留 libc、C++ 异常和严格浮点语义。
add_compile_options(-flto "$<$<COMPILE_LANGUAGE:CXX>:-fwasm-exceptions>")
add_subdirectory("../lite" lite)
add_executable(vgmstream-lite binding.cpp)
target_link_libraries(vgmstream-lite PRIVATE pyvgmstream::native)
target_link_options(vgmstream-lite PRIVATE
    -O3 -flto -lembind -fwasm-exceptions --no-entry
    -sMODULARIZE=1 -sEXPORT_ES6=1 -sENVIRONMENT=web,worker,node
    -sINCOMING_MODULE_JS_API=locateFile,wasmBinary
    -sFILESYSTEM=0 -sALLOW_MEMORY_GROWTH=1 -sSTACK_SIZE=1048576)
set_target_properties(vgmstream-lite PROPERTIES SUFFIX ".mjs")

install(TARGETS vgmstream-lite RUNTIME DESTINATION .)
install(FILES "$<TARGET_FILE_DIR:vgmstream-lite>/vgmstream-lite.wasm"
    index.js index.d.ts package.json README.md ../LICENSE ../THIRD_PARTY_NOTICES.md DESTINATION .)
install(FILES ../LICENSES/libogg-1.3.5.txt ../LICENSES/libvorbis-1.3.7.txt
    ../vendor/vgmstream/COPYING DESTINATION LICENSES)
set(em "${EMSCRIPTEN_ROOT_PATH}/system/lib")
install(FILES "${EMSCRIPTEN_ROOT_PATH}/LICENSE" DESTINATION LICENSES RENAME Emscripten.txt)
install(FILES "${em}/libc/musl/COPYRIGHT" DESTINATION LICENSES RENAME musl.txt)
foreach(component libcxx libcxxabi libunwind compiler-rt llvm-libc)
    install(FILES "${em}/${component}/LICENSE.TXT" DESTINATION LICENSES RENAME "${component}.txt")
endforeach()
