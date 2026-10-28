// pybind11 module ldw_engine._native: the CryptoEngine for Python.
//
// Keys, ciphertexts and records are opaque Python objects wrapping the C++
// structs (DECISIONS.md B2): engine methods take and return them, so nothing
// is re-parsed between calls. Each has to_bytes() (ldw::Serialize with the
// parameters it carries) and comes back with the matching Engine.load_*
// method, which runs the engine's hardened loader. Objects remember the
// parameters of the engine that made them (N, q, base, sigma, Delta), and
// every method rejects an object made with parameters it depends on that
// differ from the engine's (ldw::CheckParams: keys ignore Delta). Both
// std::invalid_argument and these checks surface as ValueError.
//
// The GIL stays held: the engine is not thread-safe (see engine.hpp).

#include "engine.hpp"

#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include <string>
#include <utility>
#include <vector>

namespace py = pybind11;

namespace {

ldw::PKEConfig MakeConfig(uint32_t N, uint32_t bitSize, int64_t base,
                          double sigma, double scale) {
  ldw::PKEConfig config;
  config.N = N;
  config.M = 2 * N;
  config.bitSize = bitSize;
  config.base = base;
  config.sigma = sigma;
  config.scale = scale;
  return config;
}

// An engine object as Python sees it: the C++ value plus the parameters of
// the engine that made (or loaded) it
template <typename T> struct Handle {
  T value;
  ldw::EngineParams params;
};

// Keys do not depend on Delta; ciphertexts and records do (DECISIONS.md B2)
template <typename T> constexpr ldw::ParamKind KindOf() {
  return ldw::ParamKind::Data;
}
template <> constexpr ldw::ParamKind KindOf<ldw::PublicKey>() {
  return ldw::ParamKind::Key;
}
template <> constexpr ldw::ParamKind KindOf<ldw::UserSecretKey>() {
  return ldw::ParamKind::Key;
}
template <> constexpr ldw::ParamKind KindOf<ldw::MasterSecretKey>() {
  return ldw::ParamKind::Key;
}

using PublicKey = Handle<ldw::PublicKey>;
using MasterKey = Handle<ldw::MasterSecretKey>;
using UserKey = Handle<ldw::UserSecretKey>;
using Ciphertext = Handle<ldw::Ciphertext>;
using SignalCiphertext = Handle<ldw::SignalCiphertext>;
using SignalRecord = Handle<ldw::SignalRecord>;

py::bytes Bytes(const std::string &blob) { return py::bytes(blob); }

template <typename T> py::bytes ToBytes(const Handle<T> &h) {
  return Bytes(ldw::Serialize(h.value, h.params));
}

std::string ParamsText(const ldw::EngineParams &p, ldw::ParamKind kind) {
  std::string text =
      "N = " + std::to_string(p.N) + ", q = " + std::to_string(p.q) +
      ", base = " + std::to_string(p.base) +
      ", sigma = " + py::str(py::float_(p.sigma)).cast<std::string>();
  if (kind == ldw::ParamKind::Data) {
    text += ", scale = " + py::str(py::float_(p.scale)).cast<std::string>();
  }
  return text;
}

// Python-facing wrapper over ldw::CryptoEngine
class PyEngine {
public:
  explicit PyEngine(const ldw::PKEConfig &config)
      : m_engine(config), m_params(m_engine.Params()) {}

  template <typename T>
  const T &Use(const Handle<T> &h, const char *what) const {
    ldw::CheckParams(h.params, m_params, KindOf<T>(), what);
    return h.value;
  }

  template <typename T> Handle<T> Wrap(T value) const {
    return {std::move(value), m_params};
  }

  py::tuple Setup() {
    auto [pk, msk] = m_engine.Setup();
    return py::make_tuple(Wrap(std::move(pk)), Wrap(std::move(msk)));
  }

  UserKey UserKeyGen(const PublicKey &pk, const MasterKey &msk) {
    return Wrap(
        m_engine.UserKeyGen(Use(pk, "public_key"), Use(msk, "master_key")));
  }

