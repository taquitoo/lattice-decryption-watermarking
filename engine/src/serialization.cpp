#include "engine.hpp"

#include "cereal/archives/binary.hpp"
#include "cereal/types/string.hpp"
#include "cereal/types/vector.hpp"

#include <cstdio>
#include <cstdlib>
#include <new>
#include <sstream>
#include <stdexcept>

namespace ldw {

using namespace lbcrypto;

// cereal hooks, found by ADL in namespace ldw
template <class Archive> void serialize(Archive &ar, PublicKey &obj) {
  ar(obj.a, obj.b);
}
template <class Archive> void serialize(Archive &ar, UserSecretKey &obj) {
  ar(obj.s_i);
}
template <class Archive> void serialize(Archive &ar, MasterSecretKey &obj) {
  ar(obj.s, obj.T);
}
template <class Archive> void serialize(Archive &ar, Ciphertext &obj) {
  ar(obj.c0, obj.c1);
}
template <class Archive> void serialize(Archive &ar, SignalCiphertext &obj) {
  uint64_t length = obj.length;
  ar(length, obj.blocks);
  obj.length = length;
}
template <class Archive> void serialize(Archive &ar, EncryptionRecord &obj) {
  ar(obj.e1);
}
template <class Archive> void serialize(Archive &ar, SignalRecord &obj) {
  uint64_t length = obj.length;
  ar(length, obj.blocks);
  obj.length = length;
}
template <class Archive> void serialize(Archive &ar, EngineParams &p) {
  ar(p.N, p.q, p.base, p.sigma, p.scale);
}

namespace {

// Shortest decimal text that reads back as exactly `x`
std::string ShortestText(double x) {
  char buf[32];
  for (int precision = 1; precision <= 17; ++precision) {
    std::snprintf(buf, sizeof(buf), "%.*g", precision, x);
    if (std::strtod(buf, nullptr) == x) {
      break;
    }
  }
  return buf;
}

} // namespace

void CheckParams(const EngineParams &object, const EngineParams &engine,
                 ParamKind kind, const std::string &what) {
  auto fail = [&](const char *name, const std::string &have,
                  const std::string &want) {
    throw std::invalid_argument(what + " was made with " + name + " " + have +
                                ", this engine uses " + want);
  };
  if (object.N != engine.N) {
    fail("N", std::to_string(object.N), std::to_string(engine.N));
  }
  if (object.q != engine.q) {
    fail("q", std::to_string(object.q), std::to_string(engine.q));
  }
  if (object.base != engine.base) {
    fail("base", std::to_string(object.base), std::to_string(engine.base));
  }
  if (object.sigma != engine.sigma) {
    fail("sigma", ShortestText(object.sigma), ShortestText(engine.sigma));
  }
  // Keys do not depend on Delta (DECISIONS.md B2)
  if (kind == ParamKind::Data && object.scale != engine.scale) {
    fail("scale", ShortestText(object.scale), ShortestText(engine.scale));
  }
}

namespace {

// Bump when the layout of any serialized struct changes. Version 2 added the
// parameters block after the version (DECISIONS.md A17).
constexpr uint32_t kFormatVersion = 2;

template <class T> constexpr ParamKind KindOf() { return ParamKind::Data; }
template <> constexpr ParamKind KindOf<PublicKey>() { return ParamKind::Key; }
template <> constexpr ParamKind KindOf<UserSecretKey>() {
  return ParamKind::Key;
}
template <> constexpr ParamKind KindOf<MasterSecretKey>() {
  return ParamKind::Key;
}

template <class T> const char *TypeTag();
template <> const char *TypeTag<PublicKey>() { return "ldw.PublicKey"; }
template <> const char *TypeTag<UserSecretKey>() { return "ldw.UserSecretKey"; }
template <> const char *TypeTag<MasterSecretKey>() {
  return "ldw.MasterSecretKey";
}
template <> const char *TypeTag<Ciphertext>() { return "ldw.Ciphertext"; }
template <> const char *TypeTag<SignalCiphertext>() {
  return "ldw.SignalCiphertext";
}
template <> const char *TypeTag<EncryptionRecord>() {
  return "ldw.EncryptionRecord";
}
template <> const char *TypeTag<SignalRecord>() { return "ldw.SignalRecord"; }

template <class T>
std::string SaveTagged(const T &obj, const EngineParams &params) {
  std::ostringstream os(std::ios::binary);
  {
    cereal::BinaryOutputArchive ar(os);
    EngineParams p = params;
    ar(std::string(TypeTag<T>()), kFormatVersion, p, obj);
  }
  return os.str();
}

// Loads the raw object after checking its parameters against the loading
// engine's; its matrices still lack allocators and its polynomials are
// unchecked until the engine adopts them
template <class T>
T LoadTagged(const std::string &bytes, const EngineParams &engine) {
  std::istringstream is(bytes, std::ios::binary);
  // Default-initialize: `T obj{}` would copy-list-initialize the Matrix members
  // through their explicit constructor. Every field is overwritten by the load.
  T obj;
  try {
    cereal::BinaryInputArchive ar(is);
    std::string tag;
    uint32_t version = 0;
    ar(tag, version);
    if (tag != TypeTag<T>()) {
      throw std::invalid_argument(std::string("expected a ") + TypeTag<T>() +
                                  " blob, got '" + tag + "'");
    }
    if (version != kFormatVersion) {
      throw std::invalid_argument("unsupported format version " +
                                  std::to_string(version));
    }
    EngineParams params;
    ar(params);
    // "ldw.PublicKey" -> "the PublicKey blob"
    CheckParams(params, engine, KindOf<T>(),
                std::string("the ") + (TypeTag<T>() + 4) + " blob");
    ar(obj);
  } catch (const cereal::Exception &e) {
    throw std::invalid_argument(std::string("malformed ") + TypeTag<T>() +
                                " blob: " + e.what());
  } catch (const std::bad_alloc &) {
    // A length prefix claimed an impossible size. Sizes that are huge but
    // still allocatable are not caught here (see TODO.md).
    throw std::invalid_argument(std::string("malformed ") + TypeTag<T>() +
                                " blob: declared size too large");
  } catch (const std::length_error &) {
    throw std::invalid_argument(std::string("malformed ") + TypeTag<T>() +
                                " blob: declared size too large");
  }
  return obj;
}

} // namespace

std::string Serialize(const PublicKey &obj, const EngineParams &params) {
  return SaveTagged(obj, params);
}
std::string Serialize(const UserSecretKey &obj, const EngineParams &params) {
  return SaveTagged(obj, params);
}
std::string Serialize(const MasterSecretKey &obj, const EngineParams &params) {
  return SaveTagged(obj, params);
}
std::string Serialize(const Ciphertext &obj, const EngineParams &params) {
  return SaveTagged(obj, params);
}
std::string Serialize(const SignalCiphertext &obj, const EngineParams &params) {
  return SaveTagged(obj, params);
}
std::string Serialize(const EncryptionRecord &obj, const EngineParams &params) {
  return SaveTagged(obj, params);
}
std::string Serialize(const SignalRecord &obj, const EngineParams &params) {
  return SaveTagged(obj, params);
}

std::string CryptoEngine::Serialize(const PublicKey &obj) const {
  return ldw::Serialize(obj, Params());
}
std::string CryptoEngine::Serialize(const UserSecretKey &obj) const {
  return ldw::Serialize(obj, Params());
}
std::string CryptoEngine::Serialize(const MasterSecretKey &obj) const {
  return ldw::Serialize(obj, Params());
}
std::string CryptoEngine::Serialize(const Ciphertext &obj) const {
  return ldw::Serialize(obj, Params());
}
std::string CryptoEngine::Serialize(const SignalCiphertext &obj) const {
  return ldw::Serialize(obj, Params());
}
std::string CryptoEngine::Serialize(const EncryptionRecord &obj) const {
  return ldw::Serialize(obj, Params());
}
std::string CryptoEngine::Serialize(const SignalRecord &obj) const {
  return ldw::Serialize(obj, Params());
}

DCRTPoly CryptoEngine::AdoptPoly(const DCRTPoly &poly) const {
  if (!poly.GetParams() || *poly.GetParams() != *m_ringParams) {
    throw std::invalid_argument(
        "serialized polynomial belongs to a different ring");
  }
  // Every stored polynomial is kept in NTT form by the engine
  if (poly.GetFormat() != Format::EVALUATION) {
    throw std::invalid_argument("serialized polynomial is not in EVALUATION");
  }

  // The declared params can match while the data itself doesn't: check the
  // tower count, the coefficient count and every coefficient's range
  if (poly.GetNumOfElements() != 1) {
    throw std::invalid_argument("serialized polynomial must have one tower");
  }
  const NativePoly &src = poly.GetElementAtIndex(0);
  if (src.IsEmpty() || src.GetLength() != m_config.N) {
    throw std::invalid_argument(
        "serialized polynomial does not have N coefficients");
  }

  // Rebuild on this engine's params so loaded objects share m_ringParams
  DCRTPoly out(m_ringParams, Format::EVALUATION, true);
  NativePoly dst = out.GetElementAtIndex(0);
  const NativeInteger &q = dst.GetModulus();
  if (src.GetModulus() != q) {
    throw std::invalid_argument(
        "serialized polynomial has a different modulus");
  }
  for (size_t j = 0; j < m_config.N; ++j) {
    if (src[j] >= q) {
      throw std::invalid_argument(
          "serialized polynomial has a coefficient >= q");
    }
    dst[j] = src[j];
  }
  out.SetElementAtIndex(0, std::move(dst));
  return out;
}

Matrix<DCRTPoly> CryptoEngine::AdoptMatrix(const Matrix<DCRTPoly> &loaded,
                                           size_t rows, size_t cols) const {
  const auto &data = loaded.GetData();
  bool shapeOk = loaded.GetRows() == rows && loaded.GetCols() == cols &&
                 data.size() == rows;
  for (const auto &row : data) {
    shapeOk = shapeOk && row.size() == cols;
  }
  if (!shapeOk) {
    throw std::invalid_argument(
        "serialized matrix is " + std::to_string(loaded.GetRows()) + "x" +
        std::to_string(loaded.GetCols()) + ", expected " +
        std::to_string(rows) + "x" + std::to_string(cols));
  }

  // Construct (not assign) so the matrix gets this engine's allocator
  Matrix<DCRTPoly> m(EvalZeroAllocator(), rows, cols);
  for (size_t r = 0; r < rows; ++r) {
    for (size_t c = 0; c < cols; ++c) {
      m(r, c) = AdoptPoly(data[r][c]);
    }
  }
  return m;
}

Ciphertext CryptoEngine::AdoptCiphertext(const Ciphertext &loaded) const {
  return Ciphertext{AdoptMatrix(loaded.c0, 1, m_width), AdoptPoly(loaded.c1)};
}

EncryptionRecord
CryptoEngine::AdoptRecord(const EncryptionRecord &loaded) const {
  return EncryptionRecord{AdoptMatrix(loaded.e1, 1, m_width)};
}

PublicKey CryptoEngine::DeserializePublicKey(const std::string &bytes) const {
  PublicKey loaded = LoadTagged<PublicKey>(bytes, Params());
  return PublicKey{AdoptMatrix(loaded.a, 1, m_width), AdoptPoly(loaded.b)};
}

UserSecretKey
CryptoEngine::DeserializeUserSecretKey(const std::string &bytes) const {
  UserSecretKey loaded = LoadTagged<UserSecretKey>(bytes, Params());
  return UserSecretKey{AdoptMatrix(loaded.s_i, m_width, 1)};
}

MasterSecretKey
CryptoEngine::DeserializeMasterSecretKey(const std::string &bytes) const {
  MasterSecretKey loaded = LoadTagged<MasterSecretKey>(bytes, Params());
  // The trapdoor rows hold one entry per gadget digit: l - 2
  return MasterSecretKey{
      AdoptMatrix(loaded.s, m_width, 1),
      RLWETrapdoorPair<DCRTPoly>(AdoptMatrix(loaded.T.m_r, 1, m_width - 2),
                                 AdoptMatrix(loaded.T.m_e, 1, m_width - 2))};
}

Ciphertext CryptoEngine::DeserializeCiphertext(const std::string &bytes) const {
  return AdoptCiphertext(LoadTagged<Ciphertext>(bytes, Params()));
}

SignalCiphertext
CryptoEngine::DeserializeSignalCiphertext(const std::string &bytes) const {
  SignalCiphertext loaded = LoadTagged<SignalCiphertext>(bytes, Params());
  CheckBlockCount(loaded.length, loaded.blocks.size());
  SignalCiphertext ct{loaded.length, {}};
  for (const Ciphertext &block : loaded.blocks) {
    ct.blocks.push_back(AdoptCiphertext(block));
  }
  return ct;
}

EncryptionRecord
CryptoEngine::DeserializeEncryptionRecord(const std::string &bytes) const {
  return AdoptRecord(LoadTagged<EncryptionRecord>(bytes, Params()));
}

SignalRecord
CryptoEngine::DeserializeSignalRecord(const std::string &bytes) const {
  SignalRecord loaded = LoadTagged<SignalRecord>(bytes, Params());
  CheckBlockCount(loaded.length, loaded.blocks.size());
  SignalRecord record{loaded.length, {}};
  for (const EncryptionRecord &block : loaded.blocks) {
    record.blocks.push_back(AdoptRecord(block));
  }
  return record;
}

} // namespace ldw
