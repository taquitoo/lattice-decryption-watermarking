#include "engine.hpp"
#include <algorithm>
#include <cmath>
#include <complex>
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

  // Precompute the CKKS special-FFT tables (canonical embedding) for this ring
  DiscreteFourierTransform::Initialize(m_config.M, m_config.N / 2);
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

// Reduce a signed integer into [0, q-1]
static uint64_t ToModQ(int64_t x, int64_t q) {
  return static_cast<uint64_t>(((x % q) + q) % q);
}

double CryptoEngine::MaxAbsValue() const {
  double q = m_ringParams->GetModulus().ConvertToDouble();
  return q / 2 / m_config.scale - 1;
}

DCRTPoly CryptoEngine::Encode(const std::vector<double> &values) const {
  size_t slots = SlotCount();
  if (values.size() > slots) {
    throw std::invalid_argument("Encode: more values than slots (N/2)");
  }
  double maxAbs = MaxAbsValue();
  for (double v : values) {
    if (!(std::fabs(v) <= maxAbs)) {
      throw std::invalid_argument(
          "Encode: value outside the no-wrap range [-MaxAbsValue(), "
          "MaxAbsValue()]");
    }
  }

  // Inverse canonical embedding: slots -> complex coefficients z_i, where
  // coefficient i holds Re(z_i) and coefficient i + N/2 holds Im(z_i)
  std::vector<std::complex<double>> z(slots);
  for (size_t i = 0; i < values.size(); ++i) {
    z[i] = values[i];
  }
  DiscreteFourierTransform::FFTSpecialInv(z, m_config.M);

  DCRTPoly pt(m_ringParams, Format::COEFFICIENT, true);
  NativePoly nativePoly = pt.GetElementAtIndex(0);
  int64_t q = static_cast<int64_t>(nativePoly.GetModulus().ConvertToInt());
  for (size_t i = 0; i < slots; ++i) {
    nativePoly[i] = ToModQ(std::llround(z[i].real() * m_config.scale), q);
    nativePoly[i + slots] =
        ToModQ(std::llround(z[i].imag() * m_config.scale), q);
  }
  pt.SetElementAtIndex(0, nativePoly);
  pt.SetFormat(Format::EVALUATION);
  return pt;
}

std::vector<double> CryptoEngine::Decode(DCRTPoly poly) const {
  poly.SetFormat(Format::COEFFICIENT);
  const NativePoly &nativePoly = poly.GetElementAtIndex(0);
  uint64_t q = nativePoly.GetModulus().ConvertToInt();
  uint64_t qHalf = q / 2;

  // Center each coefficient mod q into [-q/2, q/2] and scale down by Delta
  auto centered = [&](size_t j) {
    uint64_t val = nativePoly[j].ConvertToInt();
    int64_t signedVal =
        (val > qHalf) ? (static_cast<int64_t>(val) - static_cast<int64_t>(q))
                      : static_cast<int64_t>(val);
    return static_cast<double>(signedVal) / m_config.scale;
  };

  size_t slots = SlotCount();
  std::vector<std::complex<double>> z(slots);
  for (size_t i = 0; i < slots; ++i) {
    z[i] = {centered(i), centered(i + slots)};
  }
  DiscreteFourierTransform::FFTSpecial(z, m_config.M);

  // Plaintexts are real; the imaginary parts carry only noise
  std::vector<double> values(slots);
  for (size_t i = 0; i < slots; ++i) {
    values[i] = z[i].real();
  }
  return values;
}

std::pair<Ciphertext, EncryptionRecord>
CryptoEngine::Encrypt(const PublicKey &pk, const std::vector<double> &values) {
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

  // 4. Encode the values into the Delta-scaled plaintext polynomial Delta * pt
  DCRTPoly scaledPt = Encode(values);

  // 5. Compute c1 = u * b + e2 + Delta * pt
  DCRTPoly c1 = (u * pk.b) + e2 + scaledPt;

  return {Ciphertext{c0, c1}, EncryptionRecord{e1}};
}

