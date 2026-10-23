// Shared helpers for the engine's test executables (one per area, each
// registered with CTest). Every executable exits 0 when all its checks pass
// and 1 otherwise, printing one line per check.
#pragma once

#include "engine.hpp"

#include <algorithm>
#include <cmath>
#include <fstream>
#include <functional>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

#include <sys/resource.h>
#include <unistd.h>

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

// Current resident memory of this process, in KiB (Linux /proc)
inline long CurrentRssKb() {
  std::ifstream statm("/proc/self/statm");
  long size = 0, resident = 0;
  statm >> size >> resident;
  return resident * (sysconf(_SC_PAGESIZE) / 1024);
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

// The coefficients of a single-tower polynomial, centered mod q into
// [-q/2, q/2] (white-box checks on keys and errors)
inline std::vector<double> Centered(lbcrypto::DCRTPoly poly) {
  poly.SetFormat(Format::COEFFICIENT);
  const auto &tower = poly.GetElementAtIndex(0);
  uint64_t q = tower.GetModulus().ConvertToInt();
  std::vector<double> out(tower.GetLength());
  for (size_t i = 0; i < out.size(); ++i) {
    uint64_t v = tower[i].ConvertToInt();
    out[i] = v > q / 2 ? -static_cast<double>(q - v) : static_cast<double>(v);
  }
  return out;
}

// Statistical checks (DECISIONS.md F9): OpenFHE's randomness cannot be
// seeded, so every bound is derived for a false-failure probability of at most
// kCheckFailure per check.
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

// Regularized upper incomplete gamma Q(a, x) = P(Gamma(a, 1) > x): the
// series for x < a + 1, Lentz's continued fraction otherwise (Numerical
// Recipes 6.2), both to double precision for a up to ~1e5
inline double UpperGammaQ(double a, double x) {
  if (x <= 0) {
    return 1;
  }
  double logFront = a * std::log(x) - x - std::lgamma(a);
  if (x < a + 1) {
    double term = 1 / a, sum = term;
    for (int n = 1; n < 100000 && term > sum * 1e-17; ++n) {
      term *= x / (a + n);
      sum += term;
    }
    return 1 - sum * std::exp(logFront);
  }
  const double tiny = 1e-300;
  double b = x + 1 - a, c = 1 / tiny, d = 1 / b, h = d;
  for (int n = 1; n < 100000; ++n) {
    double an = -n * (n - a);
    b += 2;
    d = an * d + b;
    d = std::fabs(d) < tiny ? tiny : d;
    c = b + an / c;
    c = std::fabs(c) < tiny ? tiny : c;
    d = 1 / d;
    double delta = d * c;
    h *= delta;
    if (std::fabs(delta - 1) < 1e-16) {
      break;
    }
  }
  return std::exp(logFront) * h;
}

// Regularized incomplete beta I_x(a, b) = P(Beta(a, b) < x), by Lentz's
// continued fraction (Numerical Recipes 6.4), symmetric form for convergence
inline double IncompleteBeta(double a, double b, double x) {
  if (x <= 0) {
    return 0;
  }
  if (x >= 1) {
    return 1;
  }
  if (x > (a + 1) / (a + b + 2)) {
    return 1 - IncompleteBeta(b, a, 1 - x);
  }
  const double tiny = 1e-300;
  double logFront = std::lgamma(a + b) - std::lgamma(a) - std::lgamma(b) +
                    a * std::log(x) + b * std::log1p(-x);
  double c = 1, d = 1 - (a + b) * x / (a + 1);
  d = std::fabs(d) < tiny ? tiny : d;
  d = 1 / d;
  double h = d;
  for (int m = 1; m < 100000; ++m) {
    double aa = m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m));
    d = 1 + aa * d;
    d = std::fabs(d) < tiny ? tiny : d;
    c = 1 + aa / c;
    c = std::fabs(c) < tiny ? tiny : c;
    d = 1 / d;
    h *= d * c;
    aa = -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1));
    d = 1 + aa * d;
    d = std::fabs(d) < tiny ? tiny : d;
    c = 1 + aa / c;
    c = std::fabs(c) < tiny ? tiny : c;
    d = 1 / d;
    double delta = d * c;
    h *= delta;
    if (std::fabs(delta - 1) < 1e-16) {
      break;
    }
  }
  return std::exp(logFront) * h / a;
}

