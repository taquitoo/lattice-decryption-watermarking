// Encryption and decryption (paper §4.2, Eqs 1-5): the key path, the signal
// path, multi-block signals and input validation.
#include "test_util.hpp"

#include <optional>
#include <random>
int main() {
  std::cout << "[scheme]" << std::endl;
  PKEConfig config = SmallConfig();
  CryptoEngine engine(config);
  size_t slots = engine.SlotCount();
  auto [pk, msk] = engine.Setup();
  std::vector<UserSecretKey> users = {engine.UserKeyGen(pk, msk),
                                      engine.UserKeyGen(pk, msk)};
  const UserSecretKey &user = users[0];
  std::mt19937_64 rng(42);
  std::uniform_real_distribution<double> coordDist(0.0, 842.0);

  // Key path (DecryptKey, Eq 4): the 32 bytes of a symmetric key K round-trip
  // exactly, and the padding slots round to 0. Given e1 a slot is
  // N(0, sigma_w^2 v) with v ~ chi^2_16 / 16 (l = 8), so a slot misrounds
  // (|w| > 0.5) with probability SlotTail(0.5, 0.05) = 2.5e-12 at
  // SmallConfig's sigma_w = 0.05: all 1,024 slots of both users fail with
  // probability 5e-9 (F9). (At the former Delta = 2^40, sigma_w = 0.0825,
  // it was 9e-7 per slot, so the key path needed its own Delta = 2^44
  // engine.)
  std::cout << "[+] Key path (DecryptKey, Eq 4)" << std::endl;
  std::uniform_int_distribution<int> byteDist(0, 255);
  std::vector<double> keyBytes(32);
  for (double &b : keyBytes) {
    b = byteDist(rng);
  }
  ldw::Ciphertext keyCt = engine.Encrypt(pk, keyBytes).first;
  double keyFailure =
      users.size() * slots * SlotTail(0.5, 0.05, engine.Width());
  std::cout << "    P(any key-path slot misrounds) = " << keyFailure
            << std::endl;
  for (size_t u = 0; u < users.size(); ++u) {
    std::vector<int64_t> k = engine.DecryptKey(users[u], keyCt);
    bool exact = k.size() == slots;
    for (size_t j = 0; j < k.size(); ++j) {
      int64_t expected = j < keyBytes.size() ? int64_t(keyBytes[j]) : 0;
      exact = exact && k[j] == expected;
    }
    Check(exact, "user " + std::to_string(u + 1) +
                     " recovers K exactly (padding slots round to 0)");
  }

  // Encode's precision ceiling (Fable review 1, finding 4): Encode rounds
  // z * Delta with llround of a double, which keeps 53 bits, so above
  // 2^53 / Delta (about 5,000 pt here, 79 pt at production) a coefficient
  // loses its low bits: at most q/2^54 ~ 8 units per coefficient, under
  // 1e-9 pt per value (8 sqrt(N) / Delta). Integers
  // at the edge of the no-wrap range must still round-trip exactly through
  // DecryptKey. Misrounding: SlotTail(0.5, 0.05) = 2.5e-12 per slot, as in
  // the key path above, over 1,024 slots (F9).
  std::cout << "[+] Key path near MaxAbsValue (Encode's 2^53 ceiling)"
            << std::endl;
  {
    int64_t edge = static_cast<int64_t>(std::floor(engine.MaxAbsValue()));
    std::vector<double> large = {double(edge),
                                 double(-edge),
                                 double(edge - 1),
                                 double(-(edge - 1)),
                                 double(edge / 2),
                                 double(-(edge / 3)),
                                 1.0,
                                 0.0};
    ldw::Ciphertext largeCt = engine.Encrypt(pk, large).first;
    std::vector<int64_t> back = engine.DecryptKey(user, largeCt);
    bool exact = back.size() == slots;
    for (size_t j = 0; j < back.size(); ++j) {
      int64_t expected = j < large.size() ? int64_t(large[j]) : 0;
      exact = exact && back[j] == expected;
    }
    Check(exact, "integers up to +-floor(MaxAbsValue) = " +
                     std::to_string(edge) + " round-trip exactly");
  }

  // Signal path: A4-page layout coordinates in [0, 842] pt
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

  std::vector<double> w1 = Sub(engine.DecryptSignal(user, ct), coords);
  double rms1 = std::sqrt(Dot(w1, w1) / slots);
  std::cout << "    rms(w1) = " << rms1 << " pt, max|w1| = " << MaxAbs(w1)
            << " pt" << std::endl;
  Check(rms1 > 0, "watermark is non-zero");
  // sigma_w = 0.05: P(any of 1,024 slots > 1 pt) = 1,024 SlotTail(1, 0.05)
  // = 9e-25, even with the heavy-tailed slot variance (F9)
  Check(MaxAbs(w1) < 1.0, "watermark stays small relative to the coordinates");

  // Blocking: a signal longer than N/2 is split and reassembled
  std::cout << "[+] Signal blocking (EncryptSignal)" << std::endl;
  std::vector<double> longCoords(2 * slots + 300);
  for (double &c : longCoords) {
    c = coordDist(rng);
  }
  auto [sigCt, sigRecord] = engine.EncryptSignal(pk, longCoords);
  Check(sigCt.blocks.size() == 3 && sigRecord.blocks.size() == 3,
        "2.3 blocks of values use 3 ciphertexts");
  std::vector<double> sigLeak =
      Sub(engine.DecryptSignal(user, sigCt), longCoords);
  Check(sigLeak.size() == longCoords.size(),
        "decryption returns exactly the encrypted length");
  std::vector<double> sigExp = engine.ExpectedWatermark(sigRecord, user, msk);
  Check(MaxAbs(Sub(sigLeak, sigExp)) < 1e-4,
        "multi-block residual equals the expected watermark");

  std::cout << "[+] Input validation" << std::endl;
  Check(ThrowsInvalid([&, &key = pk] {
          engine.Encrypt(key, std::vector<double>(slots + 1, 0.0));
        }),
        "Encrypt rejects more than N/2 values");
  ldw::SignalCiphertext shortCt{slots, sigCt.blocks};
  ldw::SignalRecord shortRecord{slots, sigRecord.blocks};
  Check(ThrowsInvalid([&] { engine.DecryptSignal(user, shortCt); }) &&
            ThrowsInvalid(
                [&] { engine.ExpectedWatermark(shortRecord, user, msk); }),
        "a signal whose length does not match its block count is rejected");
  {
    // The no-wrap error names the offending index and value, either sign
    // (the engine prints the value with the stream's default 6 digits, as
    // Sci does)
    double bound = engine.MaxAbsValue();
    auto names = [&](const std::vector<double> &values,
                     const std::string &text) {
      try {
        engine.Encrypt(pk, values);
      } catch (const std::invalid_argument &e) {
        return std::string(e.what()).find(text) != std::string::npos;
      }
      return false;
    };
    Check(names({0.0, 0.0, -(bound + 1)},
                "value[2] = " + Sci(-(bound + 1)) + " is outside") &&
              names({bound + 1},
                    "value[0] = " + Sci(bound + 1) + " is outside") &&
              names({0.0, 3 * bound},
                    "value[1] = " + Sci(3 * bound) + " is outside"),
          "Encrypt rejects |value| > MaxAbsValue on either side, naming the "
          "index and value");
    // Values that are not finite are rejected, naming the index and saying
    // so (DECISIONS.md A25; NaN reaching llround would be undefined
    // behaviour), through Encrypt and EncryptSignal
    bool nonFinite = true;
    for (double bad : {std::nan(""), HUGE_VAL, -HUGE_VAL}) {
      nonFinite =
          nonFinite && names({1.0, bad}, "value[1] = ") &&
          names({1.0, bad}, "is not finite") &&
          ThrowsInvalid([&, &key = pk] { engine.EncryptSignal(key, {bad}); });
    }
    Check(nonFinite, "Encrypt and EncryptSignal reject NaN, +inf and -inf, "
                     "naming the index and saying it is not finite");
    // At the bound itself nothing wraps: every slot equal to +-bound puts
    // coefficient 0 at bound * Delta = q/2 - Delta, and decryption noise is
    // far below Delta. The residual is the user's watermark (|w| < 1 pt: a
    // 20-sigma event per slot at sigma_w = 0.05: SlotTail = 9e-28, F9)
    bool exact = true;
    for (double edge : {bound, -bound}) {
      std::vector<double> values(slots, edge);
      auto [edgeCt, edgeRecord] = engine.Encrypt(pk, values);
      std::vector<double> got = engine.DecryptSignal(users[0], edgeCt);
      std::vector<double> w =
          engine.ExpectedWatermark(edgeRecord, users[0], msk);
      for (size_t i = 0; i < slots; ++i) {
        exact = exact && std::fabs(got[i] - edge - w[i]) < 1e-4 &&
                std::fabs(w[i]) < 1;
      }
    }
    Check(exact, "values at +-MaxAbsValue decrypt to value + watermark "
                 "without wrapping");
  }

  // Key generation (paper §4.1, DECISIONS.md A5, A7): shapes, a_0 = 1,
  // b = <a, s> + e0, narrow s, and offsets in the nullspace of a
  std::cout << "[+] Key generation (Setup, UserKeyGen)" << std::endl;
  const size_t l = engine.Width();
  Check(pk.a.GetRows() == 1 && pk.a.GetCols() == l && msk.s.GetRows() == l &&
            msk.s.GetCols() == 1 && msk.T.m_r.GetRows() == 1 &&
            msk.T.m_r.GetCols() == l - 2 && msk.T.m_e.GetRows() == 1 &&
            msk.T.m_e.GetCols() == l - 2,
        "a is 1 x l, s is l x 1, the trapdoor rows are 1 x (l - 2)");
  {
    std::vector<double> a0 = Centered(pk.a(0, 0));
    bool one = a0[0] == 1;
    for (size_t i = 1; i < a0.size(); ++i) {
      one = one && a0[i] == 0;
    }
    Check(one, "a_0 is the constant polynomial 1");
  }
  {
    // e0 = b - <a, s>: N discrete Gaussian coefficients of sigma, so the
    // largest exceeds sigma * TwoSidedZ(1e-7 / N) with probability <= 1e-7
    lbcrypto::DCRTPoly aDotS = (pk.a * msk.s)(0, 0);
    std::vector<double> e0 = Centered(pk.b - aDotS);
    std::vector<double> plus = Centered(pk.b + aDotS);
    double e0Bound = config.sigma * TwoSidedZ(kCheckFailure / config.N);
    Check(MaxAbs(e0) < e0Bound && MaxAbs(e0) > 0 && MaxAbs(plus) > 1e6,
          "b - <a, s> is a small error e0 (max " + Sci(MaxAbs(e0)) +
              ", bound " + Sci(e0Bound) + "), b + <a, s> is not");
  }
  {
    // s: l N narrow Gaussian coefficients of standard deviation sigma, so
    // the sample variance is sigma^2 chi^2_{l N} / (l N): window at 5e-8 per
    // side (F9)
    double sumSq = 0, count = 0;
    for (size_t c = 0; c < l; ++c) {
      for (double x : Centered(msk.s(c, 0))) {
        sumSq += x * x;
        ++count;
      }
    }
    double sStd = std::sqrt(sumSq / count);
    Window windowS = ChiSquareStdWindow(count);
    Check(windowS.Contains(sStd / config.sigma),
          "s has standard deviation sigma (" + Sci(sStd) + ", window " +
              Sci(windowS.lo * config.sigma) + " to " +
              Sci(windowS.hi * config.sigma) + ")");
  }
  {
    // g_i = s_i - s: <a, g_i> = 0 exactly mod q, g_i != 0, and users differ
    bool nullspace = true, nonZero = true;
    for (const UserSecretKey &usk : users) {
      lbcrypto::Matrix<lbcrypto::DCRTPoly> g = usk.s_i;
      for (size_t c = 0; c < l; ++c) {
        g(c, 0) = usk.s_i(c, 0) - msk.s(c, 0);
      }
      nullspace = nullspace && MaxAbs(Centered((pk.a * g)(0, 0))) == 0;
      double norm = 0;
      for (size_t c = 0; c < l; ++c) {
        norm += MaxAbs(Centered(g(c, 0)));
      }
      nonZero = nonZero && norm > 0;
    }
    Check(nullspace, "every offset g_i = s_i - s satisfies <a, g_i> = 0 mod q");
    Check(nonZero && !(users[0].s_i(0, 0) == users[1].s_i(0, 0)),
          "offsets are non-zero and two users' keys differ");
  }
  {
    // Copies of keys keep their allocator (A18): a copy-constructed key, and
    // one copy-assigned into an existing key, still do arithmetic. The
    // engine never calls a key's allocator (Matrix::Mult allocates with the
    // left operand's, the ciphertext's, and ExpectedWatermark builds g
    // element by element), so decrypting would not notice a lost one: the
    // check puts the key on the left of a subtraction. Negative control: a
    // default-constructed matrix assigned from the key has no allocator, and
    // the same subtraction throws std::bad_function_call
    UserSecretKey copied(users[0]);
    UserSecretKey assigned{users[1].s_i};
    assigned = users[0];
    lbcrypto::Matrix<lbcrypto::DCRTPoly> expectedOffset = users[0].s_i - msk.s;
    bool works = true;
    try {
      works = copied.s_i - msk.s == expectedOffset &&
              assigned.s_i - msk.s == expectedOffset &&
              engine.DecryptSignal(copied, ct) ==
                  engine.DecryptSignal(users[0], ct) &&
              engine.DecryptSignal(assigned, ct) ==
                  engine.DecryptSignal(users[0], ct);
    } catch (const std::exception &) {
      works = false;
    }
    lbcrypto::Matrix<lbcrypto::DCRTPoly> bare;
    bare = users[0].s_i;
    UserSecretKey noAllocator{bare};
    bool controlThrows = false;
    try {
      lbcrypto::Matrix<lbcrypto::DCRTPoly> d = noAllocator.s_i - msk.s;
    } catch (const std::bad_function_call &) {
      controlThrows = true;
    }
    Check(works && controlThrows,
          "copied keys keep their allocator: s_i - s works on them and "
          "throws on a key without one");
  }
  {
    // Keys and ciphertexts outlive the engine that made them (A18:
    // allocators capture the ring params by value). Each object's own
    // allocator is called: the key's on the left of a subtraction (see
    // above), the ciphertext's on the left of c0 * s_i
    // (constructed, not assigned into default-constructed structs: A18)
    std::optional<UserSecretKey> orphanKey;
    std::optional<ldw::Ciphertext> orphanCt;
    std::vector<double> before;
    {
      CryptoEngine scoped(config);
      auto [scopedPk, scopedMsk] = scoped.Setup();
      UserSecretKey k = scoped.UserKeyGen(scopedPk, scopedMsk);
      ldw::Ciphertext c = scoped.Encrypt(scopedPk, {1.0, 2.0}).first;
      before = scoped.DecryptSignal(k, c);
      orphanKey.emplace(UserSecretKey{k.s_i});
      orphanCt.emplace(ldw::Ciphertext{c.c0, c.c1});
    }
    bool works = true;
    try {
      lbcrypto::Matrix<lbcrypto::DCRTPoly> product =
          orphanCt->c0 * orphanKey->s_i; // the ciphertext's allocator
      lbcrypto::Matrix<lbcrypto::DCRTPoly> zero =
          orphanKey->s_i - orphanKey->s_i; // the key's allocator
      works = engine.DecryptSignal(*orphanKey, *orphanCt) == before &&
              product.GetRows() == 1 &&
              zero.GetRows() == orphanKey->s_i.GetRows();
    } catch (const std::exception &) {
      works = false;
    }
    Check(works, "keys and ciphertexts stay usable after their engine is "
                 "destroyed");
  }

  // Encryption (§4.2): shapes, randomness, deterministic decryption, the
  // master key on the key path and on the padding slots
  std::cout << "[+] Encryption and decryption" << std::endl;
  {
    auto [ct2, record2] = engine.Encrypt(pk, coords);
    Check(ct.c0.GetRows() == 1 && ct.c0.GetCols() == l &&
              record.e1.GetRows() == 1 && record.e1.GetCols() == l,
          "c0 and e1 are 1 x l (a block is l + 1 polynomials)");
    Check(!(ct.c0(0, 0) == ct2.c0(0, 0)) && !(ct.c1 == ct2.c1) &&
              !(record.e1(0, 0) == record2.e1(0, 0)),
          "two encryptions of the same values differ in c0, c1 and e1");
    std::vector<double> again = engine.DecryptSignal(users[0], ct2);
    Check(engine.DecryptSignal(users[0], ct) ==
                  engine.DecryptSignal(users[0], ct) &&
              again != engine.DecryptSignal(users[0], ct),
          "decryption is deterministic, and a fresh encryption gives the "
          "same user another watermark");
  }
  {
    std::vector<int64_t> k = engine.DecryptKey(master, keyCt);
    std::vector<double> padded = engine.DecryptSignal(master, keyCt);
    bool exact = true;
    for (size_t j = 0; j < keyBytes.size(); ++j) {
      exact = exact && k[j] == int64_t(keyBytes[j]);
    }
    bool zeros = true;
    for (size_t j = keyBytes.size(); j < slots; ++j) {
      zeros = zeros && std::fabs(padded[j]) < 1e-4 && k[j] == 0;
    }
    Check(exact, "the master key recovers K exactly");
    Check(zeros, "Encrypt zero-pads: the padding slots decrypt to 0 with the "
                 "master key");
  }
  {
    // Slot k is the plaintext polynomial evaluated at zeta^(5^k), zeta =
    // exp(2 pi i / M) (A8): checked against a naive evaluation of
    // (c1 - <c0, s>) / Delta, independent of the engine's FFT
    std::vector<double> pt = Centered(ct.c1 - (ct.c0 * msk.s)(0, 0));
    const uint64_t M = config.M;
    bool matches = true;
    uint64_t exponent = 1; // 5^k mod M
    for (size_t k = 0; k < slots; ++k) {
      if (k < 4 || k == 100 || k == slots - 1) {
        long double re = 0, im = 0;
        for (size_t j = 0; j < pt.size(); ++j) {
          uint64_t e = (j * exponent) % M;
          long double angle = 2 * M_PIl * static_cast<long double>(e) / M;
          re += pt[j] * std::cos(angle);
          im += pt[j] * std::sin(angle);
        }
        re /= config.scale;
        im /= config.scale;
        matches = matches &&
                  std::fabs(static_cast<double>(re) - coords[k]) < 1e-4 &&
                  std::fabs(static_cast<double>(im)) < 1e-4;
      }
      exponent = (exponent * 5) % M;
    }
    Check(matches, "slot k is the plaintext polynomial at zeta^(5^k)");
  }

  // Blocking at the edges: D = ceil(length / (N/2)) blocks, exactly length
  // values back, equal to the per-block results concatenated and truncated
  std::cout << "[+] Signal blocking at the edges" << std::endl;
  {
    bool counts = true, lengths = true, concatenated = true;
    for (auto [length, blocks] : std::vector<std::pair<size_t, size_t>>{
             {1, 1}, {slots, 1}, {slots + 1, 2}, {3 * slots, 3}}) {
      std::vector<double> values(longCoords.begin(),
                                 longCoords.begin() +
                                     std::min(length, longCoords.size()));
      values.resize(length, 1.0);
      auto [edgeCt, edgeRecord] = engine.EncryptSignal(pk, values);
      counts = counts && edgeCt.length == length &&
               edgeCt.blocks.size() == blocks && edgeRecord.length == length &&
               edgeRecord.blocks.size() == blocks;
      std::vector<double> dec = engine.DecryptSignal(users[0], edgeCt);
      std::vector<double> expected =
          engine.ExpectedWatermark(edgeRecord, users[0], msk);
      lengths = lengths && dec.size() == length && expected.size() == length;
      std::vector<double> decBlocks, expBlocks;
      for (size_t b = 0; b < blocks; ++b) {
        std::vector<double> d =
            engine.DecryptSignal(users[0], edgeCt.blocks[b]);
        std::vector<double> e =
            engine.ExpectedWatermark(edgeRecord.blocks[b], users[0], msk);
        decBlocks.insert(decBlocks.end(), d.begin(), d.end());
        expBlocks.insert(expBlocks.end(), e.begin(), e.end());
      }
      decBlocks.resize(length);
      expBlocks.resize(length);
      concatenated = concatenated && dec == decBlocks && expected == expBlocks;
    }
    Check(counts, "lengths 1, N/2, N/2 + 1 and 3N/2 use 1, 1, 2 and 3 blocks");
    Check(lengths, "DecryptSignal and ExpectedWatermark return exactly "
                   "length values");
    Check(concatenated, "a whole signal's results are the blocks' results "
                        "concatenated and truncated");
  }
  return Finish("scheme");
}
