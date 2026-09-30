#pragma once

#include "lattice/dgsampling.h"
#include "lattice/trapdoor.h"
#include "math/dftransform.h"
#include "openfhe.h"
#include <functional>
#include <memory>
#include <string>
#include <utility>
#include <vector>

namespace ldw {

// Engine Configuration Parameters
struct PKEConfig {
  uint32_t N = 32768;     // Ring dimension (Polynomial degree)
  uint32_t M = 65536;     // Cyclotomic order (M = 2 * N)
  uint32_t numTowers = 1; // Single prime modulus tower
  uint32_t bitSize = 58;  // 58-bit prime modulus
  int64_t base = 1024;    // Gadget decomposition base B
  double sigma = 3.19;    // Narrow Gaussian standard deviation
  // Must stay false: GaussSamp always decomposes with non-balanced digits, so a
  // balanced trapdoor yields offsets with <a, g_i> != 0 (huge decryption
  // error).
  bool balanced = false;
  // Plaintext scaling factor Delta, calibrated so the per-coordinate watermark
  // has sigma_w = 0.05 pt (Eq 12) in the slot domain for the defaults above
  // (measured sigma at Delta=1: 5.67e12 +- 1%). Recalibrate if N, base or
  // sigma change. Eq 13 sizes Delta in the coefficient domain, which is
  // sqrt(N/2) too small.
  double scale = 1.136e14;
};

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

class CryptoEngine {
private:
  PKEConfig m_config;
  std::shared_ptr<lbcrypto::DCRTPoly::Params> m_ringParams;
  lbcrypto::DCRTPoly::DggType m_dgg;

  std::function<lbcrypto::DCRTPoly()> EvalZeroAllocator() const;

  // CKKS encoding: N/2 real values -> Delta-scaled plaintext polynomial via the
  // inverse canonical embedding (Sec 2.4)
  lbcrypto::DCRTPoly Encode(const std::vector<double> &values) const;
  // Inverse of Encode for a noisy Delta-scaled polynomial: centers mod q,
  // divides by Delta and returns the real parts of the N/2 slots
  std::vector<double> Decode(lbcrypto::DCRTPoly poly) const;
  // Decode(c1 - <c0, s_i>)
  std::vector<double> DecryptScaled(const UserSecretKey &usk,
                                    const Ciphertext &ct) const;

  // Deserialization helpers: rebuild a loaded object against this engine's
  // ring. Loaded matrices have no allocator (Matrix::operator= and cereal
  // don't restore it), and a blob from a different ring must be rejected.
  lbcrypto::DCRTPoly AdoptPoly(const lbcrypto::DCRTPoly &poly) const;
  lbcrypto::Matrix<lbcrypto::DCRTPoly>
  AdoptMatrix(const lbcrypto::Matrix<lbcrypto::DCRTPoly> &loaded) const;
  Ciphertext AdoptCiphertext(const Ciphertext &loaded) const;
  EncryptionRecord AdoptRecord(const EncryptionRecord &loaded) const;
  void CheckBlockCount(size_t length, size_t blocks) const;

public:
  explicit CryptoEngine(const PKEConfig &config = PKEConfig());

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
  // user's watermark. Use for layout coordinates.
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

  // Deserialization (see Serialize below). Each checks the blob's type tag and
  // format version, and that its polynomials belong to this engine's ring.
  // Throws std::invalid_argument on any mismatch or malformed input.
  PublicKey DeserializePublicKey(const std::string &bytes) const;
  UserSecretKey DeserializeUserSecretKey(const std::string &bytes) const;
  MasterSecretKey DeserializeMasterSecretKey(const std::string &bytes) const;
  Ciphertext DeserializeCiphertext(const std::string &bytes) const;
  SignalCiphertext DeserializeSignalCiphertext(const std::string &bytes) const;
  EncryptionRecord DeserializeEncryptionRecord(const std::string &bytes) const;
  SignalRecord DeserializeSignalRecord(const std::string &bytes) const;

  // Getters
  const PKEConfig &GetConfig() const { return m_config; }
  size_t SlotCount() const { return m_config.N / 2; }
  // No-wrap bound (Eq 14): the largest |value| Encrypt accepts. Encoded
  // coefficients never exceed max|value| * Delta, and decryption noise stays
  // far below one unit of Delta, so a margin of 1 keeps c1 - <c0, s_i> from
  // wrapping mod q. About 1267 pt with the default parameters.
  double MaxAbsValue() const;
  std::shared_ptr<lbcrypto::DCRTPoly::Params> GetRingParams() const {
    return m_ringParams;
  }
};

// Serialization to self-describing binary blobs (OpenFHE cereal binary archive,
// prefixed with a type tag and format version). The engine does not encrypt
// them: protecting MasterSecretKey, UserSecretKey and record blobs at rest is
// the caller's responsibility.
std::string Serialize(const PublicKey &obj);
std::string Serialize(const UserSecretKey &obj);
std::string Serialize(const MasterSecretKey &obj);
std::string Serialize(const Ciphertext &obj);
std::string Serialize(const SignalCiphertext &obj);
std::string Serialize(const EncryptionRecord &obj);
std::string Serialize(const SignalRecord &obj);

} // namespace ldw
