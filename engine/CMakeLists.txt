# Define the core engine as a library
add_library(crypto_engine STATIC
    src/engine.cpp
    src/serialization.cpp
)

# Specify public include directories for the library
target_include_directories(crypto_engine PUBLIC
    $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
    $<INSTALL_INTERFACE:include>
    # OpenFHE's imported targets carry no include dirs, so list them explicitly
    ${OpenFHE_INCLUDE}
    ${OpenFHE_INCLUDE}/third-party/include
    ${OpenFHE_INCLUDE}/core
    ${OpenFHE_INCLUDE}/pke
    ${OpenFHE_INCLUDE}/binfhe
)

# Must match the math backend OpenFHE was compiled with
target_compile_definitions(crypto_engine PUBLIC MATHBACKEND=4)
target_compile_options(crypto_engine PUBLIC -fopenmp)

# Link OpenFHE dependencies to the engine library
target_link_libraries(crypto_engine PUBLIC
    ${OpenFHE_LIBRARIES}
)

# Build standalone test executable if enabled
if(BUILD_ENGINE_TESTS)
    add_executable(test_engine
        tests/test_engine.cpp
    )

    target_link_libraries(test_engine PRIVATE
        crypto_engine
    )

    add_test(NAME test_engine COMMAND test_engine)
endif()
