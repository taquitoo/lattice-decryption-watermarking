#pragma once

#include "lattice/dgsampling.h"
#include "lattice/trapdoor.h"
#include "math/dftransform.h"
#include "openfhe.h"
#include <complex>
#include <functional>
#include <map>
#include <memory>
#include <string>
#include <utility>
#include <vector>

// ldw = Lattice Decryption Watermarking. A dedicated namespace because
// OpenFHE (lbcrypto) has its own PublicKey and Ciphertext types.
namespace ldw {

// Engine Configuration Parameters
struct PKEConfig {
  uint32_t N = 32768;     // Ring dimension (Polynomial degree)
  uint32_t M = 65536;     // Cyclotomic order (M = 2 * N)
  uint32_t numTowers = 1; // Single prime modulus tower
  uint32_t bitSize = 58;  // 58-bit prime modulus
  int64_t base = 1024;    // Gadget decomposition base B
  double sigma = 3.19;    // Width of s, e0, u, e1, e2 and the trapdoor R (A29)
  // Must stay false: GaussSamp always decomposes with non-balanced digits, so a
  // balanced trapdoor yields offsets with <a, g_i> != 0 (huge decryption
  // error).
  bool balanced = false;
  // Plaintext scaling factor Delta, calibrated so the per-coordinate watermark
  // has sigma_w = 0.05 pt (Eq 12) in the slot domain for the defaults above
  // (measured sigma at Delta=1: 5.67e12 +- 1%). Recalibrate with
  // CryptoEngine::CalibrateScale if N, base or sigma change. Eq 13 sizes Delta
  // in the coefficient domain, which is sqrt(N/2) too small.
  double scale = 1.136e14;
};

// The engine parameters an object depends on (DECISIONS.md A17, B2). Keys
// (PublicKey, UserSecretKey, MasterSecretKey) depend on N, q, the gadget base
// and sigma: the trapdoor decomposes in the base itself, not only in its
// width. Ciphertexts and records also depend on the scale Delta, which they
// are encoded and decoded with. Keys stay usable across engines that differ
// only in Delta, so recalibrating Delta does not invalidate them.
struct EngineParams {
  uint32_t N = 0;
  uint64_t q = 0;
  int64_t base = 0;
  double sigma = 0;
  double scale = 0;
};
enum class ParamKind { Key, Data };
// Throws std::invalid_argument naming the first parameter `object` differs in
// from `engine` among those that matter for `kind`, e.g. "user_key was made
// with base 2048, this engine uses 1024". Doubles compare exactly: they always
// come from the same configuration (a store's config.json, a payload header).
void CheckParams(const EngineParams &object, const EngineParams &engine,
                 ParamKind kind, const std::string &what);

// Cryptographic Structures
struct PublicKey {
  lbcrypto::Matrix<lbcrypto::DCRTPoly> a; // Public vector (1 x l)
  lbcrypto::DCRTPoly b;                   // Scalar public polynomial
};

struct MasterSecretKey {
  lbcrypto::Matrix<lbcrypto::DCRTPoly> s; // Master secret key vector (l x 1)
  lbcrypto::RLWETrapdoorPair<lbcrypto::DCRTPoly> T; // MP12 trapdoor pair
};

struct UserSecretKey {
  lbcrypto::Matrix<lbcrypto::DCRTPoly>
      s_i; // Personalized user secret key vector (l x 1)
};

// Broadcaster-only data kept per ciphertext so the tracer can recompute each
// user's expected watermark (Sec 6.1, Eq 7). Never sent to users.
struct EncryptionRecord {
  lbcrypto::Matrix<lbcrypto::DCRTPoly> e1; // Encryption error vector (1 x l)
};

struct Ciphertext {
  lbcrypto::Matrix<lbcrypto::DCRTPoly>
      c0; // Vector ciphertext component c0 = u*a + e1 (1 x l)
  lbcrypto::DCRTPoly
      c1; // Scalar ciphertext component c1 = u*b + e2 + Delta * pt
};

// A layout signal longer than N/2 values, split into D = ceil(length / (N/2))
// ciphertext blocks (Sec 6.1, 8.3). The last block is zero-padded.
struct SignalCiphertext {
  size_t length;                  // Number of real values encrypted
  std::vector<Ciphertext> blocks; // D blocks of N/2 slots each
};

// Broadcaster-only tracing data for a SignalCiphertext, one record per block.
struct SignalRecord {
  size_t length;
  std::vector<EncryptionRecord> blocks;
};

// Threading: NOT thread-safe. Use engines from one thread at a time.
// OpenFHE keeps process-wide caches that it fills lazily without locks (the
// special-FFT tables filled by the constructor, and others such as NTT
// precomputations built on first use of a ring). Two engines with different
// rings used from two threads at once hung intermittently (3 of 6 runs);
// locking only the FFT tables did not fix it. See TODO.md before adding any
// parallelism.
class CryptoEngine {
private:
  PKEConfig m_config;
  std::shared_ptr<lbcrypto::DCRTPoly::Params> m_ringParams;
  lbcrypto::DCRTPoly::DggType m_dgg;
  size_t m_width; // l = gadget digits + 2, fixed by q and the gadget base