  Ciphertext Encrypt(const PublicKey &pk, const std::vector<double> &values) {
    // The single-block record is not needed by any caller: tracing works on
    // SignalRecords, and the key ciphertext is never traced
    return Wrap(m_engine.Encrypt(Use(pk, "public_key"), values).first);
  }

  std::vector<int64_t> DecryptKey(const UserKey &usk,
                                  const Ciphertext &ct) const {
    return m_engine.DecryptKey(Use(usk, "user_key"), Use(ct, "ciphertext"));
  }

  py::tuple EncryptSignal(const PublicKey &pk,
                          const std::vector<double> &values) {
    auto [ct, record] = m_engine.EncryptSignal(Use(pk, "public_key"), values);
    return py::make_tuple(Wrap(std::move(ct)), Wrap(std::move(record)));
  }

  std::vector<double> DecryptSignal(const UserKey &usk,
                                    const SignalCiphertext &ct) const {
    return m_engine.DecryptSignal(Use(usk, "user_key"), Use(ct, "ciphertext"));
  }

  std::vector<double> ExpectedWatermark(const SignalRecord &record,
                                        const UserKey &usk,
                                        const MasterKey &msk) const {
    return m_engine.ExpectedWatermark(
        Use(record, "record"), Use(usk, "user_key"), Use(msk, "master_key"));
  }

  std::vector<double> TraceScores(const std::vector<double> &residual,
                                  const SignalRecord &record,
                                  const std::vector<UserKey> &users,
                                  const MasterKey &msk) const {
    std::vector<ldw::UserSecretKey> keys;
    keys.reserve(users.size());
    for (const UserKey &usk : users) {
      keys.push_back(Use(usk, "user_keys"));
    }
    return m_engine.TraceScores(residual, Use(record, "record"), keys,
                                Use(msk, "master_key"));
  }

  double TraceDeviation(const std::vector<double> &residual,
                        const SignalRecord &record) const {
    return m_engine.TraceDeviation(residual, Use(record, "record"));
  }

  double TraceThreshold(const std::vector<double> &residual,
                        const SignalRecord &record, size_t n,
                        double epsilon) const {
    return m_engine.TraceThreshold(residual, Use(record, "record"), n, epsilon);
  }

  // Hardened loaders (DECISIONS.md A17)
  PublicKey LoadPublicKey(const std::string &b) const {
    return Wrap(m_engine.DeserializePublicKey(b));
  }
  MasterKey LoadMasterKey(const std::string &b) const {
    return Wrap(m_engine.DeserializeMasterSecretKey(b));
  }
  UserKey LoadUserKey(const std::string &b) const {
    return Wrap(m_engine.DeserializeUserSecretKey(b));
  }
  Ciphertext LoadCiphertext(const std::string &b) const {
    return Wrap(m_engine.DeserializeCiphertext(b));
  }
  SignalCiphertext LoadSignalCiphertext(const std::string &b) const {
    return Wrap(m_engine.DeserializeSignalCiphertext(b));
  }
  SignalRecord LoadSignalRecord(const std::string &b) const {
    return Wrap(m_engine.DeserializeSignalRecord(b));
  }

  py::dict Config() const {
    const ldw::PKEConfig &config = m_engine.GetConfig();
    py::dict d;
    d["N"] = config.N;
    d["bit_size"] = config.bitSize;
    d["base"] = config.base;
    d["sigma"] = config.sigma;
    d["scale"] = config.scale;
    return d;
  }

  const ldw::CryptoEngine &Get() const { return m_engine; }

private:
  ldw::CryptoEngine m_engine;
  ldw::EngineParams m_params;
};

// Registers an opaque object type: no Python constructor, to_bytes(), and a
// repr naming the parameters it depends on
template <typename T>
py::class_<Handle<T>> Opaque(py::module_ &m, const char *name,
                             const char *doc) {
  py::class_<Handle<T>> cls(m, name, doc);
  cls.def("to_bytes", &ToBytes<T>,
          "Serialize to bytes (type tag, format version, the engine "
          "parameters the object was made with, binary archive). "
          "Load them back with the matching Engine.load_* method. The bytes "
          "are not encrypted: protecting secret keys and records is the "
          "caller's job.")
      .def("__repr__", [name](const Handle<T> &h) {
        return std::string("<ldw_engine.") + name + " " +
               ParamsText(h.params, KindOf<T>()) + ">";
      });
  return cls;
}

} // namespace

