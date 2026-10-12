// Production parameters (paper §7): N = 2^15 with the calibrated Delta gives
// sigma_w ~ 0.05 pt, width 8, and the no-wrap bound covers A3 pages.
#include "test_util.hpp"

int main() {
  std::cout << "[production]" << std::endl;
  // 6. Production parameters (Sec 7): the default Delta yields sigma_w ~ 0.05
  // pt and page coordinates fit the no-wrap bound (Eq 14)
  std::cout << "[+] Production parameters (N = 2^15, defaults)" << std::endl;
  CryptoEngine prod;
  auto [prodPk, prodMsk] = prod.Setup();
  std::cout << "    public key width l = " << prodPk.a.GetCols()
            << " (6 gadget digits + 2)" << std::endl;
  Check(prodPk.a.GetCols() == 8, "trapdoor has 6 gadget digits (b = 2^10)");

  UserSecretKey prodUser = prod.UserKeyGen(prodPk, prodMsk);
  auto [prodCt, prodRecord] =
      prod.Encrypt(prodPk, std::vector<double>(prod.SlotCount(), 842.0));
  std::vector<double> prodW =
      prod.ExpectedWatermark(prodRecord, prodUser, prodMsk);
  double sigmaW = std::sqrt(Dot(prodW, prodW) / prodW.size());
  std::cout << "    sigma_w = " << sigmaW
            << " pt, max coordinate = " << prod.MaxAbsValue() << " pt"
            << std::endl;
  // One record of 16,384 slots: the sample std varies by ~0.6% (kurtosis
  // 3.375), plus the default Delta's +-1% calibration, so 10% is a margin of
  // more than 5 sigma (false-failure probability < 1e-7, F9)
  Check(sigmaW > 0.045 && sigmaW < 0.055, "sigma_w is within 10% of 0.05 pt");
  Check(prod.MaxAbsValue() > 1191, "A3 page coordinates (1191 pt) fit");

  std::vector<double> prodDec = prod.DecryptSignal(prodUser, prodCt);
  Check(MaxAbs(Sub(Sub(prodDec, std::vector<double>(prodDec.size(), 842.0)),
                   prodW)) < 1e-4,
        "decryption = coordinates + expected watermark");

  Check(ThrowsInvalid([&, &key = prodPk] {
          prod.Encrypt(key, {prod.MaxAbsValue() + 1});
        }),
        "Encrypt rejects values beyond the no-wrap bound");
  return Finish("production");
}
