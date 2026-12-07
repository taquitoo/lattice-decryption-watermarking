// sigma_r_probe: the offset probe of
// docs/dev-logs/apriori-multiblock-2026-10-28/ (offset_probe.cpp) with the
// trapdoor width sigma_R as an argument.
//
// Identical to offset_probe.cpp except:
//  - Setup is reproduced here with TrapdoorGen(params, sigma_R, base, false)
//    instead of engine.Setup() (which passes PKEConfig::sigma = 3.19); s and
//    e0 are still drawn at the engine's 3.19. The engine and PKEConfig are
//    unchanged; offsets come from the engine's own UserKeyGen.
//  - Per batch of `batch` users it also writes the 3 x 3 per-slot sums
//    sum_u y y^H of components 0..2 (batches.bin: batch-major, then slot,
//    then row-major complex doubles), so the analysis can form an unbiased
//    cross-batch estimate of the per-slot defect and jackknife it.
//
// Build (host, OpenFHE system-wide): see build.sh next to this file.
// Run: ./sigma_r_probe <users> <out> <sigma_R> [batch=20]

#include "engine.hpp"

#include <complex>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <string>
#include <vector>

#include "math/dftransform.h"

using namespace ldw;
using lbcrypto::DCRTPoly;
using lbcrypto::Matrix;
using lbcrypto::RLWETrapdoorUtility;

static std::vector<double> CenteredCoefficients(DCRTPoly poly) {
  poly.SetFormat(Format::COEFFICIENT);
  const auto &tower = poly.GetElementAtIndex(0);
  uint64_t q = tower.GetModulus().ConvertToInt();
  std::vector<double> out(tower.GetLength());
  for (size_t i = 0; i < out.size(); ++i) {
    uint64_t v = tower[i].ConvertToInt();
    out[i] = v > q / 2 ? -static_cast<double>(q - v) : static_cast<double>(v);
  }
  return out;
}

static std::vector<std::complex<double>> Slots(const DCRTPoly &poly,
                                               uint32_t M) {
  std::vector<double> x = CenteredCoefficients(poly);
  size_t S = x.size() / 2;
  std::vector<std::complex<double>> z(S);
  for (size_t i = 0; i < S; ++i) {
    z[i] = {x[i], x[i + S]};
  }
  lbcrypto::DiscreteFourierTransform::FFTSpecial(z, M);
  return z;
}

