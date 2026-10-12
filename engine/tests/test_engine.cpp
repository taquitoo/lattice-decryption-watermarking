#include "engine.hpp"
#include <algorithm>
#include <cmath>
#include <cstring>
#include <functional>
#include <iostream>
#include <random>
#include <sstream>
#include <stdexcept>
#include <vector>

using ldw::CryptoEngine;
using ldw::PKEConfig;
using ldw::UserSecretKey;

static int failures = 0;

static void Check(bool ok, const std::string &what) {
  std::cout << (ok ? "    [PASS] " : "    [FAIL] ") << what << std::endl;
  if (!ok) {
    ++failures;
  }
}

static std::string Sci(double x) {
  std::ostringstream os;
  os << x;
  return os.str();
}

static bool ThrowsInvalid(const std::function<void()> &f) {
  try {
    f();
  } catch (const std::invalid_argument &) {
    return true;
  }
  return false;
}

static double Dot(const std::vector<double> &x, const std::vector<double> &y) {
  double acc = 0;
  for (size_t j = 0; j < x.size(); ++j) {
    acc += x[j] * y[j];
  }
  return acc;
}

static double MaxAbs(const std::vector<double> &x) {
  double m = 0;
  for (double v : x) {
    m = std::max(m, std::fabs(v));
  }
  return m;
}

static std::vector<double> Sub(const std::vector<double> &x,
                               const std::vector<double> &y) {
  std::vector<double> d(x.size());
  for (size_t j = 0; j < d.size(); ++j) {
    d[j] = x[j] - y[j];
  }
  return d;
}

