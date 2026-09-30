cmake_minimum_required(VERSION 3.20)
project(lattice_decryption_watermarking VERSION 1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_POSITION_INDEPENDENT_CODE ON) # Required for later shared object / pybind11 creation

# Find OpenFHE installation
find_package(OpenFHE REQUIRED)

# Option to enable/disable engine tests
option(BUILD_ENGINE_TESTS "Build C++ test executable for CryptoEngine" ON)

enable_testing()

# Add subdirectories
add_subdirectory(engine)
# add_subdirectory(bindings)
