# The engine's only build file: the crypto_engine library, its test, the
# examples and the Python module. Used directly for C++ work
# (`cmake -S engine -B build/host`) and by scikit-build-core when uv/pip build
# the ldw-engine package (DECISIONS.md B1).
cmake_minimum_required(VERSION 3.20)
project(ldw_engine VERSION 0.1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_POSITION_INDEPENDENT_CODE ON) # the library also goes into the Python module
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)   # compile_commands.json for editors / clangd

# Without this, single-config generators compile our code at -O0 (only the
# prebuilt OpenFHE libraries are optimized)
if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
    set(CMAKE_BUILD_TYPE Release CACHE STRING "Build type" FORCE)
    set_property(CACHE CMAKE_BUILD_TYPE PROPERTY STRINGS
        Debug Release RelWithDebInfo MinSizeRel)
endif()

# Wheel builds (scikit-build-core sets SKBUILD) need only the module
if(SKBUILD)
    set(_ldw_cpp_default OFF)
    set(_ldw_python_default ON)
else()
    set(_ldw_cpp_default ON)
    set(_ldw_python_default OFF)
endif()
option(BUILD_ENGINE_TESTS "Build the C++ test executables (tests/test_*.cpp)" ${_ldw_cpp_default})
option(BUILD_EXAMPLES "Build the usage examples in examples/" ${_ldw_cpp_default})
option(LDW_BUILD_PYTHON "Build the Python module ldw_engine._native" ${_ldw_python_default})

# Static OpenFHE makes the Python module self-contained (DECISIONS.md F2). The
# container sets LDW_OPENFHE_STATIC=ON in the environment; a host install that
# only has shared libraries keeps the default OFF.
if(DEFINED ENV{LDW_OPENFHE_STATIC})
    set(_ldw_static_default $ENV{LDW_OPENFHE_STATIC})
else()
    set(_ldw_static_default OFF)
endif()
option(LDW_OPENFHE_STATIC "Link OpenFHE's static libraries" ${_ldw_static_default})

# Coverage (DECISIONS.md F10): gcov instrumentation of our own targets, for
# scripts/coverage.py, which builds with it in build/coverage (Debug)
option(LDW_COVERAGE "Instrument the engine, tests and module for gcov" OFF)
if(LDW_COVERAGE)
    add_compile_options(--coverage)
    add_link_options(--coverage)
endif()

enable_testing()

# OpenFHE and the OpenMP runtime it was built against
find_package(OpenFHE REQUIRED)
find_package(OpenMP REQUIRED)

# --- The library ------------------------------------------------------------

add_library(crypto_engine STATIC
    src/engine.cpp
    src/serialization.cpp
)

target_include_directories(crypto_engine PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/include
)

# OpenFHE's imported targets carry no include dirs, so list them explicitly.
# SYSTEM keeps warnings from OpenFHE's headers out of our builds.
target_include_directories(crypto_engine SYSTEM PUBLIC
    ${OpenFHE_INCLUDE}
    ${OpenFHE_INCLUDE}/third-party/include
    ${OpenFHE_INCLUDE}/core
    ${OpenFHE_INCLUDE}/pke
    ${OpenFHE_INCLUDE}/binfhe
)

# Must match the math backend OpenFHE was compiled with (exported by its config)
target_compile_definitions(crypto_engine PUBLIC MATHBACKEND=${OpenFHE_BACKEND})

target_compile_options(crypto_engine PRIVATE -Wall -Wextra)

# OPENFHEpke brings OPENFHEbinfhe transitively; OpenMP supplies both the
# compile and link flags that OpenFHE's headers and libraries need
if(LDW_OPENFHE_STATIC)
    target_link_libraries(crypto_engine PUBLIC OPENFHEpke_static OPENFHEcore_static)
else()
    target_link_libraries(crypto_engine PUBLIC OPENFHEpke OPENFHEcore)
endif()
target_link_libraries(crypto_engine PUBLIC OpenMP::OpenMP_CXX)

