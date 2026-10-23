// Configuration (DECISIONS.md A4-A6, A10): invalid PKEConfig fields are
// rejected, and CalibrateScale returns the Delta for the target sigma_w.
#include "test_util.hpp"

int main() {
  std::cout << "[config]" << std::endl;
  PKEConfig config = SmallConfig();
  // Config validation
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

  // Every edge of each rule: bitSize must be in (log2 M, 60] (log2 M = 12
  // here), the base a power of two >= 2, sigma and scale positive. bitSize
  // 13 passes validation but has no prime q = 1 (mod 4096) (its only
  // candidate is M + 1 = 4097 = 17 * 241), so the constructor turns OpenFHE's
  // prime-search failure into invalid_argument naming it (A24); 14 is the
  // smallest that builds a ring
  auto accepts = [](auto mutate) {
    PKEConfig good;
    good.N = 2048;
    good.M = 4096;
    mutate(good);
    try {
      CryptoEngine e(good);
    } catch (const std::exception &) {
      return false;
    }
    return true;
  };
  Check(rejects([](PKEConfig &c) { c.bitSize = 12; }) &&
            accepts([](PKEConfig &c) { c.bitSize = 14; }) &&
            accepts([](PKEConfig &c) { c.bitSize = 60; }),
        "bitSize = log2(M) is rejected; log2(M) + 2 and 60 are accepted");
  {
    PKEConfig noPrime;
    noPrime.N = 2048;
    noPrime.M = 4096;
    noPrime.bitSize = 13;
    std::string message;
    try {
      CryptoEngine e(noPrime);
    } catch (const std::invalid_argument &e) {
      message = e.what();
    } catch (const std::exception &) {
    }
    Check(message.find("no prime") != std::string::npos &&
              message.find("bitSize = 13") != std::string::npos,
          "bitSize = log2(M) + 1 (no NTT-friendly prime) is invalid_argument "
          "saying there is no prime");
  }
  Check(rejects([](PKEConfig &c) { c.base = 0; }) &&
            rejects([](PKEConfig &c) { c.base = 1; }) &&
            rejects([](PKEConfig &c) { c.base = -1024; }) &&
            accepts([](PKEConfig &c) { c.base = 2; }),
        "base 0, 1 and -1024 are rejected, base 2 is accepted");
  Check(rejects([](PKEConfig &c) { c.sigma = -3.19; }) &&
            rejects([](PKEConfig &c) { c.scale = -1; }),
        "a negative sigma or scale is rejected");

  // The defaults are the production parameters (DECISIONS.md A4-A6, A10)
  PKEConfig defaults;
  Check(defaults.N == 32768 && defaults.M == 65536 && defaults.numTowers == 1 &&
            defaults.bitSize == 58 && defaults.base == 1024 &&
            defaults.sigma == 3.19 && !defaults.balanced &&
            defaults.scale == 1.136e14,
        "PKEConfig defaults: N 2^15, one 58-bit tower, base 2^10, sigma "
        "3.19, not balanced, scale 1.136e14");

  // q is one prime of bitSize bits, below 2^64, in a single tower, and
  // Params() reports the configuration and that q (A4, A17)
  {
    CryptoEngine small(config);
    ldw::EngineParams p = small.Params();
    lbcrypto::NativeInteger q(p.q);
    Check(small.GetRingParams()->GetParams().size() == 1 &&
              small.GetRingParams()->GetModulus().ConvertToInt() == p.q &&
              q.GetMSB() == config.bitSize &&
              lbcrypto::MillerRabinPrimalityTest(q),
          "q is a single " + std::to_string(config.bitSize) +
              "-bit prime (one tower, below 2^64)");
    Check(p.N == config.N && p.base == config.base && p.sigma == config.sigma &&
              p.scale == config.scale,
          "Params() reports N, base, sigma and Delta of the configuration");
  }

  // CalibrateScale: the returned Delta yields sigma_w ~ target on fresh
  // keys and ciphertexts. CalibrateScale measures one record of N/2 slots for
  // one user, and the check averages kRecords more, each with its own user:
  // given g a slot's variance V_k is fixed across records (relative spread
  // 1/sqrt(l) over k), so reusing one user would leave a 1/(n l) term in the
  // relative variance that more records do not reduce. With a fresh user per
  // record all slots are independent with kurtosis kappa = SlotKurtosis(l).
  // A mean of n such squared slots is close to chi^2_nu / nu with nu =
  // 2n / (kappa - 1) (two moments matched), so (calSigma / 0.05)^2, the
  // check's mean square over the calibration's, is F(nu_test, nu_cal) with
  // nu_test = 2 * 8,192 / 2.375 and nu_cal = 2 * 1,024 / 2.375. The window
  // takes its quantiles at 5e-8 per side (F9): 0.877 to 1.152. A symmetric
  // delta-method window (+-13.6%) put 7e-7 in the upper tail, because the
  // denominator is a single chi^2_862; a saddlepoint with the exact slot
  // distribution gives 5.7e-7 there, so the F approximation errs on the
  // safe side
  std::cout << "[+] CalibrateScale" << std::endl;
  PKEConfig calibrated = config;
  calibrated.scale = CryptoEngine::CalibrateScale(config);
  CryptoEngine calEngine(calibrated);
  auto [calPk, calMsk] = calEngine.Setup();
  const int kRecords = 8;
  double sumSq = 0, count = 0;
  for (int r = 0; r < kRecords; ++r) {
    UserSecretKey calUser = calEngine.UserKeyGen(calPk, calMsk);
    std::vector<double> w = calEngine.ExpectedWatermark(
        calEngine.Encrypt(calPk, {}).second, calUser, calMsk);
    sumSq += Dot(w, w);
    count += w.size();
  }
  double calSigma = std::sqrt(sumSq / count);
  double slots = static_cast<double>(calEngine.SlotCount());
  double kurt = SlotKurtosis(calEngine.Width());
  double rCal = RelStdOfSampleStd(slots, kurt);
  double nuCal = 2 * slots / (kurt - 1);
  Window calWindow = FStdWindow(nuCal * kRecords, nuCal);
  std::cout << "    calibrated Delta = " << calibrated.scale
            << ", sigma_w = " << calSigma << " pt (window "
            << 0.05 * calWindow.lo << " to " << 0.05 * calWindow.hi << ")"
            << std::endl;
  Check(calWindow.Contains(calSigma / 0.05),
        "calibrated Delta gives sigma_w = 0.05 pt within the derived bound");
  // The corrected Eq 13 (PAPER_CORRECTIONS.md 19): sigma_w =
  // N sqrt(l/2) sigma_err s / Delta, so Delta = N sqrt(l/2) sigma s / 0.05.
  // It is the expectation of what CalibrateScale measures, so they agree
  // within the calibration's own spread (rCal, one record of N/2 slots) and
  // that of the user's offset variance (l N Gaussian coefficients)
  {
    double l = static_cast<double>(calEngine.Width());
    double s = calEngine.OffsetSigma();
    double closedForm = config.N * std::sqrt(l / 2) * config.sigma * s / 0.05;
    double rOffset = RelStdOfSampleStd(l * config.N, 3.0);
    double tolForm = TwoSidedZ() * std::sqrt(rCal * rCal + rOffset * rOffset);
    double printedEq13 =
        std::sqrt(config.N * (l - 2)) * config.sigma * s / 0.05;
    std::cout << "    Eq 13 corrected: Delta = " << closedForm
              << " (calibrated " << calibrated.scale << ", tolerance "
              << 100 * tolForm << "%); as printed: " << printedEq13
              << std::endl;
    Check(std::fabs(calibrated.scale / closedForm - 1) < tolForm &&
              std::fabs(calibrated.scale / printedEq13 - 1) > 10 * tolForm,
          "the corrected Eq 13 closed form matches the calibrated Delta, the "
          "printed one does not");
  }

  // CalibrateScale ignores config.scale: two calls with scales 1e-3 and 1e20
  // are two independent one-record measurements, so their ratio squared is
  // F(nu_cal, nu_cal) (as above); window at 5e-8 per side: 0.834 to 1.200
  // (F9; the symmetric +-18.1% put 5.2e-7 in the upper tail)
  {
    PKEConfig tiny = config, huge = config;
    tiny.scale = 1e-3;
    huge.scale = 1e20;
    double ratio =
        CryptoEngine::CalibrateScale(tiny) / CryptoEngine::CalibrateScale(huge);
    Window ratioWindow = FStdWindow(nuCal, nuCal);
    std::cout << "    two calibrations: ratio " << ratio << " (window "
              << ratioWindow.lo << " to " << ratioWindow.hi << ")" << std::endl;
    Check(ratioWindow.Contains(ratio), "CalibrateScale ignores config.scale");
    PKEConfig bad = config;
    bad.M = 2048;
    Check(ThrowsInvalid([&] { CryptoEngine::CalibrateScale(bad); }),
          "CalibrateScale rejects an invalid configuration");
  }

  // The watermark scales exactly as 1/Delta (what CalibrateScale relies on):
  // the same keys and record decoded by an engine with twice the scale give
  // exactly half the expected watermark (C++ objects carry no parameters)
  {
    PKEConfig doubled = calibrated;
    doubled.scale = 2 * calibrated.scale;
    CryptoEngine twice(doubled);
    UserSecretKey calUser = calEngine.UserKeyGen(calPk, calMsk);
    ldw::EncryptionRecord rec = calEngine.Encrypt(calPk, {}).second;
    std::vector<double> w1 = calEngine.ExpectedWatermark(rec, calUser, calMsk);
    std::vector<double> w2 = twice.ExpectedWatermark(rec, calUser, calMsk);
    bool halved = true;
    for (size_t i = 0; i < w1.size(); ++i) {
      halved = halved && std::fabs(w2[i] - w1[i] / 2) <=
                             1e-12 * std::fabs(w1[i]) + 1e-300;
    }
    Check(halved, "the watermark scales exactly as 1/Delta");
  }
  Check(ThrowsInvalid([&] { CryptoEngine::CalibrateScale(config, 0.0); }) &&
            ThrowsInvalid([&] { CryptoEngine::CalibrateScale(config, -0.05); }),
        "CalibrateScale rejects a target sigma that is not positive");
  return Finish("config");
}
