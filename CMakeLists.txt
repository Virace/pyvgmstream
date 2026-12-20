cmake_minimum_required(VERSION 3.20...3.30)

# 构造源码包时先核对真正要交付的上游输入，无需发现本机编译器。
if(SKBUILD_STATE STREQUAL "sdist")
    project(pyvgmstream_sdist LANGUAGES NONE)
    include(cmake/verify_vgmstream.cmake)
    pyvgmstream_verify_vgmstream("${CMAKE_CURRENT_SOURCE_DIR}")
    return()
endif()

if(NOT DEFINED SKBUILD_PROJECT_NAME)
    set(SKBUILD_PROJECT_NAME "pyvgmstream")
endif()

if(NOT DEFINED SKBUILD_PROJECT_VERSION)
    set(SKBUILD_PROJECT_VERSION "0.2.1")
endif()

project(${SKBUILD_PROJECT_NAME} VERSION ${SKBUILD_PROJECT_VERSION} LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

if(NOT CMAKE_SIZEOF_VOID_P EQUAL 8)
    message(FATAL_ERROR "pyvgmstream requires a 64-bit target.")
endif()

set(PYBIND11_FINDPYTHON ON)
find_package(pybind11 CONFIG REQUIRED)

list(APPEND CMAKE_MODULE_PATH "${CMAKE_CURRENT_SOURCE_DIR}/cmake")
include(resolve_vgmstream)

pyvgmstream_resolve_vgmstream()
include(native)
pyvgmstream_add_native(pyvgmstream::vgmstream)

pybind11_add_module(_native NO_EXTRAS src/native/module.cpp)
target_link_libraries(_native PRIVATE pyvgmstream::native)

install(TARGETS _native DESTINATION pyvgmstream)
