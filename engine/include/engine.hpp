#pragma once

#include "lattice/dgsampling.h"
#include "lattice/trapdoor.h"
#include "openfhe.h"
#include <functional>
#include <memory>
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
  double scale = 1e9; // Plaintext scaling factor Delta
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

struct Ciphertext {
  lbcrypto::Matrix<lbcrypto::DCRTPoly>
      c0; // Vector ciphertext component c0 = u*a + e1 (1 x l)
  lbcrypto::DCRTPoly
      c1; // Scalar ciphertext component c1 = u*b + e2 + Delta * pt
};

class CryptoEngine {
private:
  PKEConfig m_config;
  std::shared_ptr<lbcrypto::DCRTPoly::Params> m_ringParams;
  lbcrypto::DCRTPoly::DggType m_dgg;

  std::function<lbcrypto::DCRTPoly()> EvalZeroAllocator() const;

  // (c1 - <c0, s_i>) centered mod q and divided by Delta, one value per
  // coefficient
  std::vector<double> DecryptScaled(const UserSecretKey &usk,
                                    const Ciphertext &ct) const;

public:
  explicit CryptoEngine(const PKEConfig &config = PKEConfig());

  // Core Engine Operations
  // Keys are returned by value, never assigned into: OpenFHE's
  // Matrix::operator= does not copy the allocator, leaving the target unusable
  // for arithmetic.
  std::pair<PublicKey, MasterSecretKey> Setup();
  UserSecretKey UserKeyGen(const PublicKey &pk, const MasterSecretKey &msk);

  // Section 4.2 Operations
  Ciphertext Encrypt(const PublicKey &pk, const lbcrypto::DCRTPoly &pt);
  // Key path (Eq 4): rounds to the nearest integer, recovering pt exactly when
  // Delta dominates the noise. Use for the symmetric key K.
  lbcrypto::DCRTPoly DecryptKey(const UserSecretKey &usk,
                                const Ciphertext &ct) const;
  // Signal path (Eq 5): no rounding, so the result is pt + w_i where w_i is
  // the user's watermark. Use for layout coordinates.
  std::vector<double> DecryptSignal(const UserSecretKey &usk,
                                    const Ciphertext &ct) const;

  // Getters
  const PKEConfig &GetConfig() const { return m_config; }
  std::shared_ptr<lbcrypto::DCRTPoly::Params> GetRingParams() const {
    return m_ringParams;
  }
};

} // namespace ldw