  // Throws std::invalid_argument for inconsistent or unsupported parameters
  static const PKEConfig &ValidatedConfig(const PKEConfig &config);

  std::function<lbcrypto::DCRTPoly()> EvalZeroAllocator() const;

  // CKKS encoding: N/2 real values -> Delta-scaled plaintext polynomial via the
  // inverse canonical embedding (Sec 2.4)
  lbcrypto::DCRTPoly Encode(const std::vector<double> &values) const;
  // Canonical embedding at the N/2 slot roots: centers the coefficients mod
  // q, divides by `scale` and returns poly(zeta^(5^k)) for each slot k
  std::vector<std::complex<double>> Embed(lbcrypto::DCRTPoly poly,
                                          double scale) const;
  // Inverse of Encode for a noisy Delta-scaled polynomial: the real parts of
  // Embed(poly, Delta)
  std::vector<double> Decode(lbcrypto::DCRTPoly poly) const;
  // Decode(c1 - <c0, s_i>)
  std::vector<double> DecryptScaled(const UserSecretKey &usk,
                                    const Ciphertext &ct) const;

  // Deserialization helpers: rebuild a loaded object against this engine's
  // ring. Loaded matrices have no allocator (Matrix::operator= and cereal
  // don't restore it), and a blob from a different ring must be rejected.
  // AdoptPoly validates the actual data (one tower of N coefficients below q)
  // and rebuilds it on m_ringParams; AdoptMatrix also enforces the expected
  // shape.
  lbcrypto::DCRTPoly AdoptPoly(const lbcrypto::DCRTPoly &poly) const;
  lbcrypto::Matrix<lbcrypto::DCRTPoly>
  AdoptMatrix(const lbcrypto::Matrix<lbcrypto::DCRTPoly> &loaded, size_t rows,
              size_t cols) const;
  Ciphertext AdoptCiphertext(const Ciphertext &loaded) const;
  EncryptionRecord AdoptRecord(const EncryptionRecord &loaded) const;
  void CheckBlockCount(size_t length, size_t blocks) const;