int main(int argc, char **argv) {
  if (argc < 4) {
    std::cerr << "usage: sigma_r_probe <users> <out> <sigma_R> [batch]\n";
    return 2;
  }
  size_t users = std::stoul(argv[1]);
  std::string out = argv[2];
  double sigmaR = std::stod(argv[3]);
  size_t batch = argc > 4 ? std::stoul(argv[4]) : 20;
  PKEConfig config; // production defaults
  CryptoEngine engine(config);
  const size_t N = config.N, S = N / 2, l = engine.Width();
  const double s = engine.OffsetSigma();
  std::cout << "N = " << N << ", l = " << l << ", s = " << s
            << ", sigma_R = " << sigmaR << ", users = " << users << std::endl;

  // Setup, as CryptoEngine::Setup but with the trapdoor at sigma_R
  auto params = engine.GetRingParams();
  auto trapdoorPair = RLWETrapdoorUtility<DCRTPoly>::TrapdoorGen(
      params, sigmaR, config.base, config.balanced);
  const Matrix<DCRTPoly> &a = trapdoorPair.first;
  if (a.GetCols() != l) {
    std::cerr << "width mismatch\n";
    return 1;
  }
  DCRTPoly::DggType dgg(config.sigma);
  auto zeroAlloc = [params]() {
    return DCRTPoly(params, Format::EVALUATION, true);
  };
  Matrix<DCRTPoly> sm(zeroAlloc, l, 1);
  for (size_t i = 0; i < l; ++i) {
    sm(i, 0) = DCRTPoly(dgg, params, Format::COEFFICIENT);
    sm(i, 0).SetFormat(Format::EVALUATION);
  }
  DCRTPoly e0(dgg, params, Format::COEFFICIENT);
  e0.SetFormat(Format::EVALUATION);
  Matrix<DCRTPoly> as = a * sm;
  PublicKey pk{a, as(0, 0) + e0};
  MasterSecretKey msk{sm, trapdoorPair.second};

  std::string cmd = "mkdir -p " + out;
  if (std::system(cmd.c_str()) != 0) {
    return 1;
  }
  std::vector<std::complex<double>> C(S * l * l), P(S * l * l);
  std::vector<std::complex<double>> Cb(S * 9);
  std::ofstream fb(out + "/batches.bin", std::ios::binary);
  size_t nb = 0;
  std::vector<double> coefCross(l * l, 0.0);
  double coefCount = 0;
  for (size_t u = 0; u < users; ++u) {
    UserSecretKey usk = engine.UserKeyGen(pk, msk);
    std::vector<std::vector<std::complex<double>>> y(l);
    std::vector<std::vector<double>> x(l);
    for (size_t c = 0; c < l; ++c) {
      DCRTPoly g = usk.s_i(c, 0) - msk.s(c, 0);
      x[c] = CenteredCoefficients(g);
      y[c] = Slots(g, config.M);
    }
    for (size_t c = 0; c < l; ++c) {
      for (size_t d = 0; d < l; ++d) {
        double acc = 0;
        for (size_t i = 0; i < N; ++i) {
          acc += x[c][i] * x[d][i];
        }
        coefCross[c * l + d] += acc;
      }
    }
    coefCount += N;
    for (size_t k = 0; k < S; ++k) {
      for (size_t c = 0; c < l; ++c) {
        for (size_t d = 0; d < l; ++d) {
          C[(k * l + c) * l + d] += y[c][k] * std::conj(y[d][k]);
          P[(k * l + c) * l + d] += y[c][k] * y[d][k];
        }
      }
      for (size_t c = 0; c < 3; ++c) {
        for (size_t d = 0; d < 3; ++d) {
          Cb[(k * 3 + c) * 3 + d] += y[c][k] * std::conj(y[d][k]);
        }
      }
    }
    if ((u + 1) % batch == 0) {
      fb.write(reinterpret_cast<const char *>(Cb.data()),
               sizeof(std::complex<double>) * Cb.size());
      fb.flush();
      std::fill(Cb.begin(), Cb.end(), std::complex<double>(0.0));
      ++nb;
      std::cout << "  " << (u + 1) << " users" << std::endl;
    }
  }
  fb.close();

  std::cout << "Coefficient domain: std / s per component, and the pooled "
               "correlation matrix (same index)"
            << std::endl;
  for (size_t c = 0; c < l; ++c) {
    std::cout << "  c=" << c << " std/s "
              << std::sqrt(coefCross[c * l + c] / coefCount) / s << "  rho:";
    for (size_t d = 0; d < l; ++d) {
      double rho = coefCross[c * l + d] /
                   std::sqrt(coefCross[c * l + c] * coefCross[d * l + d]);
      std::cout << " " << rho;
    }
    std::cout << std::endl;
  }

  std::ofstream f(out + "/slot_cov.bin", std::ios::binary);
  for (size_t k = 0; k < S; ++k) {
    f.write(reinterpret_cast<const char *>(&C[k * l * l]),
            sizeof(std::complex<double>) * l * l);
    f.write(reinterpret_cast<const char *>(&P[k * l * l]),
            sizeof(std::complex<double>) * l * l);
  }
  {
    std::vector<double> ee(S, 0.0), rr(S, 0.0);
    std::vector<std::complex<double>> er(S, 0.0);
    for (size_t j = 0; j < msk.T.m_e.GetCols(); ++j) {
      std::vector<std::complex<double>> e = Slots(msk.T.m_e(0, j), config.M);
      std::vector<std::complex<double>> r = Slots(msk.T.m_r(0, j), config.M);
      for (size_t k = 0; k < S; ++k) {
        ee[k] += std::norm(e[k]);
        rr[k] += std::norm(r[k]);
        er[k] += e[k] * std::conj(r[k]);
      }
    }
    std::ofstream t(out + "/trapdoor_slots.bin", std::ios::binary);
    for (size_t k = 0; k < S; ++k) {
      double row[4] = {ee[k], rr[k], er[k].real(), er[k].imag()};
      t.write(reinterpret_cast<const char *>(row), sizeof(row));
    }
  }
  std::ofstream meta(out + "/meta.txt");
  meta << N << " " << l << " " << users << " " << s << std::endl;
  std::ofstream meta2(out + "/meta_probe.txt");
  meta2 << "sigma_R " << sigmaR << "\nbatch " << batch << "\nbatches " << nb
        << "\nR_cols " << msk.T.m_e.GetCols() << std::endl;
  std::cout << "wrote " << out << std::endl;
  return 0;
}
