// Configuration (DECISIONS.md A4-A6, A10): invalid PKEConfig fields are
// rejected, and CalibrateScale returns the Delta for the target sigma_w.
#include "test_util.hpp"

int main() {
  std::cout << "[config]" << std::endl;
  PKEConfig config = SmallConfig();
  // 10. Config validation
  std::cout << "[+] Config validation" << std::endl;
  auto rejects = [](auto mutate) {
    PKEConfig bad;
    bad.N = 2048;
    bad.M = 4096;
    mutate(bad);
    return ThrowsInvalid([&] { CryptoEngine e(bad); });
  };
  Check(rejects([](PKEConfig &c) { c.M = 2048; }), "M != 2N is rejected");
  Check(rejects([](PKEConfig &c) {
          c.N = 3000;
          c.M = 6000;
        }),
        "N not a power of two is rejected");
  Check(rejects([](PKEConfig &c) { c.numTowers = 2; }),
        "numTowers != 1 is rejected");
  Check(rejects([](PKEConfig &c) { c.bitSize = 61; }),
        "bitSize above MAX_MODULUS_SIZE is rejected");
  Check(rejects([](PKEConfig &c) { c.base = 1000; }),
        "a base that is not a power of two is rejected");
  Check(rejects([](PKEConfig &c) { c.sigma = 0; }), "sigma <= 0 is rejected");
  Check(rejects([](PKEConfig &c) { c.balanced = true; }),
        "balanced = true is rejected");
  Check(rejects([](PKEConfig &c) { c.scale = 0; }), "scale <= 0 is rejected");

  // 11. CalibrateScale: the returned Delta yields sigma_w ~ target on fresh
  // keys and ciphertexts
  std::cout << "[+] CalibrateScale" << std::endl;
  PKEConfig calibrated = config;
  calibrated.scale = CryptoEngine::CalibrateScale(config);
  CryptoEngine calEngine(calibrated);
  auto [calPk, calMsk] = calEngine.Setup();
  UserSecretKey calUser = calEngine.UserKeyGen(calPk, calMsk);
  std::vector<double> calW = calEngine.ExpectedWatermark(
      calEngine.Encrypt(calPk, {}).second, calUser, calMsk);
  double calSigma = std::sqrt(Dot(calW, calW) / calW.size());
  std::cout << "    calibrated Delta = " << calibrated.scale
            << ", sigma_w = " << calSigma << " pt" << std::endl;
  Check(calSigma > 0.045 && calSigma < 0.055,
        "calibrated Delta gives sigma_w within 10% of 0.05 pt");
  return Finish("config");
}
