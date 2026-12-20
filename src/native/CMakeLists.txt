cmake_minimum_required(VERSION 3.20)
project(vgmstream_standard LANGUAGES C CXX)

include("../../cmake/resolve_vgmstream.cmake")
include("../../cmake/native.cmake")
pyvgmstream_resolve_vgmstream()
pyvgmstream_add_native(pyvgmstream::vgmstream)

add_executable(vgmstream-render render.cpp)
target_link_libraries(vgmstream-render PRIVATE pyvgmstream::native)
