// Statistics at production parameters (slow tier, DECISIONS.md F8, F9): over
// several fresh records, the watermark's size is sigma_w = 0.05 pt, innocent
// scores spread as sqrt((1 + 1/l)/M) and, divided by the per-trace
// TraceDeviation, as 1 with a tail inside the sub-Gaussian bound (A15), and
// the leaker scores 1. Every bound is
// derived for a false-failure probability of kCheckFailure.
#include "test_util.hpp"

#include <random>

int main() {
  std::cout << "[statistics]" << std::endl;
  CryptoEngine engine; // production defaults, N = 2^15
  auto [pk, msk] = engine.Setup();
  const size_t kUsers = 24, kRecords = 30;
  std::vector<UserSecretKey> users;
  for (size_t j = 0; j < kUsers; ++j) {
    users.push_back(engine.UserKeyGen(pk, msk));
  }
  const double z = TwoSidedZ();
  const double kurt = SlotKurtosis(engine.Width());
  const size_t M = engine.SlotCount();

  std::mt19937 rng(11);
  std::uniform_real_distribution<double> page(0, 842);
  double wSq = 0, wCount = 0, innocentSq = 0, innocentCount = 0;
  double worstLeaker = 0, zSq = 0, zMax = 0;
  for (size_t r = 0; r < kRecords; ++r) {
    std::vector<double> layout(M);
    for (double &v : layout) {
      v = page(rng);
    }
    auto [ct, record] = engine.EncryptSignal(pk, layout);
    // Rotate the leaker through the users
    const size_t leaker = r % kUsers;
    std::vector<double> residual =
        Sub(engine.DecryptSignal(users[leaker], ct), layout);
    wSq += Dot(residual, residual);
    wCount += residual.size();
    std::vector<double> scores =
        engine.TraceScores(residual, record, users, msk);
    double dev = engine.TraceDeviation(residual, record);
    for (size_t j = 0; j < kUsers; ++j) {
      if (j == leaker) {
        worstLeaker = std::max(worstLeaker, std::fabs(scores[j] - 1));
      } else {
        innocentSq += scores[j] * scores[j];
        innocentCount += 1;
        zSq += scores[j] * scores[j] / (dev * dev);
        zMax = std::max(zMax, scores[j] / dev);
      }
    }
  }

  // 1. sigma_w: the default Delta was calibrated to 0.05 pt within 1%; the
  // sample std over kRecords * M slots adds RelStdOfSampleStd
  std::cout << "[+] Watermark size over " << kRecords << " records"
            << std::endl;
  double sigma = std::sqrt(wSq / wCount);
  double tolSigma = 0.01 + z * RelStdOfSampleStd(wCount, kurt);
  std::cout << "    sigma_w = " << sigma << " pt (tolerance " << 100 * tolSigma
            << "%)" << std::endl;
  Check(std::fabs(sigma / 0.05 - 1) < tolSigma,
        "sigma_w = 0.05 pt within the calibration and sampling bound");

  // 2. Innocent spread: S_j ~ N(0, (1 + 1/l)/M) (A14, TODO.md "Rigorous
  // accusation threshold"); the sample std over the innocent scores varies by
  // RelStdOfSampleStd(count, 3)
  std::cout << "[+] Innocent spread over " << innocentCount << " scores"
            << std::endl;
  double model = std::sqrt((1 + 1.0 / engine.Width()) / M);
  double spread = std::sqrt(innocentSq / innocentCount);
  double tolSpread = z * RelStdOfSampleStd(innocentCount, 3.0);
  std::cout << "    innocent std = " << spread
            << ", model sqrt((1 + 1/l)/M) = " << model << " (tolerance "
            << 100 * tolSpread << "%)" << std::endl;
  Check(std::fabs(spread / model - 1) < tolSpread,
        "innocent scores spread as sqrt((1 + 1/l)/M)");

  // 3. Per trace (A15): innocent z = S_j / TraceDeviation has std 1, and its
  // largest value stays below the sub-Gaussian bound: P(any z > t) <=
  // count * exp(-t^2 / 2), so t = sqrt(2 ln(count / kCheckFailure))
  std::cout << "[+] Per-trace deviation" << std::endl;
  double zStd = std::sqrt(zSq / innocentCount);
  double tolZ = z * RelStdOfSampleStd(innocentCount, 3.0);
  double zBound = std::sqrt(2 * std::log(innocentCount / kCheckFailure));
  std::cout << "    innocent S / TraceDeviation: std " << zStd << " (tolerance "
            << 100 * tolZ << "%), max " << zMax << " (bound " << zBound << ")"
            << std::endl;
  Check(std::fabs(zStd - 1) < tolZ,
        "innocent scores divided by TraceDeviation have standard deviation 1");
  Check(zMax < zBound, "the largest innocent z stays inside the bound");

  // 4. The leaker's score is 1 up to e_sys/Delta (~1e-6)
  std::cout << "[+] Leaker scores" << std::endl;
  std::cout << "    worst |S_leaker - 1| = " << worstLeaker << std::endl;
  Check(worstLeaker < 1e-3, "every leaker scores 1");
  return Finish("statistics");
}