PYBIND11_MODULE(_native, m) {
  m.doc() = "Lattice Decryption Watermarking engine (C++/OpenFHE).";

  const ldw::PKEConfig defaults;

  Opaque<ldw::PublicKey>(m, "PublicKey",
                         "The broadcaster's public key (a, b). Distributable.");
  Opaque<ldw::MasterSecretKey>(
      m, "MasterKey",
      "The broadcaster's master secret: s and the MP12 trapdoor. Needed to "
      "issue user keys and to trace; never leaves the broadcaster.");
  Opaque<ldw::UserSecretKey>(
      m, "UserKey",
      "A user's secret key s_i = s + g_i; its offset g_i is the user's "
      "watermark identity.");
  Opaque<ldw::Ciphertext>(
      m, "Ciphertext",
      "One ciphertext block (up to N/2 values), as used for the AES key K.");
  Opaque<ldw::SignalCiphertext>(
      m, "SignalCiphertext",
      "Any number of values in blocks of N/2 slots (the layout Signal).")
      .def_property_readonly(
          "length", [](const SignalCiphertext &h) { return h.value.length; },
          "Number of values encrypted.")
      .def_property_readonly(
          "blocks",
          [](const SignalCiphertext &h) { return h.value.blocks.size(); },
          "Number of ciphertext blocks.");
  Opaque<ldw::SignalRecord>(
      m, "SignalRecord",
      "The broadcaster's tracing data for a SignalCiphertext (e1 per block). "
      "Never sent to users.")
      .def_property_readonly(
          "length", [](const SignalRecord &h) { return h.value.length; },
          "Number of values in the matching SignalCiphertext.");

  py::class_<PyEngine>(m, "Engine",
                       "The lattice engine for one parameter set. Not "
                       "thread-safe: use it from one thread at a time.")
      .def(py::init([](uint32_t N, uint32_t bitSize, int64_t base, double sigma,
                       double scale) {
             return PyEngine(MakeConfig(N, bitSize, base, sigma, scale));
           }),
           py::kw_only(), py::arg("N") = defaults.N,
           py::arg("bit_size") = defaults.bitSize,
           py::arg("base") = defaults.base, py::arg("sigma") = defaults.sigma,
           py::arg("scale") = defaults.scale,
           "Create an engine.\n\n"
           "Args:\n"
           "    N: ring dimension, a power of two; N/2 values per block.\n"
           "    bit_size: bits of the single-limb modulus q.\n"
           "    base: gadget base, a power of two.\n"
           "    sigma: standard deviation of the narrow error distribution.\n"
           "    scale: the plaintext scale Delta; recalibrate with "
           "calibrate_scale when N, base or sigma change.\n\n"
           "Raises:\n"
           "    ValueError: an invalid or unsupported configuration.")
      .def("setup", &PyEngine::Setup,
           "Generate the broadcaster's keys.\n\n"
           "Returns:\n"
           "    (PublicKey, MasterKey)")
      .def("user_keygen", &PyEngine::UserKeyGen, py::arg("public_key"),
           py::arg("master_key"),
           "Issue a new user key s_i = s + g_i, with <a, g_i> = 0.\n\n"
           "Args:\n"
           "    public_key: the broadcaster's PublicKey.\n"
           "    master_key: the matching MasterKey.\n\n"
           "Returns:\n"
           "    UserKey")
      .def("encrypt", &PyEngine::Encrypt, py::arg("public_key"),
           py::arg("values"),
           "Encrypt up to N/2 values in one block (Eq 1), e.g. the bytes of "
           "the AES key K.\n\n"
           "Args:\n"
           "    public_key: the broadcaster's PublicKey.\n"
           "    values: at most slot_count floats, each |value| <= "
           "max_abs_value; zero-padded.\n\n"
           "Returns:\n"
           "    Ciphertext\n\n"
           "Raises:\n"
           "    ValueError: too many values, or one outside the no-wrap "
           "range.")
      .def("decrypt_key", &PyEngine::DecryptKey, py::arg("user_key"),
           py::arg("ciphertext"),
           "Key path (Eq 4): decrypt and round every slot.\n\n"
           "Args:\n"
           "    user_key: the user's UserKey.\n"
           "    ciphertext: a Ciphertext from encrypt.\n\n"
           "Returns:\n"
           "    list[int] of slot_count values (the padding decrypts to 0).")
      .def("encrypt_signal", &PyEngine::EncryptSignal, py::arg("public_key"),
           py::arg("values"),
           "Encrypt any number of values in blocks of N/2 (the layout "
           "Signal).\n\n"
           "Args:\n"
           "    public_key: the broadcaster's PublicKey.\n"
           "    values: floats, each |value| <= max_abs_value.\n\n"
           "Returns:\n"
           "    (SignalCiphertext, SignalRecord): the record stays with the "
           "broadcaster for tracing.")
      .def("decrypt_signal", &PyEngine::DecryptSignal, py::arg("user_key"),
           py::arg("ciphertext"),
           "Signal path (Eq 5): the values plus the user's watermark.\n\n"
           "Never publish these raw doubles: they are linear equations in "
           "the user key with almost no noise. Round them first, as the "
           "middleware does (DECISIONS.md C7).\n\n"
           "Args:\n"
           "    user_key: the user's UserKey.\n"
           "    ciphertext: a SignalCiphertext.\n\n"
           "Returns:\n"
           "    list[float] of ciphertext.length values.")
      .def("expected_watermark", &PyEngine::ExpectedWatermark,
           py::arg("record"), py::arg("user_key"), py::arg("master_key"),
           "The watermark -<e1, g_j>/Delta that a user's key adds to a "
           "signal (Eq 7, with the sign of Eq 3).\n\n"
           "Args:\n"
           "    record: the SignalRecord of the signal.\n"
           "    user_key: user j's UserKey.\n"
           "    master_key: the MasterKey (gives g_j = s_j - s).\n\n"
           "Returns:\n"
           "    list[float] of record.length values.")
      .def("trace_scores", &PyEngine::TraceScores, py::arg("residual"),
           py::arg("record"), py::arg("user_keys"), py::arg("master_key"),
           "Normalized scores S_j = <w_leak, w_exp,j> / <w_leak, w_leak> "
           "(Eqs 6-8, DECISIONS.md A14): about 1 for a leaker and for each "
           "member of an averaging coalition, about 0 for innocent users.\n\n"
           "Args:\n"
           "    residual: w_leak, the leaked values minus the originals "
           "(record.length floats).\n"
           "    record: the SignalRecord of the leaked signal.\n"
           "    user_keys: the UserKeys to score.\n"
           "    master_key: the MasterKey.\n\n"
           "Returns:\n"
           "    list[float], one score per user key.")
      .def("trace_deviation", &PyEngine::TraceDeviation, py::arg("residual"),
           py::arg("record"),
           "Sub-Gaussian parameter D of an innocent user's "
           "trace_scores(residual, ...) (DECISIONS.md A15): given the record "
           "and the residual, an innocent score is linear in that user's "
           "offset, so P(S_j >= t) <= exp(-t^2 / (2 D^2)), whatever the "
           "leakers did, provided OpenFHE's sampler meets its specification "
           "(offset_sigma). It holds for any residual vector, so scores of a "
           "transformed residual rescaled by a factor have D rescaled by the "
           "same factor.\n\n"
           "Args:\n"
           "    residual: the vector passed to trace_scores (record.length "
           "floats, not all zero).\n"
           "    record: the SignalRecord of the leaked signal.\n\n"
           "Returns:\n"
           "    float, D = offset_sigma * ||L^T residual|| / "
           "<residual, residual>.\n\n"
           "Raises:\n"
           "    ValueError: the residual has the wrong length or is zero.")
      .def("trace_threshold", &PyEngine::TraceThreshold, py::arg("residual"),
           py::arg("record"), py::arg("n"), py::arg("epsilon"),
           "Per-trace accusation threshold (DECISIONS.md A15): accuse user j "
           "if trace_scores(residual, ...)[j] exceeds "
           "trace_deviation(residual, record) * sqrt(2 ln(n / epsilon)). The "
           "probability of accusing any of n innocent users is then at most "
           "epsilon, for any leak or coalition.\n\n"
           "Args:\n"
           "    residual: the vector passed to trace_scores.\n"
           "    record: the SignalRecord of the leaked signal.\n"
           "    n: number of users scored.\n"
           "    epsilon: bound on the probability of accusing any innocent "
           "user, in (0, 1).\n\n"
           "Raises:\n"
           "    ValueError: as trace_deviation, or n is 0, or epsilon is "
           "outside (0, 1).")
      .def(
          "cross_block_factor",
          [](const PyEngine &self, size_t M) {
            return self.Get().CrossBlockFactor(M);
          },
          py::arg("M"),
          "The cross-block factor of an innocent score's variance for a "
          "signal of M values (DECISIONS.md A14): every block is decrypted "
          "with the same offset, so a leaker's watermark is correlated "
          "across blocks at the same slot. f = 1 + sum_k B_k (B_k - 1) / "
          "(2 (l + 1) M), with B_k the blocks covering slot k: 1 for one "
          "block, 1 + (B - 1)/(2(l + 1)) for B full blocks.\n\n"
          "Args:\n"
          "    M: number of values in the signal (0 gives 1).")
      .def(
          "accusation_threshold",
          [](const PyEngine &self, size_t M, size_t n, double epsilon,
             size_t cMax) {
            return self.Get().AccusationThreshold(M, n, epsilon, cMax);
          },
          py::arg("M"), py::arg("n"), py::arg("epsilon"), py::arg("c_max"),
          "A-priori estimate of trace_threshold before any leak, for "
          "planning (DECISIONS.md A15): "
          "sqrt(2 ln(n / epsilon)) * sqrt((1 + 1/l) * f * c_max / M) for a "
          "coalition of up to c_max users averaging their copies, with f = "
          "cross_block_factor(M). A Gaussian approximation, not a bound: "
          "accuse with trace_threshold.\n\n"
          "Args:\n"
          "    M: number of values in the signal.\n"
          "    n: number of users scored.\n"
          "    epsilon: target probability of accusing any innocent user, in "
          "(0, 1).\n"
          "    c_max: largest coalition size that averages its copies.\n\n"
          "Raises:\n"
          "    ValueError: M, n or c_max is 0, or epsilon is outside (0, 1).")
      .def("load_public_key", &PyEngine::LoadPublicKey, py::arg("data"),
           "Load a PublicKey from the bytes of its to_bytes() (DECISIONS.md "
           "A17, "
           "A23).\n\n"
           "Args:\n"
           "    data: the bytes, e.g. read from a file.\n\n"
           "Returns:\n"
           "    the PublicKey.\n\n"
           "Raises:\n"
           "    ValueError: the bytes are malformed or truncated, hold another "
           "type, or were made with engine parameters this engine does not "
           "accept (N, q, base or sigma differ).")
      .def("load_master_key", &PyEngine::LoadMasterKey, py::arg("data"),
           "Load a MasterKey from the bytes of its to_bytes() (DECISIONS.md "
           "A17, "
           "A23).\n\n"
           "Args:\n"
           "    data: the bytes, e.g. read from a file.\n\n"
           "Returns:\n"
           "    the MasterKey.\n\n"
           "Raises:\n"
           "    ValueError: the bytes are malformed or truncated, hold another "
           "type, or were made with engine parameters this engine does not "
           "accept (N, q, base or sigma differ).")
      .def("load_user_key", &PyEngine::LoadUserKey, py::arg("data"),
           "Load a UserKey from the bytes of its to_bytes() (DECISIONS.md A17, "
           "A23).\n\n"
           "Args:\n"
           "    data: the bytes, e.g. read from a file.\n\n"
           "Returns:\n"
           "    the UserKey.\n\n"
           "Raises:\n"
           "    ValueError: the bytes are malformed or truncated, hold another "
           "type, or were made with engine parameters this engine does not "
           "accept (N, q, base or sigma differ).")
      .def("load_ciphertext", &PyEngine::LoadCiphertext, py::arg("data"),
           "Load a Ciphertext from the bytes of its to_bytes() (DECISIONS.md "
           "A17, "
           "A23).\n\n"
           "Args:\n"
           "    data: the bytes, e.g. read from a file.\n\n"
           "Returns:\n"
           "    the Ciphertext.\n\n"
           "Raises:\n"
           "    ValueError: the bytes are malformed or truncated, hold another "
           "type, or were made with engine parameters this engine does not "
           "accept (N, q, base, sigma or scale differ).")
      .def("load_signal_ciphertext", &PyEngine::LoadSignalCiphertext,
           py::arg("data"),
           "Load a SignalCiphertext from the bytes of its to_bytes() "
           "(DECISIONS.md A17, "
           "A23).\n\n"
           "Args:\n"
           "    data: the bytes, e.g. read from a file.\n\n"
           "Returns:\n"
           "    the SignalCiphertext.\n\n"
           "Raises:\n"
           "    ValueError: the bytes are malformed or truncated, hold another "
           "type, or were made with engine parameters this engine does not "
           "accept (N, q, base, sigma or scale differ).")
      .def("load_signal_record", &PyEngine::LoadSignalRecord, py::arg("data"),
           "Load a SignalRecord from the bytes of its to_bytes() (DECISIONS.md "
           "A17, "
           "A23).\n\n"
           "Args:\n"
           "    data: the bytes, e.g. read from a file.\n\n"
           "Returns:\n"
           "    the SignalRecord.\n\n"
           "Raises:\n"
           "    ValueError: the bytes are malformed or truncated, hold another "
           "type, or were made with engine parameters this engine does not "
           "accept (N, q, base, sigma or scale differ).")
      .def_static(
          "calibrate_scale",
          [](uint32_t N, uint32_t bitSize, int64_t base, double sigma,
             double targetSigma) {
            return ldw::CryptoEngine::CalibrateScale(
                MakeConfig(N, bitSize, base, sigma, 1.0), targetSigma);
          },
          py::kw_only(), py::arg("N") = defaults.N,
          py::arg("bit_size") = defaults.bitSize,
          py::arg("base") = defaults.base, py::arg("sigma") = defaults.sigma,
          py::arg("target_sigma") = 0.05,
          "The scale Delta that gives a watermark of target_sigma per value "
          "for these parameters (one Setup, UserKeyGen and Encrypt at "
          "Delta = 1; about 1-2 s at N = 2^15).")
      .def_property_readonly(
          "slot_count", [](const PyEngine &e) { return e.Get().SlotCount(); },
          "Values per ciphertext block (N/2).")
      .def_property_readonly(
          "width", [](const PyEngine &e) { return e.Get().Width(); },
          "Width l of a, c0, s, s_i and e1 (gadget digits + 2).")
      .def_property_readonly(
          "offset_sigma",
          [](const PyEngine &e) { return e.Get().OffsetSigma(); },
          "Standard deviation of every coefficient of a user offset g_i "
          "(GaussSamp's spectral bound): the parameter trace_deviation rests "
          "on (DECISIONS.md A15).")
      .def_property_readonly(
          "max_abs_value",
          [](const PyEngine &e) { return e.Get().MaxAbsValue(); },
          "Largest |value| encrypt accepts (the no-wrap bound, Eq 14).")
      .def_property_readonly("config", &PyEngine::Config,
                             "The engine parameters as a dict.");
}
