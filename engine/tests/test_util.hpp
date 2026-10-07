// Shared helpers for the engine's test executables (one per area, each
// registered with CTest). Every executable exits 0 when all its checks pass
// and 1 otherwise, printing one line per check.
#pragma once

#include "engine.hpp"

#include <algorithm>
#include <cmath>
#include <functional>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

using ldw::CryptoEngine;
using ldw::PKEConfig;
using ldw::UserSecretKey;

inline int &Failures() {
  static int failures = 0;
  return failures;
}

inline void Check(bool ok, const std::string &what) {
  std::cout << (ok ? "    [PASS] " : "    [FAIL] ") << what << std::endl;
  if (!ok) {
    ++Failures();
  }
}

// Prints the summary and returns the process exit code
inline int Finish(const char *area) {
  if (Failures() == 0) {
    std::cout << "\n[SUCCESS] All " << area << " checks passed." << std::endl;
    return 0;
  }
  std::cerr << "\n[FAILURE] " << Failures() << " " << area
            << " check(s) failed." << std::endl;
  return 1;
}

inline std::string Sci(double x) {
  std::ostringstream os;
  os << x;
  return os.str();
}

inline bool ThrowsInvalid(const std::function<void()> &f) {
  try {
    f();
  } catch (const std::invalid_argument &) {
    return true;
  }
  return false;
}

inline double Dot(const std::vector<double> &x, const std::vector<double> &y) {
  double acc = 0;
  for (size_t j = 0; j < x.size(); ++j) {
    acc += x[j] * y[j];
  }
  return acc;
}

inline double MaxAbs(const std::vector<double> &x) {
  double m = 0;
  for (double v : x) {
    m = std::max(m, std::fabs(v));
  }
  return m;
}

inline std::vector<double> Sub(const std::vector<double> &x,
                               const std::vector<double> &y) {
  std::vector<double> d(x.size());
  for (size_t j = 0; j < d.size(); ++j) {
    d[j] = x[j] - y[j];
  }
  return d;
}

// Small ring for fast tests. User noise at N = 2048 is ~3e9 per coefficient,
// ~32x that per slot, so Delta = 2^40 gives sigma_w ~ 0.08.
inline PKEConfig SmallConfig() {
  PKEConfig config;
  config.N = 2048;
  config.M = 2 * config.N;
  config.scale = std::ldexp(1.0, 40);
  return config;
}
