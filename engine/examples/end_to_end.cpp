// End-to-end use of the engine: provision users, broadcast a key and a layout
// signal, decrypt as a user, trace a leaked copy back to its owner, and catch
// a coalition that averaged its copies.
#include "engine.hpp"

#include <algorithm>
#include <array>
#include <cerrno>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <random>
#include <stdexcept>
#include <sys/random.h>
#include <vector>

// The AES-256 key K must come from a cryptographic source: the kernel CSPRNG,
// as the middleware's os.urandom (broadcast.py). getrandom blocks only until
// the pool is initialized at boot and may return fewer bytes or fail with
// EINTR, so loop until the key is full.
static std::array<uint8_t, 32> RandomKey() {
  std::array<uint8_t, 32> k{};
  size_t got = 0;
  while (got < k.size()) {
    ssize_t r = getrandom(k.data() + got, k.size() - got, 0);
    if (r < 0) {
      if (errno == EINTR) {
        continue;
      }
      throw std::runtime_error("getrandom failed");
    }
    got += static_cast<size_t>(r);
  }
  return k;
}

int main() {
  // Production parameters (N = 2^15, q ~ 2^58, b = 2^10, sigma_w = 0.05 pt)
  ldw::CryptoEngine engine;

  // --- Broadcaster: keys -----------------------------------------------------
  auto [pk, msk] = engine.Setup();
  const char *names[] = {"Alice", "Bob", "Carol"};
  std::vector<ldw::UserSecretKey> users;
  for (int j = 0; j < 3; ++j) {
    users.push_back(engine.UserKeyGen(pk, msk));
  }

  // --- Broadcaster: encrypt the payload --------------------------------------
  // c_key: the 32 bytes of the AES key K, one byte per slot
  std::array<uint8_t, 32> k = RandomKey();
  std::vector<double> key(k.begin(), k.end());
  auto [cKey, keyRecord] = engine.Encrypt(pk, key);

  // c_sig: synthetic layout coordinates, centered on the page (A4 height
  // 842 pt -> +-421). Seeded for reproducible output; never use it for keys.
  std::mt19937_64 rng(7);
  std::uniform_real_distribution<double> coord(-421.0, 421.0);
  std::vector<double> layout(40000);
  for (double &c : layout) {
    c = coord(rng);
  }
  auto [cSig, sigRecord] = engine.EncryptSignal(pk, layout);
  std::printf("layout: %zu coordinates -> %zu ciphertext blocks\n",
              layout.size(), cSig.blocks.size());

  // --- Client (Alice): decrypt -----------------------------------------------
  std::vector<int64_t> aliceKey = engine.DecryptKey(users[0], cKey);
  bool keyOk = std::equal(key.begin(), key.end(), aliceKey.begin());
  std::printf("Alice recovers K exactly: %s\n", keyOk ? "yes" : "no");

  std::vector<double> aliceLayout = engine.DecryptSignal(users[0], cSig);
  double sumSq = 0, maxShift = 0;
  for (size_t i = 0; i < layout.size(); ++i) {
    double d = aliceLayout[i] - layout[i];
    sumSq += d * d;
    maxShift = std::max(maxShift, std::fabs(d));
  }
  std::printf("Alice's layout: x[0] = %.4f -> %.4f pt, rms shift %.4f pt, "
              "max %.4f pt\n",
              layout[0], aliceLayout[0], std::sqrt(sumSq / layout.size()),
              maxShift);

  // --- Tracer: Bob leaks his copy ------------------------------------------
  std::vector<double> leaked = engine.DecryptSignal(users[1], cSig);
  std::vector<double> residual(layout.size());
  for (size_t i = 0; i < layout.size(); ++i) {
    residual[i] = leaked[i] - layout[i]; // Eq 6: subtract the original layout
  }
  std::vector<double> scores =
      engine.TraceScores(residual, sigRecord, users, msk);
  // The threshold is computed for this leak (DECISIONS.md A15): it bounds
  // the probability of accusing any innocent user by epsilon, whatever the
  // leakers did
  double tau = engine.TraceThreshold(residual, sigRecord, users.size(),
                                     /*epsilon=*/1e-6);
  std::printf("accusation threshold = %.4f (a-priori estimate %.4f)\n", tau,
              engine.AccusationThreshold(layout.size(), users.size(), 1e-6,
                                         /*cMax=*/1));
  for (size_t j = 0; j < users.size(); ++j) {
    std::printf("  %-5s score %+.4f%s\n", names[j], scores[j],
                scores[j] > tau ? "  <- accused" : "");
  }

  // --- Tracer: Alice and Bob average their copies ---------------------------
  // Averaging c copies divides each member's watermark by c, but the
  // normalized score stays ~1 for every member (DECISIONS.md A14). Innocent
  // scores spread like sqrt(c / M); the per-trace threshold follows that
  // without being told c (A15). Below 1 it catches at least one member, and
  // every member reliably only while it stays below about 1/2 (Eq 26).
  std::vector<double> averaged(layout.size());
  for (size_t i = 0; i < layout.size(); ++i) {
    averaged[i] = (aliceLayout[i] + leaked[i]) / 2 - layout[i];
  }
  std::vector<double> coalition =
      engine.TraceScores(averaged, sigRecord, users, msk);
  double tauAvg =
      engine.TraceThreshold(averaged, sigRecord, users.size(), 1e-6);
  std::printf("Alice + Bob averaged: threshold = %.4f\n", tauAvg);
  for (size_t j = 0; j < users.size(); ++j) {
    std::printf("  %-5s score %+.4f%s\n", names[j], coalition[j],
                coalition[j] > tauAvg ? "  <- accused" : "");
  }

  // --- Persistence: serialize and reload the public key ----------------------
  std::string blob = engine.Serialize(pk);
  ldw::PublicKey pk2 = engine.DeserializePublicKey(blob);
  std::printf("public key blob: %.2f MB, reloaded width %zu\n",
              blob.size() / 1e6, pk2.a.GetCols());
  return 0;
}
