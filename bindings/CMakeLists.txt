# pybind11 module ldw._native, written next to the Python package in
# middleware/ldw/ so `import ldw` picks it up without installing anything.

# Prefer the project virtualenv: it has pybind11 and the middleware's
# dependencies. Override with -DPython3_EXECUTABLE=... if needed.
set(LDW_VENV_PYTHON ${CMAKE_SOURCE_DIR}/.venv/bin/python)
if(NOT Python3_EXECUTABLE AND EXISTS ${LDW_VENV_PYTHON})
    set(Python3_EXECUTABLE ${LDW_VENV_PYTHON} CACHE FILEPATH "Python interpreter")
endif()
find_package(Python3 REQUIRED COMPONENTS Interpreter Development.Module)

# pybind11 comes from that interpreter's site-packages (pip install pybind11)
if(NOT pybind11_DIR)
    execute_process(
        COMMAND ${Python3_EXECUTABLE} -m pybind11 --cmakedir
        OUTPUT_VARIABLE LDW_PYBIND11_DIR
        OUTPUT_STRIP_TRAILING_WHITESPACE
        RESULT_VARIABLE LDW_PYBIND11_RESULT)
    if(LDW_PYBIND11_RESULT EQUAL 0)
        set(pybind11_DIR ${LDW_PYBIND11_DIR} CACHE PATH "pybind11 CMake dir")
    endif()
endif()
set(PYBIND11_FINDPYTHON ON)
find_package(pybind11 CONFIG REQUIRED)

set(LDW_PACKAGE_DIR ${CMAKE_SOURCE_DIR}/middleware/ldw)

pybind11_add_module(_native module.cpp)
target_compile_options(_native PRIVATE -Wall -Wextra)
target_link_libraries(_native PRIVATE crypto_engine)
set_target_properties(_native PROPERTIES
    LIBRARY_OUTPUT_DIRECTORY ${LDW_PACKAGE_DIR})

# Python tests (bindings and middleware) through CTest
if(BUILD_ENGINE_TESTS)
    add_test(NAME test_middleware
        COMMAND ${Python3_EXECUTABLE} -m pytest -q ${CMAKE_SOURCE_DIR}/middleware/tests
        WORKING_DIRECTORY ${CMAKE_SOURCE_DIR}/middleware)
    set_tests_properties(test_middleware PROPERTIES
        TIMEOUT 300
        ENVIRONMENT "PYTHONPATH=${CMAKE_SOURCE_DIR}/middleware")
endif()
