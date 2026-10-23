// Serialization (DECISIONS.md A17): every type round-trips into a second
// engine bit-identically, and malformed or foreign blobs are rejected.
#include "test_util.hpp"

#include <cstdint>
#include <cstring>
#include <random>
int main() {
  std::cout << "[serialization]" << std::endl;
  PKEConfig config = SmallConfig();
  CryptoEngine engine(config);
  size_t slots = engine.SlotCount();
  auto [pk, msk] = engine.Setup();
  UserSecretKey user = engine.UserKeyGen(pk, msk);
  std::mt19937_64 rng(42);
  std::uniform_real_distribution<double> coordDist(0.0, 842.0);
  // Objects to serialize: a key ciphertext, a 2.3-block signal and records
  std::uniform_int_distribution<int> byteDist(0, 255);
  std::vector<double> keyBytes(32);
  for (double &b : keyBytes) {
    b = byteDist(rng);
  }
  auto [keyCt, keyRecord] = engine.Encrypt(pk, keyBytes);
  std::vector<double> longCoords(2 * slots + 300);
  for (double &c : longCoords) {
    c = coordDist(rng);
  }
  auto [sigCt, sigRecord] = engine.EncryptSignal(pk, longCoords);
  std::vector<double> sigExp = engine.ExpectedWatermark(sigRecord, user, msk);
  // A different ring (N = 4096) for the cross-ring rejection check
  PKEConfig otherRing = config;
  otherRing.N = 4096;
  otherRing.M = 8192;
  CryptoEngine otherEngine(otherRing);
  // True when load throws std::invalid_argument whose message contains text
  auto rejectedWith = [](const std::string &text, auto load) {
    try {
      load();
    } catch (const std::invalid_argument &e) {
      return std::string(e.what()).find(text) != std::string::npos;
    }
    return false;
  };

  // Everything round-trips into a second engine with the same parameters and
  // behaves bit-identically
  std::cout << "[+] Serialization" << std::endl;
  CryptoEngine engine2(config);
  std::string pkBlob = engine.Serialize(pk);
  std::string mskBlob = engine.Serialize(msk);
  std::string uskBlob = engine.Serialize(user);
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

  Check(engine2.DecryptKey(usk2, keyCt2) == engine.DecryptKey(user, keyCt),
        "Ciphertext + UserSecretKey: DecryptKey is identical");
  Check(engine2.DecryptSignal(usk2, sigCt2) ==
            engine.DecryptSignal(user, sigCt),
        "SignalCiphertext: DecryptSignal is identical");
  Check(engine2.ExpectedWatermark(sigRecord2, usk2, msk2) == sigExp,
        "SignalRecord + MasterSecretKey: ExpectedWatermark is identical");
  Check(engine2.ExpectedWatermark(keyRecord2, usk2, msk2) ==
            engine.ExpectedWatermark(keyRecord, user, msk),
        "EncryptionRecord: ExpectedWatermark is identical");

  // The deserialized trapdoor can still issue users: g = s_new - s lies in
  // the nullspace of the deserialized a exactly (the property decryption
  // relies on), with no statistics involved
  UserSecretKey newUser = engine2.UserKeyGen(pk2, msk2);
  lbcrypto::DCRTPoly syndrome = (pk2.a * (newUser.s_i - msk2.s))(0, 0);
  lbcrypto::DCRTPoly zero = syndrome;
  zero.SetValuesToZero();
  Check(syndrome == zero, "deserialized MasterSecretKey issues a new user with "
                          "<a, s_new - s> = 0 exactly");
  // ... and the deserialized public key encrypts for that user: its
  // decryption is the values plus its expected watermark. The difference is
  // the master-key noise, about 1.4e3 per coefficient at N = 2048, so about
  // 32 x 1.4e3 / 1.8e12 ~ 2.5e-8 pt per slot: 1e-4 pt is over 4,000 of its
  // standard deviations (F9). This needs no statistics at all, unlike a
  // comparison with K after rounding (2.5e-12 per slot at sigma_w = 0.05)
  auto [freshCt, freshRecord] = engine2.EncryptSignal(pk2, longCoords);
  Check(MaxAbs(Sub(Sub(engine2.DecryptSignal(newUser, freshCt), longCoords),
                   engine2.ExpectedWatermark(freshRecord, newUser, msk2))) <
            1e-4,
        "deserialized PublicKey encrypts for it: decryption = values + "
        "expected watermark");

  Check(ThrowsInvalid([&] { engine2.DeserializePublicKey(uskBlob); }),
        "a blob of the wrong type is rejected");
  Check(ThrowsInvalid([&] { otherEngine.DeserializeUserSecretKey(uskBlob); }),
        "a blob from a different ring is rejected");
  // Forged parameters pass the parameters block, but the structure check
  // (A23) rejects the blob's size before any polynomial is parsed: AdoptPoly's
  // ring checks are defence in depth, unreachable here (DECISIONS.md F10)
  Check(rejectedWith("does not match its shape",
                     [&] {
                       otherEngine.DeserializeUserSecretKey(
                           ldw::Serialize(user, otherEngine.Params()));
                     }),
        "with forged matching parameters, the structure check rejects its "
        "size");
  Check(ThrowsInvalid([&] {
          engine2.DeserializeSignalCiphertext(
              sigCtBlob.substr(0, sigCtBlob.size() / 2));
        }),
        "a truncated blob is rejected");

  // Stricter deserialization: shapes are enforced and impossible sizes are
  // rejected cleanly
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
  // With forged matching parameters, the structure check (A23) rejects the
  // wrong width by its size, before AdoptMatrix's shape check (F10)
  Check(rejectedWith("does not match its shape",
                     [&, &k = narrowPk] {
                       engine2.DeserializePublicKey(
                           ldw::Serialize(k, engine2.Params()));
                     }),
        "a public key of the wrong width is rejected (its size)");
  Check(rejectedWith("does not match its shape",
                     [&, &k = narrowMsk] {
                       engine2.DeserializeMasterSecretKey(
                           ldw::Serialize(k, engine2.Params()));
                     }),
        "a master key of the wrong width is rejected (its size)");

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

  // A size that is huge but allocatable (2^26 elements) must be rejected
  // before anything is allocated (TODO.md "Hostile inputs"): the structure
  // check compares every declared size with a template of the right shape
  long rssBefore = PeakRssKb();
  uint64_t allocatable = uint64_t{1} << 26;
  std::memcpy(&hostile[lengthOffset], &allocatable, sizeof(allocatable));
  Check(ThrowsInvalid([&] { engine2.DeserializeUserSecretKey(hostile); }),
        "a blob declaring a huge but allocatable size is rejected");
  long grown = PeakRssKb() - rssBefore;
  std::cout << "    peak memory grew by " << grown / 1024 << " MB" << std::endl;
  Check(grown < 64 * 1024, "and nothing of that size was allocated");

  // A signal record whose declared length needs far more blocks than the
  // blob holds is rejected before any template of that size is built
  std::string longRecord = sigRecordBlob;
  size_t recordLengthOffset = 8 + std::strlen("ldw.SignalRecord") + 4 + 36;
  uint64_t manyValues = uint64_t{1} << 40;
  std::memcpy(&longRecord[recordLengthOffset], &manyValues, sizeof(manyValues));
  Check(ThrowsInvalid([&] { engine2.DeserializeSignalRecord(longRecord); }),
        "a signal record declaring 2^40 values is rejected");

  // Header checks that the structure check leaves to LoadTagged (its error
  // names the problem), for every type: another type's tag, another format
  // version
  std::cout << "[+] Header checks for every type" << std::endl;
  using Loader = std::function<void(const std::string &)>;
  std::vector<std::pair<std::string, Loader>> loaders = {
      {pkBlob, [&](const std::string &b) { engine2.DeserializePublicKey(b); }},
      {mskBlob,
       [&](const std::string &b) { engine2.DeserializeMasterSecretKey(b); }},
      {uskBlob,
       [&](const std::string &b) { engine2.DeserializeUserSecretKey(b); }},
      {keyCtBlob,
       [&](const std::string &b) { engine2.DeserializeCiphertext(b); }},
      {keyRecordBlob,
       [&](const std::string &b) { engine2.DeserializeEncryptionRecord(b); }},
      {sigCtBlob,
       [&](const std::string &b) { engine2.DeserializeSignalCiphertext(b); }},
      {sigRecordBlob,
       [&](const std::string &b) { engine2.DeserializeSignalRecord(b); }},
  };
  // A blob's type tag: its length (u64), then its characters
  auto tagOf = [](const std::string &b) {
    uint64_t length = 0;
    std::memcpy(&length, b.data(), sizeof(length));
    return b.substr(sizeof(length), length);
  };
  bool tagsChecked = true, versionsChecked = true;
  for (size_t i = 0; i < loaders.size(); ++i) {
    const auto &[blob, load] = loaders[i];
    const std::string &other = loaders[(i + 1) % loaders.size()].first;
    tagsChecked =
        tagsChecked && rejectedWith("expected a " + tagOf(blob) +
                                        " blob, got '" + tagOf(other) + "'",
                                    [&] { load(other); });
    uint64_t tagLength = tagOf(blob).size();
    std::string oldVersion = blob;
    uint32_t one = 1;
    std::memcpy(&oldVersion[8 + tagLength], &one, sizeof(one));
    versionsChecked = versionsChecked &&
                      rejectedWith("format version", [&] { load(oldVersion); });
  }
  Check(tagsChecked, "each type rejects another type's blob, naming both");
  Check(versionsChecked, "each type rejects another format version");
  std::string longTag = uskBlob;
  uint64_t tooLong = 1000;
  std::memcpy(&longTag[0], &tooLong, sizeof(tooLong));
  Check(rejectedWith("unreadable type tag",
                     [&] { engine2.DeserializeUserSecretKey(longTag); }),
        "a tag length beyond any type's is rejected before reading the tag");

  // The parameters block is checked before any shape, so the error names the
  // parameter: sigma (same shapes), and q (a 50-bit modulus, width 7)
  PKEConfig otherSigma = config;
  otherSigma.sigma = 2 * config.sigma;
  CryptoEngine noisier(otherSigma);
  Check(
      rejectedWith("sigma", [&] { noisier.DeserializeUserSecretKey(uskBlob); }),
      "a key from another sigma is rejected, naming sigma");
  PKEConfig otherModulus = config;
  otherModulus.bitSize = 50;
  CryptoEngine smallerQ(otherModulus);
  Check(rejectedWith("made with q ",
                     [&] { smallerQ.DeserializeUserSecretKey(uskBlob); }),
        "a key from another modulus is rejected, naming q");

  // Coefficients are not structural bytes (the templates differ there), so a
  // coefficient >= q passes the structure check and is caught per polynomial
  {
    UserSecretKey forged{user.s_i};
    lbcrypto::DCRTPoly poly = forged.s_i(0, 0);
    lbcrypto::NativePoly tower = poly.GetElementAtIndex(0);
    tower[0] = tower.GetModulus();
    poly.SetElementAtIndex(0, std::move(tower));
    forged.s_i(0, 0) = poly;
    std::string forgedBlob = engine.Serialize(forged);
    Check(
        forgedBlob.size() == uskBlob.size() &&
            rejectedWith("coefficient >= q",
                         [&] { engine2.DeserializeUserSecretKey(forgedBlob); }),
        "a coefficient equal to q is rejected");
  }

  // The structure templates are cached per shape, at most 16 at a time:
  // loading 20 signal records of different lengths (distinct shapes) twice
  // loads every one correctly across the cache's clears
  std::vector<std::string> records;
  for (size_t length = 1; length <= 20; ++length) {
    records.push_back(engine.Serialize(
        engine.EncryptSignal(pk, std::vector<double>(length, 1.0)).second));
  }
  bool cachedLoads = true;
  for (size_t round = 0; round < 2; ++round) {
    for (size_t i = 0; i < records.size(); ++i) {
      cachedLoads = cachedLoads &&
                    engine2.DeserializeSignalRecord(records[i]).length == i + 1;
    }
  }
  Check(cachedLoads, "20 shapes load twice, correctly across the template "
                     "cache's clears");
  // The bound itself: a 10-block record's template is 10 l N 8 bytes =
  // 1.3 MB, and 64 lengths of 10 blocks are 64 distinct shapes. An unbounded
  // cache keeps 64 templates (84 MB); the bounded one at most 16 (21 MB),
  // plus each load's transient blob, templates and record (~8 MB)
  {
    ldw::SignalRecord tenBlocks =
        engine.EncryptSignal(pk, std::vector<double>(10 * slots, 1.0)).second;
    long rssBefore = CurrentRssKb();
    bool loads = true;
    for (size_t i = 0; i < 64; ++i) {
      ldw::SignalRecord shaped{9 * slots + 1 + i, tenBlocks.blocks};
      loads =
          loads &&
          engine2.DeserializeSignalRecord(engine.Serialize(shaped)).length ==
              shaped.length;
    }
    long grown = CurrentRssKb() - rssBefore;
    std::cout << "    64 shapes of 1.3 MB: resident memory grew by "
              << grown / 1024 << " MB" << std::endl;
    Check(loads && grown < 48 * 1024,
          "the template cache is bounded (64 large shapes keep < 48 MB)");
  }

  // Bit-identical round trips (A17): every type, loaded into a second engine
  // and serialized again, gives the same bytes; loaded polynomials are in
  // EVALUATION format on the loading engine's ring
  std::cout << "[+] Round trips and layout" << std::endl;
  Check(engine2.Serialize(engine2.DeserializePublicKey(pkBlob)) == pkBlob &&
            engine2.Serialize(engine2.DeserializeMasterSecretKey(mskBlob)) ==
                mskBlob &&
            engine2.Serialize(engine2.DeserializeUserSecretKey(uskBlob)) ==
                uskBlob &&
            engine2.Serialize(engine2.DeserializeCiphertext(keyCtBlob)) ==
                keyCtBlob &&
            engine2.Serialize(engine2.DeserializeEncryptionRecord(
                keyRecordBlob)) == keyRecordBlob &&
            engine2.Serialize(engine2.DeserializeSignalCiphertext(sigCtBlob)) ==
                sigCtBlob &&
            engine2.Serialize(engine2.DeserializeSignalRecord(sigRecordBlob)) ==
                sigRecordBlob,
        "every type re-serializes bit-identically after loading");
  Check(usk2.s_i(0, 0).GetFormat() == Format::EVALUATION &&
            usk2.s_i(0, 0).GetParams().get() == engine2.GetRingParams().get() &&
            sigCt2.blocks[2].c1.GetParams().get() ==
                engine2.GetRingParams().get(),
        "loaded polynomials are in EVALUATION format on the engine's ring");

  // The blob's header (A17): u64 tag length, the tag, u32 version 2, then
  // the 36-byte parameters block (N u32, q u64, base i64, sigma f64, scale
  // f64); ldw::Serialize writes the parameters it is given
  {
    auto header = [](const std::string &blob, const std::string &tag,
                     const ldw::EngineParams &p) {
      size_t pos = 0;
      auto read = [&](void *out, size_t n) {
        std::memcpy(out, blob.data() + pos, n);
        pos += n;
      };
      uint64_t tagLength = 0;
      read(&tagLength, 8);
      bool ok = tagLength == tag.size() && blob.compare(8, tagLength, tag) == 0;
      pos += tagLength;
      uint32_t version = 0;
      ldw::EngineParams got;
      read(&version, 4);
      read(&got.N, 4);
      read(&got.q, 8);
      read(&got.base, 8);
      read(&got.sigma, 8);
      read(&got.scale, 8);
      return ok && version == 2 && got.N == p.N && got.q == p.q &&
             got.base == p.base && got.sigma == p.sigma && got.scale == p.scale;
    };
    ldw::EngineParams other = engine.Params();
    other.scale = 3 * other.scale;
    Check(header(uskBlob, "ldw.UserSecretKey", engine.Params()) &&
              header(sigRecordBlob, "ldw.SignalRecord", engine.Params()) &&
              header(ldw::Serialize(user, other), "ldw.UserSecretKey", other),
          "a blob starts with its tag, version 2 and the 36-byte parameters "
          "block; ldw::Serialize writes the parameters given");
  }

  // Header and size rejections (A17, A23)
  {
    bool prefixes = true;
    for (size_t length :
         {size_t{0}, size_t{1}, size_t{7}, size_t{8}, size_t{20}, size_t{64},
          size_t{65}, size_t{69}, size_t{100}, size_t{1000}, uskBlob.size() / 2,
          uskBlob.size() - 8, uskBlob.size() - 1}) {
      prefixes = prefixes && ThrowsInvalid([&] {
                   engine2.DeserializeUserSecretKey(uskBlob.substr(0, length));
                 });
    }
    Check(prefixes && ThrowsInvalid([&] {
            engine2.DeserializeUserSecretKey(uskBlob + std::string(1, '\0'));
          }),
          "the empty blob, every sampled prefix and a trailing byte are "
          "rejected");
    std::string newer = uskBlob;
    uint32_t three = 3;
    std::memcpy(&newer[8 + std::strlen("ldw.UserSecretKey")], &three, 4);
    std::string tag65 = uskBlob;
    uint64_t sixtyFive = 65;
    std::memcpy(&tag65[0], &sixtyFive, 8);
    Check(rejectedWith("format version",
                       [&] { engine2.DeserializeUserSecretKey(newer); }) &&
              rejectedWith("unreadable type tag",
                           [&] { engine2.DeserializeUserSecretKey(tag65); }),
          "format version 3 and a tag length of 65 are rejected");
  }
  {
    // Each parameter mismatch names the parameter and both values
    auto message = [](auto load) {
      try {
        load();
      } catch (const std::invalid_argument &e) {
        return std::string(e.what());
      }
      return std::string();
    };
    std::string q1 = std::to_string(engine.Params().q),
                q2 = std::to_string(smallerQ.Params().q);
    Check(message([&] { otherEngine.DeserializeUserSecretKey(uskBlob); }) ==
                  "the UserSecretKey blob was made with N 2048, this engine "
                  "uses 4096" &&
              message([&] { smallerQ.DeserializeUserSecretKey(uskBlob); }) ==
                  "the UserSecretKey blob was made with q " + q1 +
                      ", this engine uses " + q2 &&
              message([&] { wide.DeserializeUserSecretKey(uskBlob); }) ==
                  "the UserSecretKey blob was made with base 1024, this "
                  "engine uses 2048" &&
              message([&] { noisier.DeserializeUserSecretKey(uskBlob); }) ==
                  "the UserSecretKey blob was made with sigma 3.19, this "
                  "engine uses 6.38" &&
              message([&] {
                rescaled.DeserializeCiphertext(keyCtBlob);
              }).find("the Ciphertext blob was made with scale ") == 0,
          "each parameter mismatch names the parameter and both values");
    // Delta is compared exactly: the next double up is another Delta
    PKEConfig nextScale = config;
    nextScale.scale = std::nextafter(config.scale, 2 * config.scale);
    CryptoEngine nudged(nextScale);
    Check(rejectedWith("scale",
                       [&] { nudged.DeserializeCiphertext(keyCtBlob); }) &&
              rejectedWith(
                  "scale",
                  [&] { nudged.DeserializeSignalRecord(sigRecordBlob); }),
          "a Delta differing in the last bit rejects ciphertexts and records");
  }
  {
    // A coefficient of q - 1 is valid (the largest below q)
    UserSecretKey forged{user.s_i};
    lbcrypto::DCRTPoly poly = forged.s_i(0, 0);
    lbcrypto::NativePoly tower = poly.GetElementAtIndex(0);
    tower[0] = tower.GetModulus() - lbcrypto::NativeInteger(1);
    poly.SetElementAtIndex(0, std::move(tower));
    forged.s_i(0, 0) = poly;
    bool loads = true;
    try {
      engine2.DeserializeUserSecretKey(engine.Serialize(forged));
    } catch (const std::exception &) {
      loads = false;
    }
    Check(loads, "a coefficient equal to q - 1 is accepted");
  }
  {
    // A signal whose length disagrees with its block count is rejected on
    // load (N/2 values in 3 blocks). CheckStructure builds the template for
    // the declared length (1 block), so the blob is rejected by its size;
    // the loaders' later CheckBlockCount cannot be reached this way (F10)
    ldw::SignalCiphertext shortCt{slots, sigCt.blocks};
    ldw::SignalRecord shortRecord{slots, sigRecord.blocks};
    Check(rejectedWith("does not match its shape",
                       [&] {
                         engine2.DeserializeSignalCiphertext(
                             engine.Serialize(shortCt));
                       }) &&
              rejectedWith("does not match its shape",
                           [&] {
                             engine2.DeserializeSignalRecord(
                                 engine.Serialize(shortRecord));
                           }),
          "a signal blob whose length and block count disagree is rejected "
          "by its size (the structure check)");
  }

  // Byte-flip fuzz (A23, A17): flipping any header byte of a record blob
  // (tag length, tag, version, parameters) is rejected; a flipped declared
  // length is rejected unless the new length needs the same number of
  // blocks, where it is a valid record of that length;
  // flipping any byte anywhere either loads or throws invalid_argument,
  // never another exception. Seeded, deterministic
  std::cout << "[+] Byte-flip fuzz" << std::endl;
  {
    std::string recordBlob = engine.Serialize(keyRecord);
    std::string signalBlob = sigRecordBlob;
    size_t headerEnd = 8 + std::strlen("ldw.SignalRecord") + 4 + 36;
    bool headerRejected = true;
    for (size_t i = 0; i < headerEnd; ++i) {
      for (unsigned char mask : {0x01, 0x80}) {
        std::string flipped = signalBlob;
        flipped[i] = static_cast<char>(flipped[i] ^ mask);
        headerRejected = headerRejected && ThrowsInvalid([&] {
                           engine2.DeserializeSignalRecord(flipped);
                         });
      }
    }
    bool lengthChecked = true;
    for (size_t i = headerEnd; i < headerEnd + 8; ++i) {
      for (unsigned char mask : {0x01, 0x80}) {
        std::string flipped = signalBlob;
        flipped[i] = static_cast<char>(flipped[i] ^ mask);
        try {
          ldw::SignalRecord r = engine2.DeserializeSignalRecord(flipped);
          lengthChecked = lengthChecked && r.length != sigRecord.length &&
                          r.blocks.size() == sigRecord.blocks.size();
        } catch (const std::invalid_argument &) {
        }
      }
    }
    Check(headerRejected, "every flipped header byte of a SignalRecord blob "
                          "is rejected");
    Check(lengthChecked, "a flipped declared length loads only as a length "
                         "with the same block count");
    std::mt19937_64 fuzz(7);
    size_t loaded = 0, rejected = 0, other = 0;
    for (const std::string *blob : {&recordBlob, &uskBlob, &signalBlob}) {
      std::uniform_int_distribution<size_t> where(0, blob->size() - 1);
      for (int trial = 0; trial < 100; ++trial) {
        std::string flipped = *blob;
        size_t i = where(fuzz);
        flipped[i] = static_cast<char>(flipped[i] ^ (1 << (trial % 8)));
        try {
          if (blob == &uskBlob) {
            engine2.DeserializeUserSecretKey(flipped);
          } else if (blob == &recordBlob) {
            engine2.DeserializeEncryptionRecord(flipped);
          } else {
            engine2.DeserializeSignalRecord(flipped);
          }
          ++loaded;
        } catch (const std::invalid_argument &) {
          ++rejected;
        } catch (...) {
          ++other;
        }
      }
    }
    std::cout << "    300 random flips: " << loaded << " loaded, " << rejected
              << " rejected, " << other << " other exceptions" << std::endl;
    Check(other == 0, "a flipped byte anywhere either loads or is rejected "
                      "with invalid_argument");
  }

  return Finish("serialization");
}
