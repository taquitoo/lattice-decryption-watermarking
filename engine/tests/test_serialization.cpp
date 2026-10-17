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
  std::vector<UserSecretKey> users;
  for (int i = 0; i < 6; ++i) {
    users.push_back(engine.UserKeyGen(pk, msk));
  }
  std::mt19937_64 rng(42);
  std::uniform_real_distribution<double> coordDist(0.0, 842.0);
  size_t leaker = 1;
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
  std::vector<double> sigExp =
      engine.ExpectedWatermark(sigRecord, users[leaker], msk);
  // A different ring (N = 4096) for the cross-ring rejection check
  PKEConfig otherRing = config;
  otherRing.N = 4096;
  otherRing.M = 8192;
  CryptoEngine otherEngine(otherRing);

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
  Check(ThrowsInvalid([&] { otherEngine.DeserializeUserSecretKey(uskBlob); }),
        "a blob from a different ring is rejected");
  Check(ThrowsInvalid([&] {
          otherEngine.DeserializeUserSecretKey(
              ldw::Serialize(users[leaker], otherEngine.Params()));
        }),
        "with forged matching parameters, its polynomials are still rejected");
  Check(ThrowsInvalid([&] {
          engine2.DeserializeSignalCiphertext(
              sigCtBlob.substr(0, sigCtBlob.size() / 2));
        }),
        "a truncated blob is rejected");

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
  auto rejectedWith = [](const char *word, auto load) {
    try {
      load();
    } catch (const std::invalid_argument &e) {
      return std::string(e.what()).find(word) != std::string::npos;
    }
    return false;
  };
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
  bool tagsChecked = true, versionsChecked = true;
  for (size_t i = 0; i < loaders.size(); ++i) {
    const auto &[blob, load] = loaders[i];
    const std::string &other = loaders[(i + 1) % loaders.size()].first;
    tagsChecked =
        tagsChecked && rejectedWith("expected a", [&] { load(other); });
    uint64_t tagLength = 0;
    std::memcpy(&tagLength, blob.data(), sizeof(tagLength));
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
    UserSecretKey forged{users[leaker].s_i};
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
  // loading 20 signal records of different lengths (distinct shapes) and then
  // the first again still loads every one correctly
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
  Check(cachedLoads, "20 shapes load twice through the bounded template cache");

  return Finish("serialization");
}
