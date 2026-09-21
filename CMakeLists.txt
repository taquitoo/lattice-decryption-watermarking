cmake_minimum_required(VERSION 3.20)
project(lattice_decryption_engine LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)

# Route compiled Python bindings directly to middleware/
set(CMAKE_LIBRARY_OUTPUT_DIRECTORY ${CMAKE_SOURCE_DIR}/middleware)

# OpenFHE (Provides OpenFHE::DCRTPoly, OpenFHE::core, OpenFHE::pke)
find_package(OpenFHE REQUIRED)

# Pybind11 (Pinned to v2.12.0 to avoid apt/system conflicts)
include(FetchContent)
FetchContent_Declare(
    pybind11
    GIT_REPOSITORY https://github.com/pybind/pybind11.git
    GIT_TAG        v2.13.6
)
FetchContent_MakeAvailable(pybind11)

set(ENGINE_SOURCES
    engine/src/engine.cpp
)

add_library(crypto_engine STATIC ${ENGINE_SOURCES})

target_include_directories(crypto_engine
    PUBLIC
        ${CMAKE_SOURCE_DIR}/engine/include
)

target_link_libraries(crypto_engine
    PUBLIC
        OPENFHEpke
        OPENFHEcore
)

pybind11_add_module(crypto_native bindings/module.cpp)

target_link_libraries(crypto_native
    PRIVATE
        crypto_engine
)
