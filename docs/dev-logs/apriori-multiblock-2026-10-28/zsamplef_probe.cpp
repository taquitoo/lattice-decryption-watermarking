// ZSampleF probe: does OpenFHE's ZSampleF honour a non-constant ring
// covariance slot by slot? It samples q ~ D_{Z^n, sqrt(f)} for a
// self-adjoint f whose slot values vary by +-20% (f = s^2 (1 + 0.2 Re x)),
// and regresses each slot's measured variance on f's slot value. A slope of
// 1 means the covariance is honoured; 0 means only the constant coefficient
// is. Lead from offset_probe.cpp (README.md, step 2b). Build like
// offset_probe.cpp. Run: build/zsamplef_probe [samples]

#include "engine.hpp"

#include <complex>
#include <iostream>
#include <vector>

#include "lattice/dgsampling.h"
#include "math/dftransform.h"

using namespace ldw;
using lbcrypto::DCRTPoly;

static std::vector<std::complex<double>> Slots(const std::vector<double> &x,
                                               uint32_t M) {
  size_t S = x.size() / 2;
  std::vector<std::complex<double>> z(S);
  for (size_t i = 0; i < S; ++i) {
    z[i] = {x[i], x[i + S]};
  }
  lbcrypto::DiscreteFourierTransform::FFTSpecial(z, M);
  return z;
}

int main(int argc, char **argv) {
  size_t samples = argc > 1 ? std::stoul(argv[1]) : 2000;
  PKEConfig config;
  config.N = 2048;
  config.M = 4096;
  CryptoEngine engine(config); // initializes the FFT tables for M
  const size_t n = config.N, S = n / 2;
  const double s2 = 1e10; // f's constant coefficient (s = 1e5)
  const double amp = 0.2; // f = s2 (1 + amp Re x): x + x^* = x - x^(n-1)
  lbcrypto::Field2n f(n, Format::COEFFICIENT, true);
  f[0] = s2;
  f[1] = s2 * amp / 2;
  f[n - 1] = -s2 * amp / 2;
  lbcrypto::Field2n c(n, Format::COEFFICIENT, true);
  std::vector<double> fc(n);
  for (size_t i = 0; i < n; ++i) {
    fc[i] = f[i].real();
  }
  std::vector<std::complex<double>> fSlots = Slots(fc, config.M);
  DCRTPoly::DggType dgg(config.sigma);
  std::vector<double> var(S, 0.0);
  for (size_t t = 0; t < samples; ++t) {
    auto q =
        lbcrypto::LatticeGaussSampUtility<DCRTPoly>::ZSampleF(f, c, dgg, n);
    std::vector<double> x(n);
    for (size_t i = 0; i < n; ++i) {
      x[i] = static_cast<double>((*q)(i, 0));
    }
    std::vector<std::complex<double>> y = Slots(x, config.M);
    for (size_t k = 0; k < S; ++k) {
      var[k] += std::norm(y[k]);
    }
  }
  // slot variance / (n s2) against f's slot value / s2
  double sx = 0, sy = 0, sxx = 0, sxy = 0;
  for (size_t k = 0; k < S; ++k) {
    double xk = fSlots[k].real() / s2;
    double yk = var[k] / (samples * n * s2);
    sx += xk;
    sy += yk;
    sxx += xk * xk;
    sxy += xk * yk;
  }
  double mx = sx / S, my = sy / S;
  double slope = (sxy / S - mx * my) / (sxx / S - mx * mx);
  std::cout << "n = " << n << ", samples = " << samples
            << ": f's slot values / s^2 range around " << mx
            << "; slot variance / (n s^2) mean " << my
            << "; slope on f's slot value " << slope
            << " (1: honoured, 0: constant coefficient only)" << std::endl;
  return 0;
}
