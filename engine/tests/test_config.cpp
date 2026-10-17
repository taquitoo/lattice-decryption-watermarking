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
  // keys and ciphertexts. CalibrateScale measures one record of N/2 slots, and
  // the check averages kRecords more, so the ratio's relative spread is
  // sqrt(r_cal^2 + r_test^2) with r = RelStdOfSampleStd(slots, kurtosis); the
  // bound is TwoSidedZ() of that (F9: about +-14% here; the old fixed 10% was
  // a 2.9-sigma bound and failed about once in 200 runs)
  std::cout << "[+] CalibrateScale" << std::endl;
  PKEConfig calibrated = config;
  calibrated.scale = CryptoEngine::CalibrateScale(config);
  CryptoEngine calEngine(calibrated);
  auto [calPk, calMsk] = calEngine.Setup();
  UserSecretKey calUser = calEngine.UserKeyGen(calPk, calMsk);
  const int kRecords = 8;
  double sumSq = 0, count = 0;
  for (int r = 0; r < kRecords; ++r) {
    std::vector<double> w = calEngine.ExpectedWatermark(
        calEngine.Encrypt(calPk, {}).second, calUser, calMsk);
    sumSq += Dot(w, w);
    count += w.size();
  }
  double calSigma = std::sqrt(sumSq / count);
  double slots = static_cast<double>(calEngine.SlotCount());
  double kurt = SlotKurtosis(calEngine.Width());
  double rCal = RelStdOfSampleStd(slots, kurt);
  double rTest = RelStdOfSampleStd(slots * kRecords, kurt);
  double tolerance = TwoSidedZ() * std::sqrt(rCal * rCal + rTest * rTest);
  std::cout << "    calibrated Delta = " << calibrated.scale
            << ", sigma_w = " << calSigma << " pt (tolerance "
            << 100 * tolerance << "%)" << std::endl;
  Check(std::fabs(calSigma / 0.05 - 1) < tolerance,
        "calibrated Delta gives sigma_w = 0.05 pt within the derived bound");
  Check(ThrowsInvalid([&] { CryptoEngine::CalibrateScale(config, 0.0); }) &&
            ThrowsInvalid([&] { CryptoEngine::CalibrateScale(config, -0.05); }),
        "CalibrateScale rejects a target sigma that is not positive");
  return Finish("config");
}
