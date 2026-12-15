// Dumps raw coefficients mod q (no attack math here): q, N, l, nslots, Delta,
// 9 user keys s_i, c0, c1, a, b, the true e1 (for checking only), coords.
#include "test_util.hpp"
#include <cstdio>
using lbcrypto::DCRTPoly;
static void W(FILE *f, DCRTPoly p) {
  p.SetFormat(Format::COEFFICIENT);
  const auto &t = p.GetElementAtIndex(0);
  for (size_t i = 0; i < t.GetLength(); ++i) {
    uint64_t v = t[i].ConvertToInt();
    fwrite(&v, 8, 1, f);
  }
}
int main(int argc, char **argv) {
  PKEConfig config =
      std::string(argv[1]) == "small" ? SmallConfig() : PKEConfig();
  CryptoEngine engine(config);
  auto [pk, msk] = engine.Setup();
  uint64_t l = engine.Width(), N = config.N, users = l + 1,
           ns = engine.SlotCount();
  std::vector<UserSecretKey> us;
  for (size_t i = 0; i < users; ++i)
    us.push_back(engine.UserKeyGen(pk, msk));
  std::mt19937_64 rng(std::random_device{}());
  std::uniform_real_distribution<double> cd(0.0, 842.0);
  std::vector<double> coords(ns);
  for (double &c : coords)
    c = cd(rng);
  auto [ct, rec] = engine.Encrypt(pk, coords);
  std::vector<double> copy0 = engine.DecryptSignal(us[0], ct);
  uint64_t q = ct.c1.GetElementAtIndex(0).GetModulus().ConvertToInt();
  FILE *f = fopen(argv[2], "wb");
  uint64_t hdr[5] = {q, N, l, users, ns};
  fwrite(hdr, 8, 5, f);
  double delta = config.scale;
  fwrite(&delta, 8, 1, f);
  for (auto &u : us)
    for (size_t j = 0; j < l; ++j)
      W(f, u.s_i(j, 0));
  for (size_t j = 0; j < l; ++j)
    W(f, ct.c0(0, j));
  W(f, ct.c1);
  for (size_t j = 0; j < l; ++j)
    W(f, pk.a(0, j));
  W(f, pk.b);
  for (size_t j = 0; j < l; ++j)
    W(f, rec.e1(0, j));
  fwrite(coords.data(), 8, ns, f);
  fwrite(copy0.data(), 8, ns, f);
  fclose(f);
  std::cout << "dumped N=" << N << " q=" << q << " l=" << l << "\n";
}
