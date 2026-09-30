#include "engine.hpp"
#include <cmath>
#include <iostream>
#include <vector>

using namespace lbcrypto;
using ldw::CryptoEngine;
using ldw::PKEConfig;
using ldw::UserSecretKey;

static int failures = 0;

static void Check(bool ok, const std::string &what) {
  std::cout << (ok ? "    [PASS] " : "    [FAIL] ") << what << std::endl;
  if (!ok) {
    ++failures;
  }
}

static double Dot(const std::vector<double> &x, const std::vector<double> &y) {
  double acc = 0;
  for (size_t j = 0; j < x.size(); ++j) {
    acc += x[j] * y[j];
  }
  return acc;
}

// Residual noise w_i = DecryptSignal(s_i, ct) - pt
static std::vector<double> Watermark(const std::vector<double> &signal,
                                     const std::vector<int64_t> &pt) {
  std::vector<double> w(signal.size());
  for (size_t j = 0; j < w.size(); ++j) {
    w[j] = signal[j] - static_cast<double>(pt[j]);
  }
  return w;
}

int main() {
  std::cout << "=================================================="
            << std::endl;
  std::cout << "       CryptoEngine Verification & Test Run       "
            << std::endl;
  std::cout << "=================================================="
            << std::endl;

  // 1. Initialize Engine with a small ring for fast test execution
  PKEConfig config;
  config.N = 2048;
  config.M = 2 * config.N;
  // Key-path regime (Eq 4): Delta must dwarf the user noise <e1, g_i> (~1e10 at
  // N=2048) so rounding recovers pt exactly
  config.scale = 1e12;

  std::cout << "[+] Initializing CryptoEngine (N = " << config.N
            << ", q = " << config.bitSize << "-bit prime)..." << std::endl;
  CryptoEngine engine(config);

  // 2. Setup and two users' keys
  auto [pk, msk] = engine.Setup();
  std::cout << "[+] Setup: public matrix 'a' is " << pk.a.GetRows() << " x "
            << pk.a.GetCols() << std::endl;
  UserSecretKey usk1 = engine.UserKeyGen(pk, msk);
  UserSecretKey usk2 = engine.UserKeyGen(pk, msk);

  // 3. Plaintext pt(X) = 42 + 7*X - 100*X^2 (negative coefficient exercises
  // centering)
  std::vector<int64_t> coeffs(config.N, 0);
  coeffs[0] = 42;
  coeffs[1] = 7;
  coeffs[2] = -100;

  DCRTPoly pt(engine.GetRingParams(), Format::COEFFICIENT, true);
  NativePoly nativePt = pt.GetElementAtIndex(0);
  int64_t q = static_cast<int64_t>(nativePt.GetModulus().ConvertToInt());
  for (size_t j = 0; j < coeffs.size(); ++j) {
    nativePt[j] = static_cast<uint64_t>((coeffs[j] % q + q) % q);
  }
  pt.SetElementAtIndex(0, nativePt);

  ldw::Ciphertext ct = engine.Encrypt(pk, pt);

  // 4. Key path: rounding recovers pt exactly for every user
  std::cout << "[+] Key path (DecryptKey, Eq 4)" << std::endl;
  Check(engine.DecryptKey(usk1, ct) == pt, "user 1 recovers pt exactly");
  Check(engine.DecryptKey(usk2, ct) == pt, "user 2 recovers pt exactly");

  // 5. Signal path: pt + w_i with a small, non-zero, user-specific w_i
  std::cout << "[+] Signal path (DecryptSignal, Eq 5)" << std::endl;
  std::vector<double> w1 = Watermark(engine.DecryptSignal(usk1, ct), coeffs);
  std::vector<double> w2 = Watermark(engine.DecryptSignal(usk2, ct), coeffs);

  double norm1 = std::sqrt(Dot(w1, w1));
  double norm2 = std::sqrt(Dot(w2, w2));
  double maxAbs = 0;
  for (size_t j = 0; j < w1.size(); ++j) {
    maxAbs = std::max({maxAbs, std::fabs(w1[j]), std::fabs(w2[j])});
  }
  // Normalized cross-correlation; independent Gaussian offsets give ~1/sqrt(N)
  double corr = Dot(w1, w2) / (norm1 * norm2);

  std::cout << "    rms(w1) = " << norm1 / std::sqrt(config.N)
            << ", rms(w2) = " << norm2 / std::sqrt(config.N)
            << ", max|w| = " << maxAbs << ", corr(w1, w2) = " << corr
            << std::endl;

  Check(norm1 > 0 && norm2 > 0, "watermark is non-zero");
  Check(maxAbs < 0.5, "watermark stays below the rounding threshold");
  Check(std::fabs(corr) < 0.1,
        "watermarks of different users are uncorrelated");

  if (failures == 0) {
    std::cout << "\n[SUCCESS] All engine checks passed." << std::endl;
    return 0;
  }
  std::cerr << "\n[FAILURE] " << failures << " check(s) failed." << std::endl;
  return 1;
}
