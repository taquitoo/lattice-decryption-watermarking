# Define the core engine as a library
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
target_link_libraries(crypto_engine PUBLIC
    OPENFHEpke
    OPENFHEcore
    OpenMP::OpenMP_CXX
)

# Build standalone test executable if enabled
if(BUILD_ENGINE_TESTS)
    add_executable(test_engine
        tests/test_engine.cpp
    )

    target_compile_options(test_engine PRIVATE -Wall -Wextra)

    target_link_libraries(test_engine PRIVATE
        crypto_engine
    )

    add_test(NAME test_engine COMMAND test_engine)
    set_tests_properties(test_engine PROPERTIES TIMEOUT 60)
endif()
