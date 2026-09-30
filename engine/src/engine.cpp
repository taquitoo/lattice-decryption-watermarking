#include "engine.hpp"
#include <cmath>
#include <stdexcept>

namespace ldw {

using namespace lbcrypto;

CryptoEngine::CryptoEngine(const PKEConfig &config)
    : m_config(config), m_dgg(config.sigma) {
  // Decryption centers coefficients mod a single prime; multi-limb (CRT) would
  // need reconstruction first, and the design targets one 64-bit limb (Sec 7.2)
  if (m_config.numTowers != 1) {
    throw std::invalid_argument("CryptoEngine supports numTowers == 1 only");
  }
  // Instantiate ring parameters Z_q[X]/(X^N + 1)
  m_ringParams = std::make_shared<DCRTPoly::Params>(
      m_config.M, m_config.numTowers, m_config.bitSize);
}

std::function<DCRTPoly()> CryptoEngine::EvalZeroAllocator() const {
  // Capture the params by value: matrices keep this allocator and may outlive
  // the engine
  return [params = m_ringParams]() {
    return DCRTPoly(params, Format::EVALUATION, true);
  };
}

std::pair<PublicKey, MasterSecretKey> CryptoEngine::Setup() {
  // 1. Generate public matrix 'a' (1 x l) and MP12 trapdoor T
  auto trapdoorPair = RLWETrapdoorUtility<DCRTPoly>::TrapdoorGen(
      m_ringParams, m_config.sigma, m_config.base, m_config.balanced);
  const Matrix<DCRTPoly> &a = trapdoorPair.first;

  size_t l = a.GetCols(); // Length l of the Rank-1 MLWE

  // 2. Draw master secret key 's' (l x 1) from \chi_{err}
  Matrix<DCRTPoly> s(EvalZeroAllocator(), l, 1);
  for (size_t i = 0; i < l; ++i) {
    s(i, 0) = DCRTPoly(m_dgg, m_ringParams, Format::COEFFICIENT);
    s(i, 0).SetFormat(Format::EVALUATION);
  }

  // 3. Compute public scalar b = <a, s> + e_0
  DCRTPoly e_0(m_dgg, m_ringParams, Format::COEFFICIENT);
  e_0.SetFormat(Format::EVALUATION);

  Matrix<DCRTPoly> a_dot_s = a * s; // (1 x l) * (l x 1) -> (1 x 1)
  DCRTPoly b = a_dot_s(0, 0) + e_0;

  // Construct (not assign) so the matrices keep their allocators
  return {PublicKey{a, b}, MasterSecretKey{s, trapdoorPair.second}};
}

UserSecretKey CryptoEngine::UserKeyGen(const PublicKey &pk,
                                       const MasterSecretKey &msk) {
  // 1. Define zero-syndrome target polynomial u = 0
  DCRTPoly uZero(m_ringParams, Format::EVALUATION, true);

  // 2. Setup Gaussian perturbation bound parameters
  size_t k_digits = pk.a.GetCols() - 2;
  double c = (m_config.base + 1) * m_config.sigma;
  double s_bound = SPECTRAL_BOUND(m_config.N, k_digits, m_config.base);
  DCRTPoly::DggType dggLargeSigma(std::sqrt(s_bound * s_bound - c * c));

  // 3. Extract short offset vector g_i via MP12 Preimage Sampler
  Matrix<DCRTPoly> g_i = RLWETrapdoorUtility<DCRTPoly>::GaussSamp(
      m_config.N, k_digits, pk.a, msk.T, uZero, m_dgg, dggLargeSigma,
      m_config.base);

  // 4. Compute personalized user secret key s_i = s + g_i
  Matrix<DCRTPoly> s_i(EvalZeroAllocator(), pk.a.GetCols(), 1);
  for (size_t i = 0; i < pk.a.GetCols(); ++i) {
    g_i(i, 0).SetFormat(Format::EVALUATION);
    s_i(i, 0) = msk.s(i, 0) + g_i(i, 0);
  }

  return UserSecretKey{s_i};
}

Ciphertext CryptoEngine::Encrypt(const PublicKey &pk, const DCRTPoly &pt) {
  double effectiveDelta = m_config.scale;
  size_t l = pk.a.GetCols();

  // 1. Sample ephemeral scalar u in R_q from narrow error distribution
  // \chi_{err}
  DCRTPoly u(m_dgg, m_ringParams, Format::COEFFICIENT);
  u.SetFormat(Format::EVALUATION);

  // 2. Sample error vector e_1 in R_q^l and scalar error e_2 in R_q
  auto allocEvalZero = EvalZeroAllocator();
  Matrix<DCRTPoly> e1(allocEvalZero, 1, l);
  for (size_t col = 0; col < l; ++col) {
    DCRTPoly e1_elem(m_dgg, m_ringParams, Format::COEFFICIENT);
    e1_elem.SetFormat(Format::EVALUATION);
    e1(0, col) = e1_elem;
  }

  DCRTPoly e2(m_dgg, m_ringParams, Format::COEFFICIENT);
  e2.SetFormat(Format::EVALUATION);

  // 3. Compute c0 = u * a + e1 (1 x l matrix)
  Matrix<DCRTPoly> c0(allocEvalZero, 1, l);
  for (size_t col = 0; col < l; ++col) {
    c0(0, col) = (u * pk.a(0, col)) + e1(0, col);
  }

  // 4. Scale plaintext polynomial: Delta * pt
  DCRTPoly scaledPt = pt;
  scaledPt.SetFormat(Format::EVALUATION);
  uint64_t intDelta = static_cast<uint64_t>(effectiveDelta);
  scaledPt = scaledPt * intDelta;

  // 5. Compute c1 = u * b + e2 + Delta * pt
  DCRTPoly c1 = (u * pk.b) + e2 + scaledPt;

  return Ciphertext{c0, c1};
}

std::vector<double> CryptoEngine::DecryptScaled(const UserSecretKey &usk,
                                                const Ciphertext &ct) const {
  // 1. Compute inner product <c0, s_i> = c0 * s_i
  Matrix<DCRTPoly> innerProductMatrix = ct.c0 * usk.s_i;

  // 2. Compute unscaled decrypted polynomial pt'_i = c1 - <c0, s_i>
  // pt'_i = Delta * pt + e_sys - <e1, g_i>  (Eq 2)
  DCRTPoly pt_prime = ct.c1 - innerProductMatrix(0, 0);

  // 3. Transform to COEFFICIENT format for coefficient-wise operations
  pt_prime.SetFormat(Format::COEFFICIENT);

  // 4. Center each coefficient mod q and scale down by Delta (Eq 3):
  // m'_i = m + (e_sys - <e1, g_i>) / Delta
  const NativePoly &nativePoly = pt_prime.GetElementAtIndex(0);
  uint64_t q = nativePoly.GetModulus().ConvertToInt();
  uint64_t qHalf = q / 2;

  std::vector<double> scaled(nativePoly.GetLength());
  for (size_t j = 0; j < scaled.size(); ++j) {
    uint64_t val = nativePoly[j].ConvertToInt();
    int64_t signedVal =
        (val > qHalf) ? (static_cast<int64_t>(val) - static_cast<int64_t>(q))
                      : static_cast<int64_t>(val);
    scaled[j] = static_cast<double>(signedVal) / m_config.scale;
  }
  return scaled;
}

std::vector<double> CryptoEngine::DecryptSignal(const UserSecretKey &usk,
                                                const Ciphertext &ct) const {
  // Eq 5: keep full precision, the residual noise is the user's watermark
  return DecryptScaled(usk, ct);
}

DCRTPoly CryptoEngine::DecryptKey(const UserSecretKey &usk,
                                  const Ciphertext &ct) const {
  // Eq 4: round away the continuous noise to recover the exact plaintext
  std::vector<double> scaled = DecryptScaled(usk, ct);

  DCRTPoly pt(m_ringParams, Format::COEFFICIENT, true);
  NativePoly nativePoly = pt.GetElementAtIndex(0);
  int64_t q = static_cast<int64_t>(nativePoly.GetModulus().ConvertToInt());
  for (size_t j = 0; j < scaled.size(); ++j) {
    // Map the centered integer back to [0, q-1]
    int64_t rounded = std::llround(scaled[j]);
    nativePoly[j] = static_cast<uint64_t>(((rounded % q) + q) % q);
  }
  pt.SetElementAtIndex(0, nativePoly);
  return pt;
}

} // namespace ldw