int main() {
  std::cout << "=================================================="
            << std::endl;
  std::cout << "       CryptoEngine Verification & Test Run       "
            << std::endl;
  std::cout << "=================================================="
            << std::endl;

  // 1. Small ring for fast test execution. User noise at N=2048 is ~3e9 per
  // coefficient, ~32x that per slot, so Delta = 2^40 gives sigma_w ~ 0.1.
  PKEConfig config;
  config.N = 2048;
  config.M = 2 * config.N;
  config.scale = std::ldexp(1.0, 40);

  CryptoEngine engine(config);
  size_t slots = engine.SlotCount();
  std::cout << "[+] N = " << config.N << ", slots = " << slots
            << ", Delta = 2^40" << std::endl;

  auto [pk, msk] = engine.Setup();
  std::vector<UserSecretKey> users;
  for (int i = 0; i < 6; ++i) {
    users.push_back(engine.UserKeyGen(pk, msk));
  }
  std::mt19937_64 rng(42);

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
    bool exact = true;
    for (size_t j = 0; j < slots; ++j) {
      int64_t expected = j < keyBytes.size() ? int64_t(keyBytes[j]) : 0;
      exact = exact && k[j] == expected;
    }
    Check(exact, "user " + std::to_string(u + 1) + " recovers K exactly");
  }

  // 3. Signal path: A4-page layout coordinates in [0, 842] pt
  std::cout << "[+] Signal path (DecryptSignal, Eq 5)" << std::endl;
  std::uniform_real_distribution<double> coordDist(0.0, 842.0);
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
  Check(MaxAbs(w1) < 1.0, "watermark stays small relative to the coordinates");

  // 4. Tracing (Sec 6.1): the leaked residual matches the leaker's expected
  // watermark, and the correlation score singles out the leaker
  std::cout << "[+] Tracing (ExpectedWatermark, Eqs 6-8)" << std::endl;
  std::vector<double> exp1 = engine.ExpectedWatermark(record, users[0], msk);
  double matchErr = MaxAbs(Sub(w1, exp1));
  Check(matchErr < 1e-4,
        "residual equals user 1's expected watermark (max diff " +
            Sci(matchErr) + ")");

  size_t leaker = 1;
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

  // 5. Input validation
  std::cout << "[+] Input validation" << std::endl;
  Check(ThrowsInvalid([&, &key = pk] {
          engine.Encrypt(key, std::vector<double>(slots + 1, 0.0));
        }),
        "Encrypt rejects more than N/2 values");

  // 6. Production parameters (Sec 7): the default Delta yields sigma_w ~ 0.05
  // pt and page coordinates fit the no-wrap bound (Eq 14)
  std::cout << "[+] Production parameters (N = 2^15, defaults)" << std::endl;
  CryptoEngine prod;
  auto [prodPk, prodMsk] = prod.Setup();
  std::cout << "    public key width l = " << prodPk.a.GetCols()
            << " (6 gadget digits + 2)" << std::endl;
  Check(prodPk.a.GetCols() == 8, "trapdoor has 6 gadget digits (b = 2^10)");

  UserSecretKey prodUser = prod.UserKeyGen(prodPk, prodMsk);
  auto [prodCt, prodRecord] =
      prod.Encrypt(prodPk, std::vector<double>(prod.SlotCount(), 842.0));
  std::vector<double> prodW =
      prod.ExpectedWatermark(prodRecord, prodUser, prodMsk);
  double sigmaW = std::sqrt(Dot(prodW, prodW) / prodW.size());
  std::cout << "    sigma_w = " << sigmaW
            << " pt, max coordinate = " << prod.MaxAbsValue() << " pt"
            << std::endl;
  Check(sigmaW > 0.045 && sigmaW < 0.055, "sigma_w is within 10% of 0.05 pt");
  Check(prod.MaxAbsValue() > 1191, "A3 page coordinates (1191 pt) fit");

  std::vector<double> prodDec = prod.DecryptSignal(prodUser, prodCt);
  Check(MaxAbs(Sub(Sub(prodDec, std::vector<double>(prodDec.size(), 842.0)),
                   prodW)) < 1e-4,
        "decryption = coordinates + expected watermark");

  Check(ThrowsInvalid([&, &key = prodPk] {
          prod.Encrypt(key, {prod.MaxAbsValue() + 1});
        }),
        "Encrypt rejects values beyond the no-wrap bound");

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

  // 8. Serialization: everything round-trips into a second engine with the
  // same parameters and behaves bit-identically
  std::cout << "[+] Serialization" << std::endl;
  CryptoEngine engine2(config);
  std::string pkBlob = engine.Serialize(pk);
  std::string mskBlob = engine.Serialize(msk);
  std::string uskBlob = engine.Serialize(users[leaker]);
  std::string keyCtBlob = engine.Serialize(keyCt);
  std::string keyRecordBlob = engine.Serialize(keyRecord);
  std::string sigCtBlob = engine.Serialize(sigCt);
  std::string sigRecordBlob = engine.Serialize(sigRecord);
  std::cout << "    sizes (bytes): pk " << pkBlob.size() << ", msk "
            << mskBlob.size() << ", usk " << uskBlob.size() << ", ciphertext "
            << keyCtBlob.size() << ", record " << keyRecordBlob.size()
            << ", 3-block signal " << sigCtBlob.size() << std::endl;

  auto pk2 = engine2.DeserializePublicKey(pkBlob);
  auto msk2 = engine2.DeserializeMasterSecretKey(mskBlob);
  auto usk2 = engine2.DeserializeUserSecretKey(uskBlob);
  auto keyCt2 = engine2.DeserializeCiphertext(keyCtBlob);
  auto keyRecord2 = engine2.DeserializeEncryptionRecord(keyRecordBlob);
  auto sigCt2 = engine2.DeserializeSignalCiphertext(sigCtBlob);
  auto sigRecord2 = engine2.DeserializeSignalRecord(sigRecordBlob);

  Check(engine2.DecryptKey(usk2, keyCt2) ==
            engine.DecryptKey(users[leaker], keyCt),
        "Ciphertext + UserSecretKey: DecryptKey is identical");
  Check(engine2.DecryptSignal(usk2, sigCt2) ==
            engine.DecryptSignal(users[leaker], sigCt),
        "SignalCiphertext: DecryptSignal is identical");
  Check(engine2.ExpectedWatermark(sigRecord2, usk2, msk2) == sigExp,
        "SignalRecord + MasterSecretKey: ExpectedWatermark is identical");
  Check(engine2.ExpectedWatermark(keyRecord2, usk2, msk2) ==
            engine.ExpectedWatermark(keyRecord, users[leaker], msk),
        "EncryptionRecord: ExpectedWatermark is identical");

  // The deserialized trapdoor can still issue users, and the deserialized
  // public key can still encrypt for them
  UserSecretKey newUser = engine2.UserKeyGen(pk2, msk2);
  ldw::Ciphertext freshCt = engine2.Encrypt(pk2, keyBytes).first;
  std::vector<int64_t> freshKey = engine2.DecryptKey(newUser, freshCt);
  Check(std::equal(keyBytes.begin(), keyBytes.end(), freshKey.begin()),
        "deserialized MasterSecretKey issues a working new user");

  Check(ThrowsInvalid([&] { engine2.DeserializePublicKey(uskBlob); }),
        "a blob of the wrong type is rejected");
  Check(ThrowsInvalid([&] { prod.DeserializeUserSecretKey(uskBlob); }),
        "a blob from a different ring is rejected");
  Check(ThrowsInvalid([&] {
          prod.DeserializeUserSecretKey(
              ldw::Serialize(users[leaker], prod.Params()));
        }),
        "with forged matching parameters, its polynomials are still rejected");
  Check(ThrowsInvalid([&] {
          engine2.DeserializeSignalCiphertext(
              sigCtBlob.substr(0, sigCtBlob.size() / 2));
        }),
        "a truncated blob is rejected");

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
  // keys and ciphertexts
  std::cout << "[+] CalibrateScale" << std::endl;
  PKEConfig calibrated = config;
  calibrated.scale = CryptoEngine::CalibrateScale(config);
  CryptoEngine calEngine(calibrated);
  auto [calPk, calMsk] = calEngine.Setup();
  UserSecretKey calUser = calEngine.UserKeyGen(calPk, calMsk);
  std::vector<double> calW = calEngine.ExpectedWatermark(
      calEngine.Encrypt(calPk, {}).second, calUser, calMsk);
  double calSigma = std::sqrt(Dot(calW, calW) / calW.size());
  std::cout << "    calibrated Delta = " << calibrated.scale
            << ", sigma_w = " << calSigma << " pt" << std::endl;
  Check(calSigma > 0.045 && calSigma < 0.055,
        "calibrated Delta gives sigma_w within 10% of 0.05 pt");

  // 12. Stricter deserialization: shapes are enforced and impossible sizes
  // are rejected cleanly
  std::cout << "[+] Deserialization hardening" << std::endl;
  PKEConfig otherBase = config; // same ring (M, q), gadget base 2^15: width 6
  otherBase.base = 1 << 15;
  CryptoEngine narrow(otherBase);
  auto [narrowPk, narrowMsk] = narrow.Setup();
  Check(engine2.Width() == 8 && narrow.Width() == 6,
        "Width() matches the trapdoor (8 for b = 2^10, 6 for b = 2^15)");
  Check(ThrowsInvalid([&, &k = narrowPk] {
          engine2.DeserializePublicKey(narrow.Serialize(k));
        }),
        "a public key from another base is rejected (parameters)");
  // With forged matching parameters, the shapes are still checked
  Check(ThrowsInvalid([&, &k = narrowPk] {
          engine2.DeserializePublicKey(ldw::Serialize(k, engine2.Params()));
        }),
        "a public key of the wrong width is rejected (shape)");
  Check(ThrowsInvalid([&, &k = narrowMsk] {
          engine2.DeserializeMasterSecretKey(
              ldw::Serialize(k, engine2.Params()));
        }),
        "a master key of the wrong width is rejected (shape)");

  // Parameters that leave every shape unchanged (DECISIONS.md A17): base 2^11
  // also gives width 8 with a 58-bit q, so only the parameters block catches
  // it; a different Delta must reject ciphertexts and records, not keys
  PKEConfig base11 = config;
  base11.base = 1 << 11;
  CryptoEngine wide(base11);
  Check(wide.Width() == engine2.Width(),
        "base 2^11 has the same width as 2^10");
  auto [widePk, wideMsk] = wide.Setup();
  UserSecretKey wideUser = wide.UserKeyGen(widePk, wideMsk);
  auto [wideCt, wideRecord] = wide.EncryptSignal(widePk, {1.0, 2.0});
  auto rejectedWithBase = [](auto load) {
    try {
      load();
    } catch (const std::invalid_argument &e) {
      return std::string(e.what()).find("base") != std::string::npos;
    }
    return false;
  };
  Check(rejectedWithBase([&] {
          engine2.DeserializeMasterSecretKey(wide.Serialize(wideMsk));
        }) &&
            rejectedWithBase([&] {
              engine2.DeserializePublicKey(wide.Serialize(widePk));
            }) &&
            rejectedWithBase([&] {
              engine2.DeserializeUserSecretKey(wide.Serialize(wideUser));
            }) &&
            rejectedWithBase([&] {
              engine2.DeserializeSignalCiphertext(wide.Serialize(wideCt));
            }) &&
            rejectedWithBase([&] {
              engine2.DeserializeSignalRecord(wide.Serialize(wideRecord));
            }),
        "blobs from base 2^11 are rejected by a base-2^10 engine, naming the "
        "base");
  Check(rejectedWithBase([&] { wide.DeserializeMasterSecretKey(mskBlob); }) &&
            rejectedWithBase([&] { wide.DeserializeUserSecretKey(uskBlob); }) &&
            rejectedWithBase(
                [&] { wide.DeserializeSignalRecord(sigRecordBlob); }),
        "and blobs from base 2^10 by a base-2^11 engine");

  PKEConfig otherScale = config;
  otherScale.scale = 2 * config.scale;
  CryptoEngine rescaled(otherScale);
  bool keysLoad = true;
  try {
    rescaled.DeserializePublicKey(pkBlob);
    rescaled.DeserializeMasterSecretKey(mskBlob);
    rescaled.DeserializeUserSecretKey(uskBlob);
  } catch (const std::exception &) {
    keysLoad = false;
  }
  Check(keysLoad, "keys load into an engine that differs only in Delta");
  Check(ThrowsInvalid([&] { rescaled.DeserializeCiphertext(keyCtBlob); }) &&
            ThrowsInvalid(
                [&] { rescaled.DeserializeEncryptionRecord(keyRecordBlob); }) &&
            ThrowsInvalid(
                [&] { rescaled.DeserializeSignalCiphertext(sigCtBlob); }) &&
            ThrowsInvalid(
                [&] { rescaled.DeserializeSignalRecord(sigRecordBlob); }),
        "ciphertexts and records from another Delta are rejected");

  // Overwrite the outer length prefix of the key's matrix data (after the
  // 8-byte tag length, the tag, our 4-byte version, the 36-byte parameters
  // block and Matrix's 4-byte class version) with an impossible size
  std::string hostile = uskBlob;
  size_t lengthOffset = 8 + std::strlen("ldw.UserSecretKey") + 4 + 36 + 4;
  uint64_t huge = 0x7fffffffffffffffULL;
  std::memcpy(&hostile[lengthOffset], &huge, sizeof(huge));
  Check(ThrowsInvalid([&] { engine2.DeserializeUserSecretKey(hostile); }),
        "a blob declaring an impossible size is rejected");

  if (failures == 0) {
    std::cout << "\n[SUCCESS] All engine checks passed." << std::endl;
    return 0;
  }
  std::cerr << "\n[FAILURE] " << failures << " check(s) failed." << std::endl;
  return 1;
}