# --- Test and examples ------------------------------------------------------

if(BUILD_ENGINE_TESTS)
    # One executable per area (DECISIONS.md F6); shared helpers in
    # tests/test_util.hpp. Each exits 0 when all its checks pass.
    # Tiers (DECISIONS.md F8): `ctest -L fast` (the default run, a few
    # seconds) and `ctest -L slow` (production-size statistics).
    # Every test process runs with one OpenMP thread: under `ctest -j` each
    # process otherwise starts one thread per core (33 s of CPU for 1 s of
    # work in test_serialization; the fast tier takes 2 s instead of 9).
    # gcov instrumentation (LDW_COVERAGE, Debug) makes the areas far slower
    # by itself: test_serialization takes 70 s alone on one thread (1 s in
    # Release), so the fast tier gets 300 s there instead of 60 (it timed out
    # at 60 s in the nightly of 2026-11-09)
    if(LDW_COVERAGE)
        set(LDW_FAST_TIMEOUT 300)
    else()
        set(LDW_FAST_TIMEOUT 60)
    endif()
    foreach(area config scheme tracing serialization production statistics)
        add_executable(test_${area} tests/test_${area}.cpp)
        target_compile_options(test_${area} PRIVATE -Wall -Wextra)
        target_link_libraries(test_${area} PRIVATE crypto_engine)
        add_test(NAME ${area} COMMAND test_${area})
        if(area STREQUAL "statistics")
            set_tests_properties(${area} PROPERTIES TIMEOUT 600 LABELS slow)
        else()
            set_tests_properties(${area} PROPERTIES TIMEOUT ${LDW_FAST_TIMEOUT} LABELS fast)
        endif()
        set_tests_properties(${area} PROPERTIES ENVIRONMENT "OMP_NUM_THREADS=1")
    endforeach()
endif()

# Runnable usage examples (not tests): <build>/end_to_end
if(BUILD_EXAMPLES)
    add_executable(end_to_end examples/end_to_end.cpp)
    target_compile_options(end_to_end PRIVATE -Wall -Wextra)
    target_link_libraries(end_to_end PRIVATE crypto_engine)
endif()

# --- Python module ldw_engine._native (DECISIONS.md B4) ---------------------

if(LDW_BUILD_PYTHON)
    # In wheel builds scikit-build-core provides Python and pybind11 (from the
    # build requirements). In a plain CMake build, Python comes from the active
    # virtualenv (the container's, or `uv run cmake ...`), else the repo's
    # .venv, and pybind11 (a dev dependency) is located through it.
    set(PYBIND11_FINDPYTHON ON)
    set(Python_FIND_VIRTUALENV FIRST)
    set(_ldw_repo_venv ${CMAKE_CURRENT_SOURCE_DIR}/../.venv/bin/python)
    if(NOT SKBUILD AND NOT Python_EXECUTABLE AND NOT DEFINED ENV{VIRTUAL_ENV}
       AND EXISTS ${_ldw_repo_venv})
        set(Python_EXECUTABLE ${_ldw_repo_venv})
    endif()
    find_package(Python REQUIRED COMPONENTS Interpreter Development.Module)

    if(NOT pybind11_DIR)
        execute_process(
            COMMAND ${Python_EXECUTABLE} -m pybind11 --cmakedir
            OUTPUT_VARIABLE _ldw_pybind11_dir
            OUTPUT_STRIP_TRAILING_WHITESPACE
            RESULT_VARIABLE _ldw_pybind11_result)
        if(_ldw_pybind11_result EQUAL 0)
            set(pybind11_DIR ${_ldw_pybind11_dir} CACHE PATH "pybind11 CMake dir")
        endif()
    endif()
    find_package(pybind11 CONFIG REQUIRED)

    pybind11_add_module(_native python/module.cpp)
    target_compile_options(_native PRIVATE -Wall -Wextra)
    target_link_libraries(_native PRIVATE crypto_engine)
    install(TARGETS _native LIBRARY DESTINATION ldw_engine)
endif()
