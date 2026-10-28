// Tracing (paper §6, DECISIONS.md A14-A15): expected watermarks, scores, the
// offsets' distribution and the per-trace accusation threshold.
#include "test_util.hpp"

#include <omp.h>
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
  // They are centered (D_{Lambda, s} is centered at 0, A15): the mean of a
  // component over the users' 6N coefficients is <u, g> / sqrt(6N) for the
  // unit vector u = 1 / sqrt(6N), and <u, g> is sub-Gaussian with parameter
  // s, so |mean| < s sqrt(2 ln(2 l / 1e-7)) / sqrt(6N) with probability
  // >= 1 - 1e-7 over all l components (F9)
  {
    double worstMean = 0;
    for (size_t c = 0; c < width; ++c) {
      double sum = 0, count = 0;
      for (const UserSecretKey &usk : users) {
        for (double x : Centered(usk.s_i(c, 0) - msk.s(c, 0))) {
          sum += x;
          ++count;
        }
      }
      worstMean =
          std::max(worstMean, std::fabs(sum / count) * std::sqrt(count));
    }
    double meanBound = s * std::sqrt(2 * std::log(2.0 * width / kCheckFailure));
    Check(worstMean < meanBound,
          "every component of the offsets is centered (sqrt(n) |mean| " +
              Sci(worstMean) + ", bound " + Sci(meanBound) + ")");
  }
  Check(s == lbcrypto::SPECTRAL_BOUND(config.N, width - 2, config.base) &&
            s > 6.8e6 && s < 7.0e6,
        "OffsetSigma is OpenFHE's SPECTRAL_BOUND(N, l - 2, base), ~6.9e6 at "
        "N = 2048 (" +
            Sci(s) + ")");

  // TraceDeviation is the parameter of an innocent TraceScores(v), for
  // any v: over fresh records, innocent z = S_j / TraceDeviation(v) has
  // standard deviation 1, for the leaked residual and for an unrelated random
  // residual alike. A wrong h (a missing factor 2, the wrong Delta) would
  // show up here.
  //
  // Given the record and the residual v, an innocent's z = <h, g_j> /
  // (s ||h||) is N(0, 1) (g_j Gaussian with parameter s, independent of v),
  // but the same users are scored in every record, so the z's of one user
  // are correlated through the cosines of the records' h vectors: sum z^2 =
  // sum_j sum_i lambda_ji chi^2_1, lambda_j the eigenvalues of that user's
  // Gram matrix of unit h vectors. Two h vectors of different records have
  // mean cosine 1 / (2(l + 1)) = 1/18 if their residuals are leaks of the
  // same user (slot k of h is Re(y_k) conj(e1_k), y_k = <e1_k, g_L,k>, and
  // E[Re(y) conj(e1)] = sigma^2 g_L / 2), and 0 otherwise, with a
  // fluctuation E[cos^2] ~ l / (2 (N/2) (l + 1)^2) = 5e-5. The leaker
  // rotates through the 6 users, so each user is innocent in 25 records
  // (5 leakers x 5 records): its 50 h vectors (leak and random) have
  // sum lambda = 50 and sum lambda^2 <= 50 + 5 * 5 * 4 / 18^2 (same leaker)
  // + 50 * 49 * 1e-3 (fluctuations, 20x the estimate) = 52.8. Matching two
  // moments (Satterthwaite), sum z^2 / 300 ~ chi^2_nu / nu with nu = 2 *
  // 300^2 / (2 * 6 * 52.8) = 284; the eigenvalues all lie within ~1.2 of 1,
  // where that approximation's tails are accurate (F9).
  //
  // The concentrated residual (4 values, as after rounding whole-number
  // originals, A15 "Why"; the bound does not assume a spread residual) uses
  // slots 4r..4r+3 in record r: slot k of a decoded watermark depends on g
  // only through g evaluated at zeta^(5^k), and those evaluations are
  // orthogonal projections of g for different k, so the 30 records' h
  // vectors are exactly orthogonal and the 150 innocent z's independent:
  // sum z^2 ~ chi^2_150. (With the same 4 slots in every record the 30
  // records reused 64 projections of each g, and the check failed by chance
  // ~4e-5 per run.)
  std::cout << "[+] Per-trace deviation (TraceDeviation)" << std::endl;
  const size_t kRecords = 30;
  std::normal_distribution<double> unit(0.0, 1.0);
  double zSq = 0, zSqConcentrated = 0;
  size_t zCount = 0, zCountConcentrated = 0;
  for (size_t r = 0; r < kRecords; ++r) {
    const size_t rLeaker = r % users.size();
    auto [rCt, rRecord] = engine.EncryptSignal(pk, coords);
    std::vector<double> random(slots);
    for (double &v : random) {
      v = unit(rng);
    }
    std::vector<double> rLeak =
        Sub(engine.DecryptSignal(users[rLeaker], rCt), coords);
    for (const std::vector<double> &v : {rLeak, random}) {
      double dev = engine.TraceDeviation(v, rRecord);
      std::vector<double> scores = engine.TraceScores(v, rRecord, users, msk);
      for (size_t j = 0; j < users.size(); ++j) {
        if (j != rLeaker) {
          zSq += scores[j] * scores[j] / (dev * dev);
          ++zCount;
        }
      }
    }
    std::vector<double> concentrated(slots, 0.0);
    std::copy(rLeak.begin() + 4 * r, rLeak.begin() + 4 * r + 4,
              concentrated.begin() + 4 * r);
    double devC = engine.TraceDeviation(concentrated, rRecord);
    std::vector<double> scoresC =
        engine.TraceScores(concentrated, rRecord, users, msk);
    for (size_t j = 0; j < users.size(); ++j) {
      if (j != rLeaker) {
        zSqConcentrated += scoresC[j] * scoresC[j] / (devC * devC);
        ++zCountConcentrated;
      }
    }
  }
  double zStd = std::sqrt(zSq / zCount);
  Window windowZ = ChiSquareStdWindow(284);
  std::cout << "    innocent S / TraceDeviation: std " << zStd << " over "
            << zCount << " scores (window " << windowZ.lo << " to "
            << windowZ.hi << ")" << std::endl;
  Check(zCount == 300 && windowZ.Contains(zStd),
        "innocent scores divided by TraceDeviation have standard deviation 1");
  double zStdC = std::sqrt(zSqConcentrated / zCountConcentrated);
  Window windowZC = ChiSquareStdWindow(zCountConcentrated);
  std::cout << "    concentrated residual: std " << zStdC << " over "
            << zCountConcentrated << " scores (window " << windowZC.lo << " to "
            << windowZC.hi << ")" << std::endl;
  Check(zCountConcentrated == 150 && windowZC.Contains(zStdC),
        "for a residual on 4 values, innocent S / TraceDeviation also has "
        "standard deviation 1");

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

  // The a-priori estimate predicts the per-trace threshold of a clean leak,
  // cross-block terms included. The values at slot k of the B_k blocks are
  // decrypted with the same g evaluated at zeta^(5^k), so their h vectors
  // have the positive mean cosine 1 / (2(l + 1)) (see above): D^2 grows by
  // the factor f = 1 + sum_k B_k (B_k - 1) / (2 (l + 1) M) (CrossBlockFactor,
  // DECISIONS.md A14): f = 1.077 here (300 slots in 3 blocks, 724 in 2).
  // Around the estimate, D^2 is a ratio of sums over M slots of w_k^2
  // sigma(e1)-energies, whose relative std is below sqrt(3.3 / M) ~ 3.7%
  // here (measured: 1.4%), so 5.33 z gives 20% (F9)
  double l = static_cast<double>(engine.Width());
  auto crossFactor = [&](size_t length) {
    double pairs = 0;
    for (size_t k = 0; k < slots; ++k) {
      double b = static_cast<double>(length / slots + (k < length % slots));
      pairs += b * (b - 1);
    }
    return 1 + pairs / (2 * (l + 1) * static_cast<double>(length));
  };
  const double fM = crossFactor(M);
  Check(std::fabs(engine.CrossBlockFactor(M) / fM - 1) < 1e-12,
        "CrossBlockFactor counts the pairs of blocks per slot (" + Sci(fM) +
            ")");
  double estimate = engine.AccusationThreshold(M, users.size(), eps, 1);
  std::cout << "    a-priori estimate " << estimate << " (per-trace " << tau
            << "; cross-block factor f = " << fM << ")" << std::endl;
  Check(std::fabs(estimate / tau - 1) < TwoSidedZ() * std::sqrt(3.3 / M),
        "AccusationThreshold estimates the per-trace threshold of a clean "
        "leak of several blocks");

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
  Check(ThrowsInvalid([&, &rec = sigRecord] {
          engine.TraceThreshold(std::vector<double>(M - 1, 0.1), rec, 3, 1e-6);
        }) &&
            ThrowsInvalid([&, &rec = sigRecord] {
              engine.TraceThreshold(std::vector<double>(M, 0.0), rec, 3, 1e-6);
            }),
        "TraceThreshold rejects a residual of the wrong length and a zero one");
  {
    // A record whose length does not match its block count (N/2 values in
    // 3 blocks) is rejected by every tracing function
    ldw::SignalRecord shortRecord{slots, sigRecord.blocks};
    std::vector<double> r(slots, 0.1);
    Check(ThrowsInvalid(
              [&] { engine.TraceScores(r, shortRecord, users, msk); }) &&
              ThrowsInvalid([&] { engine.TraceDeviation(r, shortRecord); }) &&
              ThrowsInvalid(
                  [&] { engine.TraceThreshold(r, shortRecord, 3, 1e-6); }),
          "a record whose length does not match its block count is rejected "
          "by TraceScores, TraceDeviation and TraceThreshold");
  }

  // The score's definition (A14, Eqs 6-8 as corrected): S_j =
  // <w, w_exp,j> / <w, w>, computed independently from ExpectedWatermark
  std::cout << "[+] Score and deviation identities" << std::endl;
  {
    bool same = true;
    for (size_t j = 0; j < users.size(); ++j) {
      double direct =
          Dot(sigLeak, engine.ExpectedWatermark(sigRecord, users[j], msk)) /
          Dot(sigLeak, sigLeak);
      same = same && std::fabs(single[j] - direct) <=
                         1e-12 * std::max(1.0, std::fabs(direct));
    }
    Check(same, "TraceScores = <w, ExpectedWatermark> / <w, w> for every "
                "user");
    std::vector<UserSecretKey> reversed(users.rbegin(), users.rend());
    std::vector<double> back =
        engine.TraceScores(sigLeak, sigRecord, reversed, msk);
    Check(engine.TraceScores(sigLeak, sigRecord, {}, msk).empty() &&
              std::equal(back.begin(), back.end(), single.rbegin()),
          "scores come in the users' order; no users give no scores");
  }
  {
    // Scaling the residual by alpha scales the scores by 1/alpha and the
    // deviation by 1/|alpha| (A15 "Any vector"), so the accusation decision
    // is unchanged for alpha > 0
    double dev = engine.TraceDeviation(sigLeak, sigRecord);
    bool scaled = true;
    for (double alpha : {3.7, -2.0}) {
      std::vector<double> v(sigLeak);
      for (double &x : v) {
        x *= alpha;
      }
      std::vector<double> sv = engine.TraceScores(v, sigRecord, users, msk);
      for (size_t j = 0; j < users.size(); ++j) {
        scaled = scaled && std::fabs(sv[j] * alpha - single[j]) <=
                               1e-12 * std::max(1.0, std::fabs(single[j]));
      }
      scaled = scaled && std::fabs(engine.TraceDeviation(v, sigRecord) *
                                       std::fabs(alpha) / dev -
                                   1) < 1e-12;
    }
    Check(scaled, "TraceScores(alpha w) = TraceScores(w) / alpha and "
                  "TraceDeviation(alpha w) = TraceDeviation(w) / |alpha|");
    // Independent of Delta (A14 "Why"): an engine with twice the scale
    // decodes the same keys and record to half the watermark, and the leak
    // it would see is half as large; scores and deviation are unchanged
    PKEConfig doubled = config;
    doubled.scale = 2 * config.scale;
    CryptoEngine twice(doubled);
    std::vector<double> half(sigLeak);
    for (double &x : half) {
      x /= 2;
    }
    std::vector<double> s2 = twice.TraceScores(half, sigRecord, users, msk);
    bool invariant =
        std::fabs(twice.TraceDeviation(half, sigRecord) / dev - 1) < 1e-12;
    for (size_t j = 0; j < users.size(); ++j) {
      invariant = invariant && std::fabs(s2[j] - single[j]) <=
                                   1e-12 * std::max(1.0, std::fabs(single[j]));
    }
    Check(invariant, "scores and deviation do not depend on Delta");
  }
  {
    // The a-priori estimate's closed form (A15) and its input checks
    double expected =
        std::sqrt(2 * std::log(6 / 1e-6)) * std::sqrt((1 + 1 / l) * 4 / 1000.0);
    Check(std::fabs(engine.AccusationThreshold(1000, 6, 1e-6, 4) / expected -
                    1) < 1e-12,
          "AccusationThreshold = sqrt(2 ln(n/eps)) sqrt((1 + 1/l) cMax / M) "
          "on one block");
    // B full blocks: f = 1 + (B - 1) / (2 (l + 1)), in the estimate as sqrt(f)
    bool blocksOk = engine.CrossBlockFactor(0) == 1.0 &&
                    engine.CrossBlockFactor(slots) == 1.0;
    for (size_t B : {2, 3, 5}) {
      double f = 1 + (B - 1.0) / (2 * (l + 1));
      double M = static_cast<double>(B * slots);
      double want = std::sqrt(2 * std::log(6 / 1e-6)) *
                    std::sqrt((1 + 1 / l) * f * 4 / M);
      blocksOk =
          blocksOk &&
          std::fabs(engine.CrossBlockFactor(B * slots) / f - 1) < 1e-12 &&
          std::fabs(engine.AccusationThreshold(B * slots, 6, 1e-6, 4) / want -
                    1) < 1e-12;
    }
    Check(blocksOk, "on B full blocks, CrossBlockFactor = 1 + (B - 1) / "
                    "(2 (l + 1)) and the estimate grows by its square root");
    Check(
        ThrowsInvalid([&] { engine.AccusationThreshold(0, 6, 1e-6, 1); }) &&
            ThrowsInvalid(
                [&] { engine.AccusationThreshold(100, 0, 1e-6, 1); }) &&
            ThrowsInvalid(
                [&] { engine.AccusationThreshold(100, 6, 1e-6, 0); }) &&
            ThrowsInvalid(
                [&] { engine.AccusationThreshold(100, 6, 0.0, 1); }) &&
            ThrowsInvalid([&] { engine.AccusationThreshold(100, 6, 1.0, 1); }),
        "AccusationThreshold rejects M, n or cMax = 0 and epsilon outside "
        "(0, 1)");
  }
  {
    // Untraceable (A15): two values. With w_k = tau_k Z_k given e1 (slots
    // independent), D^2 = sum tau^4 Z^2 / (sum tau^2 Z^2)^2 >= 1 / sum Z^2
    // (Cauchy-Schwarz), so the threshold is below 1 only if a chi-square
    // with 2 degrees of freedom exceeds 2 ln(n / eps): probability eps / n
    // (F9)
    std::vector<double> two{100.0, 200.0};
    auto [twoCt, twoRecord] = engine.EncryptSignal(pk, two);
    std::vector<double> twoLeak =
        Sub(engine.DecryptSignal(users[leaker], twoCt), two);
    double twoTau =
        engine.TraceThreshold(twoLeak, twoRecord, users.size(), kCheckFailure);
    Check(twoTau > 1, "a leak of 2 values has a threshold above 1 (" +
                          Sci(twoTau) + "): untraceable");
  }
  {
    // Added noise (A15 "Why"): the deviation narrows with the noise. For a
    // leak w plus independent noise n of variance v, with sigma^2 = <w,w>/M
    // and v = <n,n>/M measured, D ~ sigma sqrt((sigma^2 (1 + 1/l) f + v)/M)
    // / (sigma^2 + v): evaluation/common.py's single-block formula with the
    // leak's part times the cross-block factor f (above; the noise has no
    // cross-block terms, being independent of g), here a 0.8% correction.
    // D's relative std is at most (1/2) sqrt(3.6/M) + sqrt(2.4/M) (delta
    // method on its numerator sum w_k^2 E_k, with E_k the chi-square slot
    // energies, and denominator sum w_k^2), so 5.33 times that is the bound
    // (F9). The leaker's score
    // is (A + B) / (A + 2B + C), A = <w,w>, B = <n,w>, C = <n,n>; given w,
    // B ~ N(0, v_true A), so |B| < 5.33 sqrt(v_true A) except with
    // probability 1e-7, which bounds the score around A / (A + C)
    std::mt19937_64 noiseRng(9);
    double sigma2 = Dot(sigLeak, sigLeak) / M;
    double noiseStd = 2 * std::sqrt(sigma2);
    std::normal_distribution<double> noiseDist(0.0, noiseStd);
    std::vector<double> noisy(sigLeak);
    std::vector<double> noise(M);
    for (size_t i = 0; i < M; ++i) {
      noise[i] = noiseDist(noiseRng);
      noisy[i] += noise[i];
    }
    double v = Dot(noise, noise) / M;
    double predicted = std::sqrt(sigma2) *
                       std::sqrt((sigma2 * (1 + 1 / l) * fM + v) / M) /
                       (sigma2 + v);
    double devNoisy = engine.TraceDeviation(noisy, sigRecord);
    double tolDev =
        TwoSidedZ() * (0.5 * std::sqrt(3.6 / M) + std::sqrt(2.4 / M));
    std::cout << "    noise std " << noiseStd << ": D = " << devNoisy
              << ", predicted " << predicted << " (tolerance " << 100 * tolDev
              << "%; clean D " << engine.TraceDeviation(sigLeak, sigRecord)
              << ")" << std::endl;
    Check(std::fabs(devNoisy / predicted - 1) < tolDev,
          "with added noise the deviation narrows as predicted");
    double A = Dot(sigLeak, sigLeak), C = Dot(noise, noise);
    double b = TwoSidedZ() * noiseStd * std::sqrt(A);
    double lo = std::min((A + b) / (A + 2 * b + C), (A - b) / (A - 2 * b + C));
    double hi = std::max((A + b) / (A + 2 * b + C), (A - b) / (A - 2 * b + C));
    double leakerScore =
        engine.TraceScores(noisy, sigRecord, {users[leaker]}, msk)[0];
    Check(leakerScore > lo && leakerScore < hi,
          "the leaker's score is sigma^2 / (sigma^2 + v) (" + Sci(leakerScore) +
              ", predicted " + Sci(A / (A + C)) + ")");
  }

  // TraceDeviation's closed form (A15) against a brute-force s ||L^T w|| /
  // <w, w> on a tiny ring (N = 256): L applied to every basis offset e_{c,t}
  // through ExpectedWatermark (g = s_i - s with s = 0), h_{c,t} =
  // <w, L e_{c,t}>. Deterministic up to rounding. With several blocks every
  // block is decrypted with the same offset, so h sums over the blocks and
  // the cross terms between blocks count (the closed form before c031353
  // summed per-block norms and was off by ~1% at 200 values)
  std::cout << "[+] TraceDeviation closed form (brute force, N = 256)"
            << std::endl;
  {
    PKEConfig tinyConfig = config;
    tinyConfig.N = 256;
    tinyConfig.M = 512;
    CryptoEngine tiny(tinyConfig);
    auto [tinyPk, tinyMsk] = tiny.Setup();
    const size_t tl = tiny.Width();
    auto params = tiny.GetRingParams();
    auto zero = [params]() {
      return lbcrypto::DCRTPoly(params, Format::EVALUATION, true);
    };
    ldw::MasterSecretKey zeroMsk{
        lbcrypto::Matrix<lbcrypto::DCRTPoly>(zero, tl, 1), tinyMsk.T};
    auto bruteDeviation = [&](const std::vector<double> &w,
                              const ldw::SignalRecord &rec) {
      double hNormSq = 0;
      for (size_t c = 0; c < tl; ++c) {
        for (size_t t = 0; t < tinyConfig.N; ++t) {
          lbcrypto::DCRTPoly basis(params, Format::COEFFICIENT, true);
          auto tower = basis.GetElementAtIndex(0);
          tower[t] = 1;
          basis.SetElementAtIndex(0, std::move(tower));
          basis.SetFormat(Format::EVALUATION);
          lbcrypto::Matrix<lbcrypto::DCRTPoly> g(zero, tl, 1);
          g(c, 0) = basis;
          double h =
              Dot(w, tiny.ExpectedWatermark(rec, UserSecretKey{g}, zeroMsk));
          hNormSq += h * h;
        }
      }
      return tiny.OffsetSigma() * std::sqrt(hNormSq) / Dot(w, w);
    };
    std::normal_distribution<double> wDist(0.0, 1.0);
    int threads = omp_get_max_threads();
    omp_set_num_threads(1);
    for (size_t length : {size_t{100}, size_t{200}}) {
      auto rec =
          tiny.EncryptSignal(tinyPk, std::vector<double>(length, 1.0)).second;
      std::vector<double> w(length);
      for (double &x : w) {
        x = wDist(rng);
      }
      double closed = tiny.TraceDeviation(w, rec);
      double brute = bruteDeviation(w, rec);
      std::string blocks = std::to_string(rec.blocks.size()) +
                           (rec.blocks.size() == 1 ? " block" : " blocks");
      std::cout << "    " << length << " values (" << blocks
                << "): closed form " << closed << ", brute force " << brute
                << std::endl;
      Check(std::fabs(closed / brute - 1) < 1e-9,
            "TraceDeviation matches s ||L^T w|| / <w, w> for " +
                std::to_string(length) + " values (" + blocks + ")");
    }
    omp_set_num_threads(threads);
  }
  return Finish("tracing");
}
