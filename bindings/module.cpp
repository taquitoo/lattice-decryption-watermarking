#include <pybind11/pybind11.h>

int setup_check() { return 42; }

PYBIND11_MODULE(crypto_native, m) {
  m.doc() = "Validation module for C++ and Python bridge";
  m.def("setup_check", &setup_check, "Returns 42 to verify build pipeline");
}
