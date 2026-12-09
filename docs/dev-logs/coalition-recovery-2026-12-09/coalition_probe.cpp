// Probe: can l + 1 colluders recover e1 (and so the clean plaintext) from
// their keys and the public ciphertext alone?
// y_m = centered(<c0, s_m - s_0> mod q) = <e1, g_m - g_0> exactly over Z,
// since <a, g> = 0 mod q and |<e1, delta>| << q/2. Solve D e1 = y over the
// field K = Q[X]/(X^N + 1), slot by slot in the canonical embedding.
#include "test_util.hpp"

#include <complex>
using lbcrypto::DCRTPoly;

using cd = std::complex<double>;

// Evaluate integer polynomial p at the odd powers zeta^(2k+1), k < N/2
static std::vector<cd> EvalHalf(const std::vector<double> &p) {
  size_t N = p.size();
  std::vector<cd> out(N / 2);
  for (size_t k = 0; k < N / 2; ++k) {
    double t = M_PI * double(2 * k + 1) / double(N);
    cd acc = 0;
    for (size_t j = 0; j < N; ++j) {
      double ang = t * double(j);
      acc += p[j] * cd(std::cos(ang), std::sin(ang));
    }
    out[k] = acc;
  }
  return out;
}

// Back to coefficients from the N/2 values (the other half are conjugates)
static std::vector<double> Interp(const std::vector<cd> &v, size_t N) {
  std::vector<double> c(N);
  for (size_t j = 0; j < N; ++j) {
    cd acc = 0;
    for (size_t k = 0; k < N / 2; ++k) {
      double ang = -M_PI * double(2 * k + 1) * double(j) / double(N);
      acc += v[k] * cd(std::cos(ang), std::sin(ang));
    }
    c[j] = 2.0 * acc.real() / double(N);
  }
  return c;
}

static std::vector<cd> Solve(std::vector<std::vector<cd>> A,
                             std::vector<cd> b) {
  size_t n = b.size();
  for (size_t col = 0; col < n; ++col) {
    size_t piv = col;
    for (size_t r = col + 1; r < n; ++r)
      if (std::abs(A[r][col]) > std::abs(A[piv][col]))
        piv = r;
    std::swap(A[col], A[piv]);
    std::swap(b[col], b[piv]);
    for (size_t r = col + 1; r < n; ++r) {
      cd f = A[r][col] / A[col][col];
      for (size_t c = col; c < n; ++c)
        A[r][c] -= f * A[col][c];
      b[r] -= f * b[col];
    }
  }
  std::vector<cd> x(n);
  for (size_t i = n; i-- > 0;) {
    cd s = b[i];
    for (size_t c = i + 1; c < n; ++c)
      s -= A[i][c] * x[c];
    x[i] = s / A[i][i];
  }
  return x;
}

int main() {
  PKEConfig config = SmallConfig();
  CryptoEngine engine(config);
  auto [pk, msk] = engine.Setup();
  size_t l = engine.Width();
  size_t N = config.N;
  std::vector<UserSecretKey> users;
  for (size_t i = 0; i <= l; ++i)
    users.push_back(engine.UserKeyGen(pk, msk));

  std::mt19937_64 rng(7);
  std::uniform_real_distribution<double> coordDist(0.0, 842.0);
  std::vector<double> coords(engine.SlotCount());
  for (double &c : coords)
    c = coordDist(rng);
  auto [ct, record] = engine.Encrypt(pk, coords);

  // D[m][j] = slots of delta_{m,j}; y[m] = slots of centered <c0, delta_m>
  std::vector<std::vector<std::vector<cd>>> D(l,
                                              std::vector<std::vector<cd>>(l));
  std::vector<std::vector<cd>> Y(l);
  double maxY = 0;
  for (size_t m = 0; m < l; ++m) {
    DCRTPoly acc = ct.c0(0, 0) * (users[m + 1].s_i(0, 0) - users[0].s_i(0, 0));
    for (size_t j = 0; j < l; ++j) {
      DCRTPoly d = users[m + 1].s_i(j, 0) - users[0].s_i(j, 0);
      if (j > 0)
        acc += ct.c0(0, j) * d;
      D[m][j] = EvalHalf(Centered(d));
    }
    std::vector<double> y = Centered(acc);
    for (double v : y)
      maxY = std::max(maxY, std::fabs(v));
    Y[m] = EvalHalf(y);
  }
  std::cout << "max |y| = " << maxY << " (q/2 = " << Sci(std::pow(2.0, 57))
            << ")\n";

  std::vector<std::vector<cd>> E(l, std::vector<cd>(N / 2));
  for (size_t k = 0; k < N / 2; ++k) {
    std::vector<std::vector<cd>> A(l, std::vector<cd>(l));
    std::vector<cd> b(l);
    for (size_t m = 0; m < l; ++m) {
      for (size_t j = 0; j < l; ++j)
        A[m][j] = D[m][j][k];
      b[m] = Y[m][k];
    }
    std::vector<cd> x = Solve(A, b);
    for (size_t j = 0; j < l; ++j)
      E[j][k] = x[j];
  }
  size_t wrong = 0;
  double maxDev = 0;
  for (size_t j = 0; j < l; ++j) {
    std::vector<double> rec = Interp(E[j], N);
    std::vector<double> truth = Centered(record.e1(0, j));
    for (size_t i = 0; i < N; ++i) {
      maxDev = std::max(maxDev, std::fabs(rec[i] - truth[i]));
      if (std::llround(rec[i]) != std::llround(truth[i]))
        ++wrong;
    }
  }
  std::cout << "e1 coefficients wrong after rounding: " << wrong << " of "
            << l * N << ", max |recovered - true| = " << maxDev << "\n";

  // With e1 (rounded), u = c0_0 - e1_0 (a_0 = 1); then Decode(c1 - u b)
  // = m + e2 / Delta: the clean plaintext. Built as a "decryption" of
  // ([u, 0, ...], c1) with the "key" [b, 0, ...].
  std::vector<double> e10 = Interp(E[0], N);
  DCRTPoly e1rec = record.e1(0, 0); // same parameters; overwrite below
  {
    e1rec.SetFormat(Format::COEFFICIENT);
    auto tower = e1rec.GetElementAtIndex(0);
    uint64_t q = tower.GetModulus().ConvertToInt();
    for (size_t i = 0; i < N; ++i) {
      int64_t v = std::llround(e10[i]);
      tower[i] = v < 0 ? q - uint64_t(-v) : uint64_t(v);
    }
    e1rec.SetElementAtIndex(0, tower);
    e1rec.SetFormat(Format::EVALUATION);
  }
  DCRTPoly u = ct.c0(0, 0) - e1rec;
  std::cout << "recovered u: max |coef| = " << MaxAbs(Centered(u)) << "\n";
  ldw::Ciphertext fake = ct;
  UserSecretKey bKey = users[0];
  for (size_t j = 0; j < l; ++j) {
    fake.c0(0, j) = j == 0 ? u : u - u;
    bKey.s_i(j, 0) = j == 0 ? pk.b : pk.b - pk.b;
  }
  std::vector<double> clean = engine.DecryptSignal(bKey, fake);
  std::cout << "attacker's clean plaintext: max |m' - m| = "
            << MaxAbs(Sub(clean, coords)) << " pt\n";
  std::cout << "user 0's copy: max |copy - m| = "
            << MaxAbs(Sub(engine.DecryptSignal(users[0], ct), coords))
            << " pt\n";
  return 0;
}
