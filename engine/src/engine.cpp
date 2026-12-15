#include "engine.hpp"
#include <algorithm>
#include <cmath>
#include <complex>
#include <sstream>
#include <stdexcept>

namespace ldw {

using namespace lbcrypto;

namespace {

bool IsPowerOfTwo(uint64_t x) { return x != 0 && (x & (x - 1)) == 0; }

} // namespace

const PKEConfig &CryptoEngine::ValidatedConfig(const PKEConfig &config) {
  auto require = [](bool ok, const char *what) {
    if (!ok) {
      throw std::invalid_argument(std::string("PKEConfig: ") + what);
    }
  };
  require(config.N >= 2 && IsPowerOfTwo(config.N),
          "N must be a power of two >= 2");
  require(config.M == 2 * config.N, "M must equal 2 * N");
  // Decryption centers coefficients mod a single prime; multi-limb (CRT) would
  // need reconstruction first, and the design targets one 64-bit limb (Sec 7.2)
  require(config.numTowers == 1, "numTowers must be 1");
  require(config.bitSize > std::log2(config.M) &&
              config.bitSize <= MAX_MODULUS_SIZE,
          "bitSize must be in (log2(M), MAX_MODULUS_SIZE]");
  require(config.base >= 2 && IsPowerOfTwo(config.base),
          "base must be a power of two >= 2");
  require(config.sigma > 0, "sigma must be positive");
  require(!config.balanced, "balanced must be false (GaussSamp uses "
                            "non-balanced digits)");
  require(config.scale > 0, "scale must be positive");
  return config;
}

CryptoEngine::CryptoEngine(const PKEConfig &config)
    : m_config(ValidatedConfig(config)), m_dgg(config.sigma) {
  // Instantiate ring parameters Z_q[X]/(X^N + 1). OpenFHE picks q as a
  // prime with bitSize bits and q = 1 (mod M) (NTT-friendly), searching
  // (2^(bitSize-1), 2^bitSize). For bitSize close to log2(M) that interval
  // holds only a few candidates k*M + 1 and possibly no prime: at
  // bitSize = log2(M) + 1 the only one is M + 1, prime only for M = 2, 4,
  // 16, 256, 65536 (Fermat primes), and OpenFHE then fails with its own
  // "LastPrime(): overflow" error. Whether a size works depends on M, so the
  // check is done by trying, and OpenFHE's error becomes invalid_argument
  // (DECISIONS.md A24).
  try {
    m_ringParams = std::make_shared<DCRTPoly::Params>(
        m_config.M, m_config.numTowers, m_config.bitSize);
  } catch (const std::exception &e) {
    throw std::invalid_argument(
        "PKEConfig: no prime q = 1 (mod M) with bitSize bits for M = " +
        std::to_string(m_config.M) +
        ", bitSize = " + std::to_string(m_config.bitSize) +
        " (raise bitSize; OpenFHE: " + e.what() + ")");
  }

  // l = ceil(log2(q) / log2(base)) gadget digits + 2 (the [1, a_hat] columns
  // of OpenFHE's MP12 ring trapdoor)
  size_t qBits = m_ringParams->GetModulus().GetMSB();
  size_t baseBits = static_cast<size_t>(__builtin_ctzll(m_config.base));
  m_width = (qBits + baseBits - 1) / baseBits + 2;

  // Precompute the CKKS special-FFT tables (canonical embedding) for this ring.
  // They go into a process-wide OpenFHE cache: see the threading note in
  // engine.hpp.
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
  if (l != m_width) {
    throw std::logic_error("TrapdoorGen width differs from Width()");
  }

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

  // 2. Setup Gaussian perturbation bound parameters. GaussSamp recomputes c
  // and s itself from OpenFHE's own SIGMA (~4.578, not our sigma = 3.19), and
  // samples the perturbation with Karney's method whenever sqrt(s^2 - c^2)
  // exceeds KARNEY_THRESHOLD (300), which always holds here, so it discards
  // dggLargeSigma. Computing c with lbcrypto::SIGMA keeps the width we pass
  // equal to the one it uses (DECISIONS.md A29).
  size_t k_digits = pk.a.GetCols() - 2;
  double c = (m_config.base + 1) * lbcrypto::SIGMA;
  double s_bound = OffsetSigma();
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

EngineParams CryptoEngine::Params() const {
  return {m_config.N, m_ringParams->GetModulus().ConvertToInt<uint64_t>(),
          m_config.base, m_config.sigma, m_config.scale};
}

DCRTPoly CryptoEngine::Encode(const std::vector<double> &values) const {
  size_t slots = SlotCount();
  if (values.size() > slots) {
    throw std::invalid_argument("Encode: more values than slots (N/2)");
  }
  double maxAbs = MaxAbsValue();
  for (size_t i = 0; i < values.size(); ++i) {
    if (!std::isfinite(values[i])) { // NaN and +-inf (DECISIONS.md A25)
      std::ostringstream msg;
      msg << "Encode: value[" << i << "] = " << values[i] << " is not finite";
      throw std::invalid_argument(msg.str());
    }
    if (!(std::fabs(values[i]) <= maxAbs)) {
      std::ostringstream msg;
      msg << "Encode: value[" << i << "] = " << values[i]
          << " is outside the no-wrap range [-" << maxAbs << ", " << maxAbs
          << "]";
      throw std::invalid_argument(msg.str());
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
  // Precision ceiling: z * Delta is a double, exact only up to 2^53, so a
  // coefficient above that (values beyond ~2^53/Delta, 79 pt at production)
  // loses its low bits: at most q/2^54 ~ 8 units per coefficient, about
  // 8 sqrt(N) / Delta ~ 1e-11 pt per value, far below the watermark. Tested
  // near MaxAbsValue in test_scheme. A larger Delta would raise the loss in
  // proportion.
  for (size_t i = 0; i < slots; ++i) {
    nativePoly[i] = ToModQ(std::llround(z[i].real() * m_config.scale), q);
    nativePoly[i + slots] =
        ToModQ(std::llround(z[i].imag() * m_config.scale), q);
  }
  pt.SetElementAtIndex(0, nativePoly);
  pt.SetFormat(Format::EVALUATION);
  return pt;
}

std::vector<std::complex<double>> CryptoEngine::Embed(DCRTPoly poly,
                                                      double scale) const {
  poly.SetFormat(Format::COEFFICIENT);
  const NativePoly &nativePoly = poly.GetElementAtIndex(0);
  uint64_t q = nativePoly.GetModulus().ConvertToInt();
  uint64_t qHalf = q / 2;

  // Center each coefficient mod q into [-q/2, q/2] and scale down
  auto centered = [&](size_t j) {
    uint64_t val = nativePoly[j].ConvertToInt();
    int64_t signedVal =
        (val > qHalf) ? (static_cast<int64_t>(val) - static_cast<int64_t>(q))
                      : static_cast<int64_t>(val);
    return static_cast<double>(signedVal) / scale;
  };

  size_t slots = SlotCount();
  std::vector<std::complex<double>> z(slots);
  for (size_t i = 0; i < slots; ++i) {
    z[i] = {centered(i), centered(i + slots)};
  }
  DiscreteFourierTransform::FFTSpecial(z, m_config.M);
  return z;
}

std::vector<double> CryptoEngine::Decode(DCRTPoly poly) const {
  std::vector<std::complex<double>> z = Embed(std::move(poly), m_config.scale);

  // Plaintexts are real; the imaginary parts carry only noise
  std::vector<double> values(z.size());
  for (size_t i = 0; i < z.size(); ++i) {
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

double CryptoEngine::CalibrateScale(const PKEConfig &config,
                                    double targetSigma) {
  if (!(targetSigma > 0)) {
    throw std::invalid_argument("CalibrateScale: targetSigma must be positive");
  }
  PKEConfig probeConfig = config;
  probeConfig.scale = 1;
  CryptoEngine probe(probeConfig);

  auto [pk, msk] = probe.Setup();
  UserSecretKey usk = probe.UserKeyGen(pk, msk);
  EncryptionRecord record = probe.Encrypt(pk, {}).second;
  std::vector<double> w = probe.ExpectedWatermark(record, usk, msk);

  double sumSq = 0;
  for (double v : w) {
    sumSq += v * v;
  }
  double sigmaAtUnitScale = std::sqrt(sumSq / w.size());
  return sigmaAtUnitScale / targetSigma;
}

std::vector<double> CryptoEngine::TraceScores(
    const std::vector<double> &leakedResidual, const SignalRecord &record,
    const std::vector<UserSecretKey> &users, const MasterSecretKey &msk) const {
  if (leakedResidual.size() != record.length) {
    throw std::invalid_argument(
        "TraceScores: residual length does not match the record");
  }
  double leakEnergy = 0;
  for (double v : leakedResidual) {
    leakEnergy += v * v;
  }
  if (!(leakEnergy > 0)) {
    throw std::invalid_argument("TraceScores: leaked residual is zero");
  }

  std::vector<double> scores;
  scores.reserve(users.size());
  for (const UserSecretKey &usk : users) {
    std::vector<double> expected = ExpectedWatermark(record, usk, msk);
    double correlation = 0;
    for (size_t i = 0; i < expected.size(); ++i) {
      correlation += leakedResidual[i] * expected[i];
    }
    scores.push_back(correlation / leakEnergy);
  }
  return scores;
}

double CryptoEngine::OffsetSigma() const {
  // The s that GaussSamp's perturbation targets (OpenFHE's convention: a
  // standard deviation), so that every coefficient of g_i has standard
  // deviation s. UserKeyGen samples with it, so the bound and the sampler
  // cannot drift apart.
  return SPECTRAL_BOUND(m_config.N, m_width - 2, m_config.base);
}

double CryptoEngine::TraceDeviation(const std::vector<double> &leakedResidual,
                                    const SignalRecord &record) const {
  if (leakedResidual.size() != record.length) {
    throw std::invalid_argument(
        "TraceDeviation: residual length does not match the record");
  }
  CheckBlockCount(record.length, record.blocks.size());
  double leakEnergy = 0;
  for (double v : leakedResidual) {
    leakEnergy += v * v;
  }
  if (!(leakEnergy > 0)) {
    throw std::invalid_argument("TraceDeviation: leaked residual is zero");
  }

  // h = L^T w for L: g -> -Re sigma(<e1, g>) / Delta on the slots. Every
  // block is decrypted with the same offset g, so L stacks one map per block
  // and h = sum_b L_b^T w_b. Component c of L_b g is
  // -Re(sigma(e1_{b,c}) . V g_c) / Delta, with V the N/2 x N slot Vandermonde
  // matrix (the same for every block); with the conjugate rows it is the full
  // canonical embedding W, W^H W = N I, so ||Re(V^T a)||^2 = N/2 ||a||^2 and
  //   ||h||^2 = N/2 / Delta^2 * sum_c sum_k |sum_b sigma(e1_{b,c})_k
  //   w_{b,k}|^2.
  // The blocks must be summed before the norm: their cross terms do not
  // cancel (summing per-block norms was off by ~1% on two blocks).
  size_t slots = SlotCount();
  size_t width = record.blocks.empty() ? 0 : record.blocks[0].e1.GetCols();
  std::vector<std::vector<std::complex<double>>> acc(
      width, std::vector<std::complex<double>>(slots));
  for (size_t b = 0; b < record.blocks.size(); ++b) {
    const Matrix<DCRTPoly> &e1 = record.blocks[b].e1;
    size_t stop = std::min(slots, record.length - b * slots);
    for (size_t c = 0; c < width; ++c) {
      std::vector<std::complex<double>> emb = Embed(e1(0, c), 1.0);
      for (size_t k = 0; k < stop; ++k) {
        acc[c][k] += emb[k] * leakedResidual[b * slots + k];
      }
    }
  }
  double weighted = 0;
  for (const auto &component : acc) {
    for (const std::complex<double> &a : component) {
      weighted += std::norm(a);
    }
  }
  double normH =
      std::sqrt(static_cast<double>(slots) * weighted) / m_config.scale;
  return OffsetSigma() * normH / leakEnergy;
}

double CryptoEngine::TraceThreshold(const std::vector<double> &leakedResidual,
                                    const SignalRecord &record, size_t n,
                                    double epsilon) const {
  if (n == 0 || !(epsilon > 0 && epsilon < 1)) {
    throw std::invalid_argument(
        "TraceThreshold: need n > 0 and 0 < epsilon < 1");
  }
  return TraceDeviation(leakedResidual, record) *
         std::sqrt(2 * std::log(static_cast<double>(n) / epsilon));
}

double CryptoEngine::CrossBlockFactor(size_t M) const {
  if (M == 0) {
    return 1.0;
  }
  // B_k is full + 1 for the first `rest` slots and full for the others; each
  // slot contributes B_k (B_k - 1) ordered pairs of blocks
  size_t slots = SlotCount();
  double full = static_cast<double>(M / slots);
  double rest = static_cast<double>(M % slots);
  double pairs = rest * (full + 1) * full +
                 (static_cast<double>(slots) - rest) * full * (full - 1);
  return 1.0 + pairs / (2.0 * static_cast<double>(m_width + 1) *
                        static_cast<double>(M));
}

double CryptoEngine::AccusationThreshold(size_t M, size_t n, double epsilon,
                                         size_t cMax) const {
  if (M == 0 || n == 0 || cMax == 0 || !(epsilon > 0 && epsilon < 1)) {
    throw std::invalid_argument("AccusationThreshold: need M, n, cMax > 0 "
                                "and 0 < epsilon < 1");
  }
  double z = std::sqrt(2 * std::log(static_cast<double>(n) / epsilon));
  double spread = 1.0 + 1.0 / static_cast<double>(m_width);
  return z * std::sqrt(spread * CrossBlockFactor(M) *
                       static_cast<double>(cMax) / static_cast<double>(M));
}

} // namespace ldw