std::vector<double> CryptoEngine::DecryptScaled(const UserSecretKey &usk,
                                                const Ciphertext &ct) const {
  // pt'_i = c1 - <c0, s_i> = Delta * pt + e_sys - <e1, g_i>  (Eq 2), so the
  // decoded slots are m + (e_sys - <e1, g_i>) / Delta  (Eq 3)
  Matrix<DCRTPoly> innerProduct = ct.c0 * usk.s_i;
  return Decode(ct.c1 - innerProduct(0, 0));
}

std::vector<double> CryptoEngine::DecryptSignal(const UserSecretKey &usk,
                                                const Ciphertext &ct) const {
  // Eq 5: keep full precision, the residual noise is the user's watermark
  return DecryptScaled(usk, ct);
}

std::vector<int64_t> CryptoEngine::DecryptKey(const UserSecretKey &usk,
                                              const Ciphertext &ct) const {
  // Eq 4: round away the continuous noise to recover the exact plaintext
  std::vector<double> scaled = DecryptScaled(usk, ct);
  std::vector<int64_t> rounded(scaled.size());
  for (size_t i = 0; i < scaled.size(); ++i) {
    rounded[i] = std::llround(scaled[i]);
  }
  return rounded;
}

std::vector<double>
CryptoEngine::ExpectedWatermark(const EncryptionRecord &record,
                                const UserSecretKey &usk,
                                const MasterSecretKey &msk) const {
  // Recover the user's nullspace offset g_j = s_j - s
  size_t l = usk.s_i.GetRows();
  Matrix<DCRTPoly> g(EvalZeroAllocator(), l, 1);
  for (size_t i = 0; i < l; ++i) {
    g(i, 0) = usk.s_i(i, 0) - msk.s(i, 0);
  }

  // w_j = -<e1, g_j> / Delta, decoded to slots
  Matrix<DCRTPoly> e1DotG = record.e1 * g;
  return Decode(-e1DotG(0, 0));
}

void CryptoEngine::CheckBlockCount(size_t length, size_t blocks) const {
  size_t slots = SlotCount();
  if (blocks != (length + slots - 1) / slots) {
    throw std::invalid_argument("signal length does not match block count");
  }
}

std::pair<SignalCiphertext, SignalRecord>
CryptoEngine::EncryptSignal(const PublicKey &pk,
                            const std::vector<double> &values) {
  size_t slots = SlotCount();
  SignalCiphertext ct{values.size(), {}};
  SignalRecord record{values.size(), {}};
  for (size_t start = 0; start < values.size(); start += slots) {
    size_t stop = std::min(start + slots, values.size());
    auto [block, blockRecord] = Encrypt(
        pk, std::vector<double>(values.begin() + start, values.begin() + stop));
    ct.blocks.push_back(block);
    record.blocks.push_back(blockRecord);
  }
  return {ct, record};
}

std::vector<double>
CryptoEngine::DecryptSignal(const UserSecretKey &usk,
                            const SignalCiphertext &ct) const {
  CheckBlockCount(ct.length, ct.blocks.size());
  std::vector<double> values;
  values.reserve(ct.blocks.size() * SlotCount());
  for (const Ciphertext &block : ct.blocks) {
    std::vector<double> blockValues = DecryptSignal(usk, block);
    values.insert(values.end(), blockValues.begin(), blockValues.end());
  }
  values.resize(ct.length); // Drop the zero padding of the last block
  return values;
}

std::vector<double>
CryptoEngine::ExpectedWatermark(const SignalRecord &record,
                                const UserSecretKey &usk,
                                const MasterSecretKey &msk) const {
  CheckBlockCount(record.length, record.blocks.size());
  std::vector<double> w;
  w.reserve(record.blocks.size() * SlotCount());
  for (const EncryptionRecord &block : record.blocks) {
    std::vector<double> blockW = ExpectedWatermark(block, usk, msk);
    w.insert(w.end(), blockW.begin(), blockW.end());
  }
  w.resize(record.length);
  return w;
}

} // namespace ldw