  // Hostile-size guard, run before a blob is parsed (TODO.md "Hostile
  // inputs"): every valid blob of a type and shape has the same bytes outside
  // the polynomial coefficients (tag, version, parameters, every declared
  // size, moduli, formats). Three templates of the expected shape, filled
  // with coefficient values whose bytes differ wherever a coefficient's can,
  // are serialized with the blob's own parameters; a blob that differs from
  // them at a byte where they all agree is rejected, so no declared size can
  // reach an allocation. `makeTemplate(value, length, params)` serializes a
  // template; multi-block types also read their declared length first.
  using TemplateFn = std::function<std::string(uint64_t value, uint64_t length,
                                               const EngineParams &params)>;
  void CheckStructure(const std::string &bytes, const char *tag, ParamKind kind,
                      size_t polysPerBlock,
                      const TemplateFn &makeTemplate) const;
  // The structural bytes of each shape, computed once per (type, parameters,
  // declared length): `bytes` is a template's serialization, `runs` the
  // [begin, end) ranges where every template agrees. Kept small (a loader
  // sees few shapes); the engine is single-threaded, so mutable is safe.
  struct StructureTemplate {
    std::string bytes;
    std::vector<std::pair<size_t, size_t>> runs;
  };
  mutable std::map<std::string, std::shared_ptr<const StructureTemplate>>
      m_structures;
  lbcrypto::DCRTPoly FilledPoly(uint64_t value) const;
  lbcrypto::Matrix<lbcrypto::DCRTPoly> FilledMatrix(size_t rows, size_t cols,
                                                    uint64_t value) const;

public:
  // Validates the configuration (M == 2N, N a power of two, base a power of
  // two, single tower, balanced == false, ...) and throws
  // std::invalid_argument otherwise.
  explicit CryptoEngine(const PKEConfig &config = PKEConfig());

  // Measures the slot-domain watermark sigma for `config` at Delta = 1 (one
  // Setup, UserKeyGen and Encrypt) and returns the Delta that gives
  // sigma_w = targetSigma. The watermark scales exactly as 1/Delta. Takes
  // about 1-2 s at N = 2^15; config.scale is ignored.
  static double CalibrateScale(const PKEConfig &config,
                               double targetSigma = 0.05);

  // Core Engine Operations
  // Keys are returned by value, never assigned into: OpenFHE's
  // Matrix::operator= does not copy the allocator, leaving the target unusable
  // for arithmetic.
  std::pair<PublicKey, MasterSecretKey> Setup();
  UserSecretKey UserKeyGen(const PublicKey &pk, const MasterSecretKey &msk);

  // Section 4.2 Operations, all in the slot domain (N/2 real values per
  // ciphertext). Encrypt zero-pads inputs shorter than SlotCount(); the record
  // stays with the broadcaster for tracing.
  std::pair<Ciphertext, EncryptionRecord>
  Encrypt(const PublicKey &pk, const std::vector<double> &values);
  // Key path (Eq 4): rounds each slot to the nearest integer, recovering
  // integer-valued plaintexts (e.g. the bytes of K) exactly.
  std::vector<int64_t> DecryptKey(const UserSecretKey &usk,
                                  const Ciphertext &ct) const;
  // Signal path (Eq 5): no rounding, so the result is m + w_i where w_i is the
  // user's watermark. Use for layout coordinates. Never publish the raw
  // doubles: re-encoded, they give c1 - <c0, s_i> almost exactly, i.e. linear
  // equations in s_i. Round them to a step of at least ~1e-9 (the middleware
  // uses 1e-6 pt, DECISIONS.md C7) before they leave the client.
  std::vector<double> DecryptSignal(const UserSecretKey &usk,
                                    const Ciphertext &ct) const;

  // Tracing (Sec 6.1): the watermark user j's key adds to this ciphertext,
  // -<e1, g_j> / Delta decoded to slots, with g_j = s_j - s. Eq 7 omits the
  // minus sign; this returns the value actually added by DecryptSignal (minus
  // the user-independent e_sys term), so the traitor's score is positive.
  std::vector<double> ExpectedWatermark(const EncryptionRecord &record,
                                        const UserSecretKey &usk,
                                        const MasterSecretKey &msk) const;

  // Whole-document signal API (Sec 5-6): splits values into blocks of N/2,
  // encrypts each, and returns exactly `length` values on the way back.
  std::pair<SignalCiphertext, SignalRecord>
  EncryptSignal(const PublicKey &pk, const std::vector<double> &values);
  std::vector<double> DecryptSignal(const UserSecretKey &usk,
                                    const SignalCiphertext &ct) const;
  std::vector<double> ExpectedWatermark(const SignalRecord &record,
                                        const UserSecretKey &usk,
                                        const MasterSecretKey &msk) const;