// The x with cdf(x) = p for an increasing cdf on [0, hi], by bisection
inline double InvertCdf(const std::function<double(double)> &cdf, double p,
                        double hi) {
  double lo = 0;
  for (int i = 0; i < 200; ++i) {
    double mid = (lo + hi) / 2;
    (cdf(mid) < p ? lo : hi) = mid;
  }
  return (lo + hi) / 2;
}

struct Window {
  double lo, hi;
  bool Contains(double x) const { return x > lo && x < hi; }
};

// Window for a sample standard deviation divided by the true one, when its
// square is chi^2_nu / nu (nu may be an effective, moment-matched count):
// each side fails with probability pSide (F9: kCheckFailure / 2). The
// symmetric delta-method window, +-TwoSidedZ() RelStdOfSampleStd, puts
// 1.1-1.5e-7 in the upper tail for nu <= 700
inline Window ChiSquareStdWindow(double nu, double pSide = kCheckFailure / 2) {
  double hi = nu + 100 * std::sqrt(nu) + 1000;
  auto cdf = [nu](double x) { return 1 - UpperGammaQ(nu / 2, x / 2); };
  auto sf = [nu](double x) { return -UpperGammaQ(nu / 2, x / 2); };
  return {std::sqrt(InvertCdf(cdf, pSide, hi) / nu),
          std::sqrt(InvertCdf(sf, -pSide, hi) / nu)};
}

// Window for sqrt(F), the ratio of two independent sample standard
// deviations whose squares are chi^2_nu1 / nu1 (numerator) and chi^2_nu2 /
// nu2 (denominator): each side fails with probability pSide
inline Window FStdWindow(double nu1, double nu2,
                         double pSide = kCheckFailure / 2) {
  auto cdf = [nu1, nu2](double f) {
    return IncompleteBeta(nu1 / 2, nu2 / 2, nu1 * f / (nu1 * f + nu2));
  };
  double hi = 100;
  return {std::sqrt(InvertCdf(cdf, pSide, hi)),
          std::sqrt(InvertCdf(cdf, 1 - pSide, hi))};
}

// Kurtosis of one watermark slot: given e1 the slot is Gaussian with a
// variance that is a chi-square with 2l degrees of freedom, so 3 (1 + 1/l)
inline double SlotKurtosis(size_t width) {
  return 3 * (1 + 1.0 / static_cast<double>(width));
}

// P(|w| > t) for one watermark slot of overall standard deviation sigma:
// given e1, w ~ N(0, sigma^2 v) with v ~ Gamma(l, 1/l) (mean 1). The same
// numerical integration as middleware/tests/stat_bounds.py's slot_tail
inline double SlotTail(double t, double sigma, size_t width) {
  const double k = static_cast<double>(width), vmax = 10.0;
  const int steps = 1500;
  double total = 0;
  for (int i = 1; i < steps; ++i) {
    double v = vmax * i / steps;
    double logPdf =
        k * std::log(k) + (k - 1) * std::log(v) - k * v - std::lgamma(k);
    total += std::exp(logPdf) * std::erfc(t / (sigma * std::sqrt(2 * v)));
  }
  return total * vmax / steps;
}

// Small ring for fast tests, calibrated like production to sigma_w = 0.05 pt
// (DECISIONS.md F9): kSmallScale is CalibrateScale's Delta for N = 2048,
// the root mean square of 2,000 calibrations (2026-10-23; one calibration
// spreads by 2.4%, the mean by 0.05%). The former Delta = 2^40 gave
// sigma_w = 0.0825, at which a key slot misrounds (|w| > 0.5) with
// probability 9e-7 and the suites failed by chance about once in 1,000
// runs; at 0.05 it is 2.5e-12 (SlotTail). Same value as SMALL_CONFIG in
// middleware/tests/conftest.py and engine/python/tests.
constexpr double kSmallScale = 1.815e12;
inline PKEConfig SmallConfig() {
  PKEConfig config;
  config.N = 2048;
  config.M = 2 * config.N;
  config.scale = kSmallScale;
  return config;
}
