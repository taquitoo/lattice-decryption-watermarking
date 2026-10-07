// pybind11 module ldw_engine._native: the CryptoEngine for Python.
//
// Every key, ciphertext and record crosses the boundary as `bytes` produced by
// ldw::Serialize, and each method deserializes its inputs with the engine's
// hardened loaders, so nothing from Python reaches the scheme unchecked and no
// OpenFHE type leaks into Python. std::invalid_argument surfaces as ValueError.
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

py::bytes Bytes(const std::string &blob) { return py::bytes(blob); }

// Python-facing wrapper over ldw::CryptoEngine with bytes-only key and
// ciphertext arguments
class PyEngine {
public:
  explicit PyEngine(const ldw::PKEConfig &config) : m_engine(config) {}

  py::tuple Setup() {
    auto [pk, msk] = m_engine.Setup();
    return py::make_tuple(Bytes(ldw::Serialize(pk)),
                          Bytes(ldw::Serialize(msk)));
  }

  py::bytes UserKeyGen(const std::string &pk, const std::string &msk) {
    return Bytes(ldw::Serialize(
        m_engine.UserKeyGen(m_engine.DeserializePublicKey(pk),
                            m_engine.DeserializeMasterSecretKey(msk))));
  }

  py::tuple Encrypt(const std::string &pk, const std::vector<double> &values) {
    auto [ct, record] =
        m_engine.Encrypt(m_engine.DeserializePublicKey(pk), values);
    return py::make_tuple(Bytes(ldw::Serialize(ct)),
                          Bytes(ldw::Serialize(record)));
  }

  std::vector<int64_t> DecryptKey(const std::string &usk,
                                  const std::string &ct) const {
    return m_engine.DecryptKey(m_engine.DeserializeUserSecretKey(usk),
                               m_engine.DeserializeCiphertext(ct));
  }

  py::tuple EncryptSignal(const std::string &pk,
                          const std::vector<double> &values) {
    auto [ct, record] =
        m_engine.EncryptSignal(m_engine.DeserializePublicKey(pk), values);
    return py::make_tuple(Bytes(ldw::Serialize(ct)),
                          Bytes(ldw::Serialize(record)));
  }

  std::vector<double> DecryptSignal(const std::string &usk,
                                    const std::string &ct) const {
    return m_engine.DecryptSignal(m_engine.DeserializeUserSecretKey(usk),
                                  m_engine.DeserializeSignalCiphertext(ct));
  }

  std::vector<double> ExpectedWatermark(const std::string &record,
                                        const std::string &usk,
                                        const std::string &msk) const {
    return m_engine.ExpectedWatermark(m_engine.DeserializeSignalRecord(record),
                                      m_engine.DeserializeUserSecretKey(usk),
                                      m_engine.DeserializeMasterSecretKey(msk));
  }

  std::vector<double> TraceScores(const std::vector<double> &leakedResidual,
                                  const std::string &record,
                                  const std::vector<py::bytes> &users,
                                  const std::string &msk) const {
    std::vector<ldw::UserSecretKey> keys;
    keys.reserve(users.size());
    for (const py::bytes &usk : users) {
      keys.push_back(m_engine.DeserializeUserSecretKey(std::string(usk)));
    }
    return m_engine.TraceScores(leakedResidual,
                                m_engine.DeserializeSignalRecord(record), keys,
                                m_engine.DeserializeMasterSecretKey(msk));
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
};

} // namespace

PYBIND11_MODULE(_native, m) {
  m.doc() = "Lattice Decryption Watermarking engine (C++/OpenFHE). Keys, "
            "ciphertexts and records are bytes from the engine's serializer.";

  const ldw::PKEConfig defaults;

  py::class_<PyEngine>(m, "Engine")
      .def(py::init([](uint32_t N, uint32_t bitSize, int64_t base, double sigma,
                       double scale) {
             return PyEngine(MakeConfig(N, bitSize, base, sigma, scale));
           }),
           py::kw_only(), py::arg("N") = defaults.N,
           py::arg("bit_size") = defaults.bitSize,
           py::arg("base") = defaults.base, py::arg("sigma") = defaults.sigma,
           py::arg("scale") = defaults.scale,
           "Engine for the given parameters (defaults: production, N = "
           "2^15). Raises ValueError for an invalid configuration.")
      .def("setup", &PyEngine::Setup,
           "Broadcaster keys: returns (public_key, master_key) as bytes.")
      .def("user_keygen", &PyEngine::UserKeyGen, py::arg("pk"), py::arg("msk"),
           "A new user secret key s_i = s + g_i, as bytes.")
      .def("encrypt", &PyEngine::Encrypt, py::arg("pk"), py::arg("values"),
           "Encrypt up to N/2 values in one ciphertext: returns "
           "(ciphertext, record).")
      .def("decrypt_key", &PyEngine::DecryptKey, py::arg("usk"), py::arg("ct"),
           "Key path (Eq 4): decrypt and round each of the N/2 slots.")
      .def("encrypt_signal", &PyEngine::EncryptSignal, py::arg("pk"),
           py::arg("values"),
           "Encrypt any number of values in blocks of N/2: returns "
           "(signal_ciphertext, signal_record).")
      .def("decrypt_signal", &PyEngine::DecryptSignal, py::arg("usk"),
           py::arg("ct"),
           "Signal path (Eq 5): the values plus the user's watermark. Never "
           "publish these raw doubles: they are linear equations in the user "
           "key with almost no noise. Round them first, as the middleware "
           "does (DECISIONS.md C7).")
      .def("expected_watermark", &PyEngine::ExpectedWatermark,
           py::arg("record"), py::arg("usk"), py::arg("msk"),
           "The watermark -<e1, g_j>/Delta that user j's key adds to a "
           "signal (Eq 7, with the sign of Eq 3).")
      .def("trace_scores", &PyEngine::TraceScores, py::arg("residual"),
           py::arg("record"), py::arg("users"), py::arg("msk"),
           "Normalized scores <w_leak, w_exp,j> / <w_leak, w_leak> per user "
           "(Eqs 6-8): ~1 for a leaker, ~0 for innocent users.")
      .def_static("accusation_threshold",
                  &ldw::CryptoEngine::AccusationThreshold, py::arg("M"),
                  py::arg("n"), py::arg("epsilon"), py::arg("c_max"),
                  "Score threshold above which a user is accused.")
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
          "The scale Delta giving a watermark of target_sigma per value.")
      .def_property_readonly(
          "slot_count", [](const PyEngine &e) { return e.Get().SlotCount(); })
      .def_property_readonly("width",
                             [](const PyEngine &e) { return e.Get().Width(); })
      .def_property_readonly(
          "max_abs_value",
          [](const PyEngine &e) { return e.Get().MaxAbsValue(); })
      .def_property_readonly("config", &PyEngine::Config,
                             "The engine parameters as a dict.");
}