  // Tracing (Sec 6.1, Eqs 6-8): normalized correlation scores
  //   S_j = <w_leak, w_exp,j> / <w_leak, w_leak>
  // for each user, where leakedResidual = w_leak is the leaked layout minus
  // the original (Eq 6). The score is ~1 for a single leaker and also ~1 for
  // every member of a coalition that averaged its copies (spread
  // sqrt((1 + 1/l)(c - 1)/M) around it); innocent users are about
  // N(0, (1 + 1/l) c/M) for a coalition of size c, with
  // M = leakedResidual.size().
  std::vector<double> TraceScores(const std::vector<double> &leakedResidual,
                                  const SignalRecord &record,
                                  const std::vector<UserSecretKey> &users,
                                  const MasterSecretKey &msk) const;
  // Accusation threshold for one trace (DECISIONS.md A15): accuse user j if
  // S_j > TraceThreshold. Given the record (e1) and the residual v, an
  // innocent user's TraceScores(v) is linear in that user's offset,
  //   S_j = <h, g_j> / <v, v>,  h = L^T v,
  // where L is the known map g -> -Re sigma(<e1, g>) / Delta on the slots.
  // g_j comes from GaussSamp with a zero syndrome: a discrete Gaussian on the
  // lattice {g : <a, g> = 0} with standard deviation OffsetSigma(), which is
  // 0-subgaussian with that parameter (MP12, Lemma 2.8). That assumes
  // OpenFHE's sampler meets its specification (its output is within a small
  // statistical distance of that discrete Gaussian, with the spread
  // SPECTRAL_BOUND): measured, not proven (test_tracing checks the spread).
  // Given that, for any v,
  //   P(S_j >= t) <= exp(-t^2 / (2 * TraceDeviation(v)^2)),
  //   TraceDeviation(v) = OffsetSigma() * ||h|| / <v, v>,
  // and a union bound over n users gives
  //   TraceThreshold = TraceDeviation * sqrt(2 ln(n / epsilon))
  // (one-sided: only S_j > t accuses). v depends only on the leakers' keys,
  // e1 and e_sys, never on an innocent offset, so the bound holds whatever
  // the leakers did (averaging, noise, rounding, any coalition size) and for
  // any number of values. TraceDeviation(v) is the parameter of
  // TraceScores(v) for any vector v, so a caller that scores a transformed
  // residual and rescales the scores rescales the deviation alike. Guilty
  // users score ~1, so above 1 not even a single leaker can be accused;
  // coalition members are all caught only while it is about 1/2 or less
  // (DECISIONS.md A14).
  double TraceDeviation(const std::vector<double> &leakedResidual,
                        const SignalRecord &record) const;
  double TraceThreshold(const std::vector<double> &leakedResidual,
                        const SignalRecord &record, size_t n,
                        double epsilon) const;
  // The cross-block factor of an innocent score's variance for a signal of M
  // values (DECISIONS.md A14): every block is decrypted with the same offset,
  // so a leaker's watermark at slot k is correlated across the B_k blocks
  // covering it, and each ordered pair of them adds 1/(2(l + 1)) of a block's
  // own term:
  //   f = 1 + sum_k B_k (B_k - 1) / (2 (l + 1) M),
  // 1 for one block and 1 + (B - 1)/(2(l + 1)) for B full blocks. M = 0
  // gives 1.
  double CrossBlockFactor(size_t M) const;
  // A-priori estimate of TraceThreshold before any leak, for planning (the
  // M a document needs, the coalitions it can catch): for a coalition of up
  // to cMax users averaging their copies, innocent scores are close to
  // N(0, (1 + 1/l) * f * cMax / M) (the factor 1 + 1/l is the spread of
  // sum_c |sigma(e1_c)_k|^2, a chi-square with 2l degrees of freedom, and
  // f = CrossBlockFactor(M) the correlation between blocks), so
  //   sqrt(2 ln(n / epsilon)) * sqrt((1 + 1/l) * f * cMax / M).
  // A Gaussian approximation, not a bound: accuse with TraceThreshold.
  // Mirrors Eq 10: at 1, about half the coalition's members are caught (their
  // scores sum to exactly c, so below 1 at least one is); every member only up
  // to about 1/2, i.e. cMax <= M / (8 (1 + 1/l) f ln(n / epsilon)) (Eq 26's
  // margin, DECISIONS.md A14). For B blocks M / f tends to 2 (l + 1) N/2, so
  // the largest coalition caught levels off for long documents: past about
  // 2(l + 1) blocks a longer document adds little.
  double AccusationThreshold(size_t M, size_t n, double epsilon,
                             size_t cMax) const;

