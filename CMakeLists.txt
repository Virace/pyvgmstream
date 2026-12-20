cmake_minimum_required(VERSION 3.20...3.30)

if(NOT DEFINED SKBUILD_PROJECT_NAME)
    set(SKBUILD_PROJECT_NAME "pyvgmstream")
endif()

if(NOT DEFINED SKBUILD_PROJECT_VERSION)
    set(SKBUILD_PROJECT_VERSION "0.2.0")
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

pybind11_add_module(_native NO_EXTRAS src/native/module.cpp)
if(MSVC)
    target_compile_options(_native PRIVATE /utf-8 /fp:precise)
else()
    target_compile_options(_native PRIVATE -fno-fast-math -ffp-contract=off)
endif()
target_link_libraries(_native PRIVATE pyvgmstream::vgmstream)

install(TARGETS _native DESTINATION pyvgmstream)
