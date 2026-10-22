// Tracing (paper §6, DECISIONS.md A14-A15): expected watermarks, scores, the
// offsets' distribution and the per-trace accusation threshold.
#include "test_util.hpp"

#include <random>
int main() {
  std::cout << "[tracing]" << std::endl;
  PKEConfig config = SmallConfig();
  CryptoEngine engine(config);
  size_t slots = engine.SlotCount();
  auto [pk, msk] = engine.Setup();
  std::vector<UserSecretKey> users;
  for (int i = 0; i < 6; ++i) {
    users.push_back(engine.UserKeyGen(pk, msk));
  }
  std::mt19937_64 rng(42);
  std::uniform_real_distribution<double> coordDist(0.0, 842.0);
  size_t leaker = 1;
  // A one-block signal and a 2.3-block signal, as in test_scheme
  std::vector<double> coords(slots);
  for (double &c : coords) {
    c = coordDist(rng);
  }
  auto [ct, record] = engine.Encrypt(pk, coords);
  std::vector<double> w1 = Sub(engine.DecryptSignal(users[0], ct), coords);
  std::vector<double> longCoords(2 * slots + 300);
  for (double &c : longCoords) {
    c = coordDist(rng);
  }
  auto [sigCt, sigRecord] = engine.EncryptSignal(pk, longCoords);
  std::vector<double> sigLeak =
      Sub(engine.DecryptSignal(users[leaker], sigCt), longCoords);

  // Tracing (Sec 6.1): the leaked residual matches the leaker's expected
  // watermark, and the correlation score singles out the leaker
  std::cout << "[+] Tracing (ExpectedWatermark, Eqs 6-8)" << std::endl;
  std::vector<double> exp1 = engine.ExpectedWatermark(record, users[0], msk);
  double matchErr = MaxAbs(Sub(w1, exp1));
  Check(matchErr < 1e-4,
        "residual equals user 1's expected watermark (max diff " +
            Sci(matchErr) + ")");

  std::vector<double> leak =
      Sub(engine.DecryptSignal(users[leaker], ct), coords);
  size_t best = 0;
  double bestScore = -1e300;
  for (size_t j = 0; j < users.size(); ++j) {
    double score = Dot(leak, engine.ExpectedWatermark(record, users[j], msk)) /
                   Dot(leak, leak);
    std::cout << "    normalized score S_" << j + 1 << " = " << score
              << std::endl;
    if (score > bestScore) {
      bestScore = score;
      best = j;
    }
  }
  Check(best == leaker, "tracing identifies the leaking user");

  // The offsets g_i = s_i - s, on which the per-trace bound rests (A15):
  // every coefficient has standard deviation OffsetSigma(). One check over
  // all l components: each sample std (6 users x N coefficients, kurtosis 3
  // for a Gaussian) within the z for kCheckFailure / l.
  std::cout << "[+] Offsets (OffsetSigma)" << std::endl;
  const double s = engine.OffsetSigma();
  const size_t width = engine.Width();
  double worstRel = 0;
  for (size_t c = 0; c < width; ++c) {
    double sumSq = 0;
    size_t count = 0;
    for (const UserSecretKey &usk : users) {
      lbcrypto::DCRTPoly g = usk.s_i(c, 0) - msk.s(c, 0);
      g.SetFormat(Format::COEFFICIENT);
      const auto &poly = g.GetElementAtIndex(0);
      uint64_t q = poly.GetModulus().ConvertToInt();
      for (size_t i = 0; i < config.N; ++i) {
        uint64_t v = poly[i].ConvertToInt();
        double x =
            v > q / 2 ? -static_cast<double>(q - v) : static_cast<double>(v);
        sumSq += x * x;
        ++count;
      }
    }
    worstRel = std::max(worstRel, std::fabs(std::sqrt(sumSq / count) / s - 1));
  }
  double tolOffsets = TwoSidedZ(kCheckFailure / width) *
                      RelStdOfSampleStd(users.size() * config.N, 3.0);
  std::cout << "    s = " << s << ", worst component std off by "
            << 100 * worstRel << "% (tolerance " << 100 * tolOffsets << "%)"
            << std::endl;
  Check(worstRel < tolOffsets,
        "every component of the offsets has standard deviation OffsetSigma");

  // TraceDeviation is the parameter of an innocent TraceScores(v), for
  // any v: over fresh records, innocent z = S_j / TraceDeviation(v) has
  // standard deviation 1, for the leaked residual and for an unrelated random
  // residual alike. Scores of the same users in different records are
  // practically independent (their h vectors are nearly orthogonal in
  // l * N dimensions). A wrong h (a missing factor 2, the wrong Delta) would
  // show up here.
  std::cout << "[+] Per-trace deviation (TraceDeviation)" << std::endl;
  const size_t kRecords = 30;
  std::normal_distribution<double> unit(0.0, 1.0);
  double zSq = 0;
  size_t zCount = 0;
  for (size_t r = 0; r < kRecords; ++r) {
    auto [rCt, rRecord] = engine.EncryptSignal(pk, coords);
    std::vector<double> random(slots);
    for (double &v : random) {
      v = unit(rng);
    }
    for (const std::vector<double> &v :
         {Sub(engine.DecryptSignal(users[leaker], rCt), coords), random}) {
      double dev = engine.TraceDeviation(v, rRecord);
      std::vector<double> scores = engine.TraceScores(v, rRecord, users, msk);
      for (size_t j = 0; j < users.size(); ++j) {
        if (j != leaker) {
          zSq += scores[j] * scores[j] / (dev * dev);
          ++zCount;
        }
      }
    }
  }
  double zStd = std::sqrt(zSq / zCount);
  double tolZ = TwoSidedZ() * RelStdOfSampleStd(zCount, 3.0);
  std::cout << "    innocent S / TraceDeviation: std " << zStd << " over "
            << zCount << " scores (tolerance " << 100 * tolZ << "%)"
            << std::endl;
  Check(std::fabs(zStd - 1) < tolZ,
        "innocent scores divided by TraceDeviation have standard deviation 1");

  // TraceScores + TraceThreshold (Sec 6.1, 6.3): a single leaker and an
  // averaging coalition are both caught, nobody else is accused. Each
  // "nobody else" fails with probability at most epsilon = kCheckFailure:
  // that is the bound itself.
  std::cout << "[+] Tracing API (TraceScores, TraceThreshold)" << std::endl;
  size_t M = longCoords.size();
  const double eps = kCheckFailure;
  auto accused = [&](const std::vector<double> &scores, double tau) {
    std::vector<size_t> ids;
    for (size_t j = 0; j < scores.size(); ++j) {
      if (scores[j] > tau) {
        ids.push_back(j);
      }
    }
    return ids;
  };
  auto maxInnocent = [&](const std::vector<double> &scores,
                         const std::vector<size_t> &guilty) {
    double m = -1e300;
    for (size_t j = 0; j < scores.size(); ++j) {
      if (std::find(guilty.begin(), guilty.end(), j) == guilty.end()) {
        m = std::max(m, scores[j]);
      }
    }
    return m;
  };

  std::vector<double> single =
      engine.TraceScores(sigLeak, sigRecord, users, msk);
  double tau = engine.TraceThreshold(sigLeak, sigRecord, users.size(), eps);
  std::cout << "    threshold = " << tau << "; single leaker score "
            << single[leaker] << ", max innocent "
            << maxInnocent(single, {leaker}) << std::endl;
  Check(accused(single, tau) == std::vector<size_t>{leaker},
        "a single leaker is the only user accused");
  // Not statistical: the leaker's residual is its own watermark up to
  // e_sys / Delta (~1e-6), so its normalized score is 1 (A14)
  Check(std::fabs(single[leaker] - 1) < 1e-3, "the leaker scores 1");
  double zEps = std::sqrt(2 * std::log(users.size() / eps));
  Check(std::fabs(tau / (engine.TraceDeviation(sigLeak, sigRecord) * zEps) -
                  1) < 1e-12,
        "TraceThreshold = TraceDeviation * sqrt(2 ln(n / epsilon))");

  // The a-priori estimate predicts the per-trace threshold of a clean leak:
  // D^2 is a ratio of sums over M slots of w_k^2 sigma(e1)-energies, whose
  // relative std is below sqrt(3.3 / M) ~ 4% here, so 5.33 z gives < 21%
  double estimate = engine.AccusationThreshold(M, users.size(), eps, 1);
  std::cout << "    a-priori estimate " << estimate << " (per-trace " << tau
            << ")" << std::endl;
  Check(std::fabs(estimate / tau - 1) < 0.25,
        "AccusationThreshold estimates the per-trace threshold of a clean "
        "leak");

  std::vector<size_t> coalition{0, 2, 4};
  std::vector<double> averaged(M, 0.0);
  for (size_t j : coalition) {
    std::vector<double> copy = engine.DecryptSignal(users[j], sigCt);
    for (size_t i = 0; i < M; ++i) {
      averaged[i] += copy[i] / coalition.size();
    }
  }
  std::vector<double> avgResidual = Sub(averaged, longCoords);
  std::vector<double> colluded =
      engine.TraceScores(avgResidual, sigRecord, users, msk);
  double tauAvg =
      engine.TraceThreshold(avgResidual, sigRecord, users.size(), eps);
  std::cout << "    coalition threshold " << tauAvg << ", scores "
            << colluded[0] << ", " << colluded[2] << ", " << colluded[4]
            << "; max innocent " << maxInnocent(colluded, coalition)
            << std::endl;
  Check(accused(colluded, tauAvg) == coalition,
        "every member of an averaging coalition of 3 is accused, nobody else");
  // For an exact average the members' scores sum to c, up to e_sys / Delta
  // (A14): a deterministic identity, which a wrong normalization would break
  Check(std::fabs(colluded[0] + colluded[2] + colluded[4] - 3) < 1e-3,
        "the members' scores sum to the coalition size");

  Check(ThrowsInvalid([&, &rec = sigRecord] {
          engine.TraceScores(std::vector<double>(M - 1, 0.1), rec, users, msk);
        }),
        "TraceScores rejects a residual of the wrong length");
  Check(ThrowsInvalid([&, &rec = sigRecord] {
          engine.TraceScores(std::vector<double>(M, 0.0), rec, users, msk);
        }),
        "TraceScores rejects a zero residual (a copy with no watermark)");
  Check(ThrowsInvalid([&, &rec = sigRecord] {
          engine.TraceDeviation(std::vector<double>(M - 1, 0.1), rec);
        }),
        "TraceDeviation rejects a residual of the wrong length");
  Check(ThrowsInvalid([&, &rec = sigRecord] {
          engine.TraceDeviation(std::vector<double>(M, 0.0), rec);
        }),
        "TraceDeviation rejects a zero residual");
  Check(ThrowsInvalid([&, &rec = sigRecord] {
          engine.TraceThreshold(sigLeak, rec, 0, 1e-6);
        }) &&
            ThrowsInvalid([&, &rec = sigRecord] {
              engine.TraceThreshold(sigLeak, rec, 3, 0.0);
            }) &&
            ThrowsInvalid([&, &rec = sigRecord] {
              engine.TraceThreshold(sigLeak, rec, 3, 1.0);
            }),
        "TraceThreshold rejects n = 0 and epsilon outside (0, 1)");
  return Finish("tracing");
}
