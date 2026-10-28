// Gadget-sampler probe: the k x k covariance of the digit vector z that
// OpenFHE's GaussSampGqArbBase returns, against the c^2 I that GaussSamp's
// perturbation assumes (c = (base + 1) SIGMA). A deviation there leaves a
// slot-dependent covariance in the first two offset components, R z (see
// README.md, "Offset probe"). Build like offset_probe.cpp.
// Run: build/gadget_probe [calls]

#include "engine.hpp"

#include <iostream>
#include <vector>

#include "lattice/dgsampling.h"

using namespace ldw;
using lbcrypto::DCRTPoly;

int main(int argc, char **argv) {
  size_t calls = argc > 1 ? std::stoul(argv[1]) : 20;
  PKEConfig config; // production defaults
  CryptoEngine engine(config);
  auto params = engine.GetRingParams();
  const size_t n = config.N;
  const int64_t base = config.base;
  const size_t k = engine.Width() - 2;
  const double c = (base + 1) * lbcrypto::SIGMA;
  auto modulus = params->GetModulus();
  DCRTPoly::DggType dgg(config.sigma);
  // a random syndrome (the zero syndrome gives the same distribution up to
  // the centre; a uniform one exercises the digits)
  DCRTPoly::DugType dug;
  std::vector<double> cov(k * k, 0.0), mean(k, 0.0);
  double count = 0;
  for (size_t t = 0; t < calls; ++t) {
    DCRTPoly u(dug, params, Format::COEFFICIENT);
    lbcrypto::Matrix<int64_t> z([]() { return 0; }, k, n);
    lbcrypto::LatticeGaussSampUtility<DCRTPoly>::GaussSampGqArbBase(
        u, c, k, modulus, base, dgg, &z);
    // Two samples for the same syndrome: z - z2 has covariance 2 Sigma_z,
    // whatever the syndrome's centre
    lbcrypto::Matrix<int64_t> z2([]() { return 0; }, k, n);
    lbcrypto::LatticeGaussSampUtility<DCRTPoly>::GaussSampGqArbBase(
        u, c, k, modulus, base, dgg, &z2);
    for (size_t j = 0; j < n; ++j) {
      for (size_t a = 0; a < k; ++a) {
        double da = static_cast<double>(z(a, j) - z2(a, j));
        mean[a] += da;
        for (size_t b = 0; b < k; ++b) {
          double db = static_cast<double>(z(b, j) - z2(b, j));
          cov[a * k + b] += da * db;
        }
      }
      count += 1;
    }
  }
  // z - z2 has covariance 2 Sigma_z
  std::cout << "k = " << k << ", base = " << base << ", c = " << c
            << ", samples = " << count << std::endl;
  std::cout << "Sigma_z / c^2 (from half the covariance of z - z2):"
            << std::endl;
  for (size_t a = 0; a < k; ++a) {
    std::cout << "  ";
    for (size_t b = 0; b < k; ++b) {
      std::cout << cov[a * k + b] / (2 * count * c * c) << " ";
    }
    std::cout << std::endl;
  }
  return 0;
}
