// Encryption and decryption (paper §4.2, Eqs 1-5): the key path, the signal
// path, multi-block signals and input validation.
#include "test_util.hpp"

#include <random>
int main() {
  std::cout << "[scheme]" << std::endl;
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
  // 2. Key path: the 32 bytes of a symmetric key K round-trip exactly
  std::cout << "[+] Key path (DecryptKey, Eq 4)" << std::endl;
  std::uniform_int_distribution<int> byteDist(0, 255);
  std::vector<double> keyBytes(32);
  for (double &b : keyBytes) {
    b = byteDist(rng);
  }
  auto [keyCt, keyRecord] = engine.Encrypt(pk, keyBytes);
  for (size_t u = 0; u < 2; ++u) {
    std::vector<int64_t> k = engine.DecryptKey(users[u], keyCt);
    // Only the 32 slots holding K matter (the middleware reads exactly
    // those). The padding slots round to 0 too, but at this test's sigma_w
    // ~0.08 one of 1,024 slots now and then exceeds 0.5 (1 run in ~40)
    bool exact = true;
    for (size_t j = 0; j < keyBytes.size(); ++j) {
      exact = exact && k[j] == int64_t(keyBytes[j]);
    }
    Check(exact, "user " + std::to_string(u + 1) + " recovers K exactly");
  }

  // 3. Signal path: A4-page layout coordinates in [0, 842] pt
  std::cout << "[+] Signal path (DecryptSignal, Eq 5)" << std::endl;
  std::vector<double> coords(slots);
  for (double &c : coords) {
    c = coordDist(rng);
  }
  auto [ct, record] = engine.Encrypt(pk, coords);

  // Master key s has no offset: only e_sys / Delta remains, which bounds the
  // encoding + decoding precision
  UserSecretKey master{msk.s};
  double baseline = MaxAbs(Sub(engine.DecryptSignal(master, ct), coords));
  Check(baseline < 1e-4,
        "master-key decryption matches the coordinates (max err " +
            Sci(baseline) + ")");

  std::vector<double> w1 = Sub(engine.DecryptSignal(users[0], ct), coords);
  double rms1 = std::sqrt(Dot(w1, w1) / slots);
  std::cout << "    rms(w1) = " << rms1 << " pt, max|w1| = " << MaxAbs(w1)
            << " pt" << std::endl;
  Check(rms1 > 0, "watermark is non-zero");
  // sigma_w ~ 0.08: P(any of 1,024 slots > 1 pt) ~ 3e-12, even with the
  // heavy-tailed slot variance (F9)
  Check(MaxAbs(w1) < 1.0, "watermark stays small relative to the coordinates");

  // 7. Blocking: a signal longer than N/2 is split and reassembled
  std::cout << "[+] Signal blocking (EncryptSignal)" << std::endl;
  std::vector<double> longCoords(2 * slots + 300);
  for (double &c : longCoords) {
    c = coordDist(rng);
  }
  auto [sigCt, sigRecord] = engine.EncryptSignal(pk, longCoords);
  Check(sigCt.blocks.size() == 3 && sigRecord.blocks.size() == 3,
        "2.3 blocks of values use 3 ciphertexts");
  std::vector<double> sigLeak =
      Sub(engine.DecryptSignal(users[leaker], sigCt), longCoords);
  Check(sigLeak.size() == longCoords.size(),
        "decryption returns exactly the encrypted length");
  std::vector<double> sigExp =
      engine.ExpectedWatermark(sigRecord, users[leaker], msk);
  Check(MaxAbs(Sub(sigLeak, sigExp)) < 1e-4,
        "multi-block residual equals the expected watermark");

  // 5. Input validation
  std::cout << "[+] Input validation" << std::endl;
  Check(ThrowsInvalid([&, &key = pk] {
          engine.Encrypt(key, std::vector<double>(slots + 1, 0.0));
        }),
        "Encrypt rejects more than N/2 values");
  ldw::SignalCiphertext shortCt{slots, sigCt.blocks};
  ldw::SignalRecord shortRecord{slots, sigRecord.blocks};
  Check(ThrowsInvalid([&] { engine.DecryptSignal(users[leaker], shortCt); }) &&
            ThrowsInvalid([&] {
              engine.ExpectedWatermark(shortRecord, users[leaker], msk);
            }),
        "a signal whose length does not match its block count is rejected");
  return Finish("scheme");
}
