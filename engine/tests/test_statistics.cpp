// Statistics at production parameters (slow tier, DECISIONS.md F8, F9): over
// several fresh records, the watermark's size is sigma_w = 0.05 pt, innocent
// scores spread as sqrt((1 + 1/l)/M) and, divided by the per-trace
// TraceDeviation, as 1 with a tail inside the sub-Gaussian bound (A15), and
// the leaker scores 1. Every bound is
// derived for a false-failure probability of kCheckFailure.
#include "test_util.hpp"

#include "lattice/dgsampling.h"
#include "math/dftransform.h"

#include <complex>
#include <random>

namespace {

// Slot values of a polynomial at scale 1, as CryptoEngine::Embed computes them
std::vector<std::complex<double>> SlotsOf(const lbcrypto::DCRTPoly &poly,
                                          uint32_t M) {
  std::vector<double> x = Centered(poly);
  size_t S = x.size() / 2;
  std::vector<std::complex<double>> z(S);
  for (size_t i = 0; i < S; ++i) {
    z[i] = {x[i], x[i + S]};
  }
  lbcrypto::DiscreteFourierTransform::FFTSpecial(z, M);
  return z;
}

struct Slope {
  double slope, se;
};

// Least-squares slope of y on x, with its standard error from the residuals
Slope FitSlope(const std::vector<double> &y, const std::vector<double> &x) {
  size_t n = y.size();
  double mx = 0, my = 0;
  for (size_t k = 0; k < n; ++k) {
    mx += x[k];
    my += y[k];
  }
  mx /= n;
  my /= n;
  double sxx = 0, sxy = 0;
  for (size_t k = 0; k < n; ++k) {
    sxx += (x[k] - mx) * (x[k] - mx);
    sxy += (x[k] - mx) * (y[k] - my);
  }
  double b = sxy / sxx, rss = 0;
  for (size_t k = 0; k < n; ++k) {
    double r = y[k] - my - b * (x[k] - mx);
    rss += r * r;
  }
  return {b, std::sqrt(rss / double(n - 2) / sxx)};
}

} // namespace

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
  double tailCount = 0, tailExpected = 0, tailSpread = 0, kurtSum = 0;
  double estimateRatio = 0;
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
    // Per record: its slot std, kurtosis, count beyond 0.15 pt (Eq 12) and
    // the tail the scale mixture predicts at its own std
    double m2 = 0, m4 = 0;
    for (double w : residual) {
      m2 += w * w;
      m4 += w * w * w * w;
      tailCount += std::fabs(w) > 0.15;
    }
    m2 /= M;
    m4 /= M;
    kurtSum += m4 / (m2 * m2);
    double sigmaR = std::sqrt(m2);
    tailExpected += M * SlotTail(0.15, sigmaR, engine.Width());
    // How far the expected tail moves when sigmaR is off by its own sampling
    // error (RelStdOfSampleStd over M slots)
    double dSigma = RelStdOfSampleStd(M, kurt) * sigmaR;
    tailSpread +=
        std::pow(M * (SlotTail(0.15, sigmaR + dSigma, engine.Width()) -
                      SlotTail(0.15, sigmaR, engine.Width())),
                 2);
    std::vector<double> scores =
        engine.TraceScores(residual, record, users, msk);
    double dev = engine.TraceDeviation(residual, record);
    estimateRatio +=
        engine.AccusationThreshold(M, kUsers, kCheckFailure, 1) /
        engine.TraceThreshold(residual, record, kUsers, kCheckFailure);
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

  // 2. Innocent spread: S_j ~ N(0, (1 + 1/l)/M) (A14, A15). Given the
  // records, S_j = D_r z_j with D_r = TraceDeviation of record r and z_j ~
  // N(0, 1), so spread / model = A B with A = sqrt(mean_r D_r^2) / model and
  // B the D_r^2-weighted sample std of the innocent z's (weights equal
  // within a few %, which lowers nu by < 0.1%). Records r and r + 24
  // share a leaker, whose h vectors have mean cosine 1/18 (test_tracing), and
  // h vectors of other records fluctuate around orthogonal (E[cos^2] ~ 3e-6
  // at N/2 = 16,384 slots): each user's 30 h vectors have sum lambda^2 <=
  // 30 + 6 * 2 / 18^2 + 30 * 29 * 1e-4 = 30.13, so (Satterthwaite) B^2 ~
  // chi^2_nu / nu with nu = 690 * 30 / 30.13 > 680. A: D_r has relative std
  // below sqrt(3.3/M) per record (check 7), so A is 1 within z(5e-8)
  // sqrt(3.3/M/30), its Jensen bias O(1/M). Each factor fails with
  // probability 5e-8 (2.5e-8 per side for B), F9
  std::cout << "[+] Innocent spread over " << innocentCount << " scores"
            << std::endl;
  double model = std::sqrt((1 + 1.0 / engine.Width()) / M);
  double spread = std::sqrt(innocentSq / innocentCount);
  Window windowB = ChiSquareStdWindow(680, kCheckFailure / 4);
  double tolA = TwoSidedZ(kCheckFailure / 2) * std::sqrt(3.3 / M / kRecords);
  Window windowSpread{windowB.lo * (1 - tolA), windowB.hi * (1 + tolA)};
  std::cout << "    innocent std = " << spread
            << ", model sqrt((1 + 1/l)/M) = " << model << " (ratio window "
            << windowSpread.lo << " to " << windowSpread.hi << ")" << std::endl;
  Check(innocentCount == 690 && windowSpread.Contains(spread / model),
        "innocent scores spread as sqrt((1 + 1/l)/M)");

  // 3. Per trace (A15): innocent z = S_j / TraceDeviation has std 1 (B^2 ~
  // chi^2_680 / 680 at most, as above), and its largest value stays below
  // the sub-Gaussian bound: P(any z > t) <= count * exp(-t^2 / 2), so t =
  // sqrt(2 ln(count / kCheckFailure)) (a union bound: dependence does not
  // matter)
  std::cout << "[+] Per-trace deviation" << std::endl;
  double zStd = std::sqrt(zSq / innocentCount);
  Window windowZ = ChiSquareStdWindow(680);
  double zBound = std::sqrt(2 * std::log(innocentCount / kCheckFailure));
  std::cout << "    innocent S / TraceDeviation: std " << zStd << " (window "
            << windowZ.lo << " to " << windowZ.hi << "), max " << zMax
            << " (bound " << zBound << ")" << std::endl;
  Check(windowZ.Contains(zStd),
        "innocent scores divided by TraceDeviation have standard deviation 1");
  Check(zMax < zBound, "the largest innocent z stays inside the bound");

  // 4. The leaker's score is 1 up to e_sys/Delta (~1e-6)
  std::cout << "[+] Leaker scores" << std::endl;
  std::cout << "    worst |S_leaker - 1| = " << worstLeaker << std::endl;
  Check(worstLeaker < 1e-3, "every leaker scores 1");
  // 5. Eq 12's envelope: the slots beyond 0.15 pt (3 sigma_w) follow the
  // scale-mixture tail (about 0.5%, not the Gaussian 0.27%). Their count is
  // a sum of independent Bernoullis (slots are independent of each other:
  // each depends on e1 and g only through their evaluations at its own
  // root; the leaker shared by records r and r + 24 adds about 0.4% to the
  // count's variance), so within z sqrt(expected) of the
  // expectation, plus the effect of each
  // record's std being estimated (tailSpread, added in quadrature)
  std::cout << "[+] Watermark tail and kurtosis" << std::endl;
  double tailTol = z * std::sqrt(tailExpected + tailSpread);
  std::cout << "    beyond 0.15 pt: " << tailCount << " slots, expected "
            << tailExpected << " (tolerance " << tailTol << ")" << std::endl;
  Check(std::fabs(tailCount - tailExpected) < tailTol,
        "the slots beyond 0.15 pt follow the scale-mixture tail");
  // 6. Slot kurtosis 3(1 + 1/l) (PAPER_CORRECTIONS.md 11): the sample
  // kurtosis of n slots has variance (mu8 - mu4^2 - 4 k (mu6 - mu4) +
  // 4 k^2 (mu4 - 1)) / n (delta method) with the mixture's moments mu_2r =
  // (2r - 1)!! E[v^r], E[v^r] = l (l + 1) ... (l + r - 1) / l^r; the mean of
  // kRecords independent per-record kurtoses has that over kRecords
  double l = static_cast<double>(engine.Width());
  double ev3 = (l + 1) * (l + 2) / (l * l);
  double ev4 = (l + 1) * (l + 2) * (l + 3) / (l * l * l);
  double mu4 = kurt, mu6 = 15 * ev3, mu8 = 105 * ev4;
  double varK =
      (mu8 - mu4 * mu4 - 4 * kurt * (mu6 - mu4) + 4 * kurt * kurt * (mu4 - 1)) /
      M;
  double kurtMean = kurtSum / kRecords;
  double kurtTol = z * std::sqrt(varK / kRecords);
  std::cout << "    kurtosis " << kurtMean << ", model " << kurt
            << " (tolerance " << kurtTol << ")" << std::endl;
  Check(std::fabs(kurtMean - kurt) < kurtTol,
        "the slot kurtosis is 3(1 + 1/l)");

  // 7. The a-priori AccusationThreshold estimates the per-trace threshold
  // of a clean leak: D has relative std below sqrt(3.3/M) per record (as in
  // test_tracing), so the mean ratio over kRecords is within z of that over
  // sqrt(kRecords) (its Jensen bias is O(1/M), negligible)
  double ratio = estimateRatio / kRecords;
  double ratioTol = z * std::sqrt(3.3 / M / kRecords);
  std::cout << "[+] A-priori estimate: mean ratio to the per-trace threshold "
            << ratio << " (tolerance " << 100 * ratioTol << "%)" << std::endl;
  Check(std::fabs(ratio - 1) < ratioTol,
        "AccusationThreshold matches the per-trace threshold at production");

  // 8. The default Delta is CalibrateScale's result (A10): within its 1%
  // calibration plus the spread of one new calibration (one record of
  // N/2 slots and one user's l N offset coefficients)
  double recalibrated = CryptoEngine::CalibrateScale(ldw::PKEConfig());
  double rCal = RelStdOfSampleStd(M, kurt);
  double rOffset = RelStdOfSampleStd(l * 2 * M, 3.0);
  double calTol = 0.01 + z * std::sqrt(rCal * rCal + rOffset * rOffset);
  std::cout << "[+] Calibration: Delta = " << recalibrated << " (default "
            << ldw::PKEConfig().scale << ", tolerance " << 100 * calTol << "%)"
            << std::endl;
  Check(std::fabs(recalibrated / ldw::PKEConfig().scale - 1) < calTol,
        "CalibrateScale at production reproduces the default Delta");
  // Per-slot covariance of the offsets (Fable review 1, §4.4; THREAT_MODEL
  // trust assumptions, TODO.md "OpenFHE sampler"). Pooled over slots every
  // offset component has spread OffsetSigma (test_tracing), but OpenFHE 1.5.1's
  // GaussSamp is not spherical slot by slot: in components 0 and 1, where the
  // trapdoor R = [e; r] enters through R z, slot k's variance follows R's,
  // Var y0_k / (N s^2) - 1 = x_k - mean(x) with x_k = c^2 sum_j
  // |sigma_k(e_j)|^2 / s^2 (likewise y1 with r), slope 1 (2026-10-28 at
  // production). This pins that behaviour, so an OpenFHE upgrade or a sampler
  // patch that changes it fails here rather than silently: components 0 and 1
  // have slope 1 and the control components 2 and 3 slope 0. If the sampler is
  // fixed, both slopes become 0: update this check, A15 and THREAT_MODEL.md
  // together. Bound: the slope's estimate over 1,024 slots is Gaussian with the
  // standard error estimated from the residuals (1,022 degrees of freedom), so
  // each of the four windows +-z se (z for kCheckFailure / 4) fails with
  // probability below kCheckFailure / 4. Measured at 400 users: slopes 1.01
  // and 0.99 (se 0.07), controls -0.07 and -0.06.
  std::cout << "[+] Per-slot offset covariance (OpenFHE's GaussSamp, N = 2048)"
            << std::endl;
  {
    PKEConfig small = SmallConfig();
    CryptoEngine smallEngine(small);
    auto [spk, smsk] = smallEngine.Setup();
    const size_t users = 400, N = small.N, S = N / 2;
    const double s = smallEngine.OffsetSigma();
    const double c = (small.base + 1) * lbcrypto::SIGMA; // GaussSamp's c
    std::vector<double> ee(S, 0.0), rr(S, 0.0);
    for (size_t j = 0; j < smsk.T.m_e.GetCols(); ++j) {
      auto e = SlotsOf(smsk.T.m_e(0, j), small.M);
      auto r = SlotsOf(smsk.T.m_r(0, j), small.M);
      for (size_t k = 0; k < S; ++k) {
        ee[k] += std::norm(e[k]) * c * c / (s * s);
        rr[k] += std::norm(r[k]) * c * c / (s * s);
      }
    }
    std::vector<std::vector<double>> var(4, std::vector<double>(S, 0.0));
    for (size_t u = 0; u < users; ++u) {
      UserSecretKey usk = smallEngine.UserKeyGen(spk, smsk);
      for (size_t comp = 0; comp < 4; ++comp) {
        auto y = SlotsOf(usk.s_i(comp, 0) - smsk.s(comp, 0), small.M);
        for (size_t k = 0; k < S; ++k) {
          var[comp][k] += std::norm(y[k]) / (users * N * s * s);
        }
      }
    }
    double z = TwoSidedZ(kCheckFailure / 4);
    Slope f0 = FitSlope(var[0], ee), f1 = FitSlope(var[1], rr);
    Slope f2 = FitSlope(var[2], ee), f3 = FitSlope(var[3], rr);
    std::cout << "    slopes: component 0 on |e|^2 " << f0.slope << " +- "
              << f0.se << ", component 1 on |r|^2 " << f1.slope << " +- "
              << f1.se << "; controls " << f2.slope << ", " << f3.slope
              << std::endl;
    Check(std::fabs(f0.slope - 1) < z * f0.se &&
              std::fabs(f1.slope - 1) < z * f1.se,
          "components 0 and 1 follow the trapdoor slot by slot with slope 1 "
          "(OpenFHE 1.5.1's known deviation, unchanged)");
    Check(std::fabs(f2.slope) < z * f2.se && std::fabs(f3.slope) < z * f3.se,
          "components 2 and 3 do not follow the trapdoor (slope 0)");
  }

  return Finish("statistics");
}