  // Serialization with this engine's parameters (see ldw::Serialize below)
  std::string Serialize(const PublicKey &obj) const;
  std::string Serialize(const UserSecretKey &obj) const;
  std::string Serialize(const MasterSecretKey &obj) const;
  std::string Serialize(const Ciphertext &obj) const;
  std::string Serialize(const SignalCiphertext &obj) const;
  std::string Serialize(const EncryptionRecord &obj) const;
  std::string Serialize(const SignalRecord &obj) const;

  // Deserialization. Each checks the blob's type tag and format version, its
  // parameters against this engine's (CheckParams: N, q, base and sigma for
  // keys, also Delta for ciphertexts and records), the expected matrix shapes
  // (width Width()), and that every polynomial is one tower of N coefficients
  // below this engine's q. Throws std::invalid_argument on any mismatch or
  // malformed input.
  PublicKey DeserializePublicKey(const std::string &bytes) const;
  UserSecretKey DeserializeUserSecretKey(const std::string &bytes) const;
  MasterSecretKey DeserializeMasterSecretKey(const std::string &bytes) const;
  Ciphertext DeserializeCiphertext(const std::string &bytes) const;
  SignalCiphertext DeserializeSignalCiphertext(const std::string &bytes) const;
  EncryptionRecord DeserializeEncryptionRecord(const std::string &bytes) const;
  SignalRecord DeserializeSignalRecord(const std::string &bytes) const;

  // Getters
  const PKEConfig &GetConfig() const { return m_config; }
  // N, q, base, sigma and Delta, as written into blobs and checked on load
  EngineParams Params() const;
  size_t SlotCount() const { return m_config.N / 2; }
  // Width l of a, c0, s, s_i and e1 (6 gadget digits + 2 with the defaults)
  size_t Width() const { return m_width; }
  // Standard deviation s of every coefficient of a user offset g_i: the
  // spectral bound GaussSamp is built for, about 2.72e7 with the defaults.
  // TraceDeviation's guarantee rests on it (DECISIONS.md A15)
  double OffsetSigma() const;
  // No-wrap bound (Eq 14): the largest |value| Encrypt accepts. Encoded
  // coefficients never exceed max|value| * Delta, and decryption noise stays
  // far below one unit of Delta, so a margin of 1 keeps c1 - <c0, s_i> from
  // wrapping mod q. About 1267 pt with the default parameters.
  double MaxAbsValue() const;
  std::shared_ptr<lbcrypto::DCRTPoly::Params> GetRingParams() const {
    return m_ringParams;
  }
};

// Serialization to self-describing binary blobs: a type tag, the format
// version, the parameters the object was made with (DECISIONS.md A17), then
// the OpenFHE cereal binary archive. `params` must be the parameters of the
// engine that made the object; CryptoEngine::Serialize passes its own, and the
// Python objects pass the parameters they carry. The engine does not encrypt
// blobs: protecting MasterSecretKey, UserSecretKey and record blobs at rest is
// the caller's responsibility.
std::string Serialize(const PublicKey &obj, const EngineParams &params);
std::string Serialize(const UserSecretKey &obj, const EngineParams &params);
std::string Serialize(const MasterSecretKey &obj, const EngineParams &params);
std::string Serialize(const Ciphertext &obj, const EngineParams &params);
std::string Serialize(const SignalCiphertext &obj, const EngineParams &params);
std::string Serialize(const EncryptionRecord &obj, const EngineParams &params);
std::string Serialize(const SignalRecord &obj, const EngineParams &params);

} // namespace ldw
