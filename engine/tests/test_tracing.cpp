// Tracing (paper §6, DECISIONS.md A14-A15): expected watermarks, scores and
// the accusation threshold.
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

  // 4. Tracing (Sec 6.1): the leaked residual matches the leaker's expected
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

  // 9. TraceScores + AccusationThreshold (Sec 6.1, 6.3): a single leaker and
  // an averaging coalition are both caught, nobody else is accused
  std::cout << "[+] Tracing API (TraceScores, AccusationThreshold)"
            << std::endl;
  size_t M = longCoords.size();
  double tau = CryptoEngine::AccusationThreshold(M, users.size(), 1e-6, 3);
  auto accused = [&](const std::vector<double> &scores) {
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
  std::cout << "    threshold = " << tau << "; single leaker score "
            << single[leaker] << ", max innocent "
            << maxInnocent(single, {leaker}) << std::endl;
  Check(accused(single) == std::vector<size_t>{leaker},
        "a single leaker is the only user accused");

  std::vector<size_t> coalition{0, 2, 4};
  std::vector<double> averaged(M, 0.0);
  for (size_t j : coalition) {
    std::vector<double> copy = engine.DecryptSignal(users[j], sigCt);
    for (size_t i = 0; i < M; ++i) {
      averaged[i] += copy[i] / coalition.size();
    }
  }
  std::vector<double> colluded =
      engine.TraceScores(Sub(averaged, longCoords), sigRecord, users, msk);
  std::cout << "    coalition scores " << colluded[0] << ", " << colluded[2]
            << ", " << colluded[4] << "; max innocent "
            << maxInnocent(colluded, coalition) << std::endl;
  Check(accused(colluded) == coalition,
        "every member of an averaging coalition of 3 is accused, nobody else");
  Check(ThrowsInvalid([&, &rec = sigRecord] {
          engine.TraceScores(std::vector<double>(M - 1, 0.1), rec, users, msk);
        }),
        "TraceScores rejects a residual of the wrong length");
  Check(ThrowsInvalid([&, &rec = sigRecord] {
          engine.TraceScores(std::vector<double>(M, 0.0), rec, users, msk);
        }),
        "TraceScores rejects a zero residual (a copy with no watermark)");
  return Finish("tracing");
}
