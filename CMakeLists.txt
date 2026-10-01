cmake_minimum_required(VERSION 3.20)
project(lattice_decryption_watermarking VERSION 1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_POSITION_INDEPENDENT_CODE ON) # Required for later shared object / pybind11 creation
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)   # compile_commands.json for editors / clangd

# Default to an optimized build; without this, single-config generators compile
# our code at -O0 (only the prebuilt OpenFHE libraries are optimized)
if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
    set(CMAKE_BUILD_TYPE Release CACHE STRING "Build type" FORCE)
    set_property(CACHE CMAKE_BUILD_TYPE PROPERTY STRINGS
        Debug Release RelWithDebInfo MinSizeRel)
endif()

# Find OpenFHE installation and the OpenMP runtime it was built against
find_package(OpenFHE REQUIRED)
find_package(OpenMP REQUIRED)

# Option to enable/disable engine tests
option(BUILD_ENGINE_TESTS "Build C++ test executable for CryptoEngine" ON)
option(BUILD_EXAMPLES "Build the usage examples in examples/" ON)
option(BUILD_BINDINGS "Build the pybind11 module middleware/ldw/_native" ON)

enable_testing()

# Add subdirectories
add_subdirectory(engine)
if(BUILD_EXAMPLES)
    add_subdirectory(examples)
endif()
if(BUILD_BINDINGS)
    add_subdirectory(bindings)
endif()
