# Runnable usage examples (not tests): build/examples/<name>
add_executable(end_to_end
    end_to_end.cpp
)

target_compile_options(end_to_end PRIVATE -Wall -Wextra)

target_link_libraries(end_to_end PRIVATE
    crypto_engine
)
