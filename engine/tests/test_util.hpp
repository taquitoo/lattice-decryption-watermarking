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

#include <sys/resource.h>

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

// Peak resident memory of this process so far, in KiB
inline long PeakRssKb() {
  struct rusage usage {};
  getrusage(RUSAGE_SELF, &usage);
  return usage.ru_maxrss;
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

// Statistical checks (DECISIONS.md F9): OpenFHE's randomness cannot be
// seeded, so every bound is derived for a false-failure probability of at most
// kCheckFailure per check (a run has fewer than ten such checks).
constexpr double kCheckFailure = 1e-7;

// z with P(|Z| > z) = p for a standard normal Z (5.33 for kCheckFailure)
inline double TwoSidedZ(double p = kCheckFailure) {
  double lo = 0, hi = 40;
  for (int i = 0; i < 200; ++i) {
    double mid = (lo + hi) / 2;
    (std::erfc(mid / std::sqrt(2.0)) > p ? lo : hi) = mid;
  }
  return hi;
}

// Relative standard deviation of a sample standard deviation over n
// independent values with kurtosis E[x^4]/E[x^2]^2 (delta method)
inline double RelStdOfSampleStd(double n, double kurtosis) {
  return std::sqrt((kurtosis - 1) / (4 * n));
}

// Kurtosis of one watermark slot: given e1 the slot is Gaussian with a
// variance that is a chi-square with 2l degrees of freedom, so 3 (1 + 1/l)
inline double SlotKurtosis(size_t width) {
  return 3 * (1 + 1.0 / static_cast<double>(width));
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
