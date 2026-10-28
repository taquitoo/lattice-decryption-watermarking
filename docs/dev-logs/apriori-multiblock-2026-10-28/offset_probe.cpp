// Offset component probe (a-priori multi-block correction, step 2): are the
// l components of an MP12 offset g = s_i - s uncorrelated, slot by slot?
//
// The per-trace bound (A15) takes an innocent score's variance to be
// s^2 ||L^T w||^2, i.e. covariance s^2 I over the offset's coefficients. In
// the slot domain that is: at every slot k the l values y_c = sigma(g_c)_k
// are uncorrelated, each with E|y|^2 = N s^2 and E[y y] = 0 (circular).
// GaussSamp adds a perturbation p to [R; I] z precisely so that the sum is
// spherical; this probe measures it at production size.
//
// For U users it accumulates, per slot k, C_k = sum_u y y^H and
// P_k = sum_u y y^T (l x l complex), writes them to <out>/slot_cov.bin
// (k-major, C then P, row-major complex doubles), and prints the pooled
// coefficient-domain correlation. analyze_probe.py compares them with the
// null (independent circular Gaussians, same U). It also writes the
// trapdoor's per-slot energies to <out>/trapdoor_slots.bin: for each slot k,
// sum_j |sigma(e_j)_k|^2, sum_j |sigma(r_j)_k|^2 and sum_j sigma(e_j)_k
// conj(sigma(r_j)_k) (OpenFHE's R = [e; r], one column per gadget digit),
// as four doubles (the last one complex), so the analysis can test whether a
// slot's covariance follows R's.
//
// Build against the engine (from the worktree root, after cmake --build):
// compile with test_tracing's flags (build/host/CMakeFiles/test_tracing.dir/
// flags.make) and link like it (link.txt), with build/host/libcrypto_engine.a,
// into build/offset_probe.
// Run: build/offset_probe 200 build/offset-probe

#include "engine.hpp"

#include <complex>
#include <fstream>
#include <iostream>
#include <string>
#include <vector>

#include "math/dftransform.h"

using namespace ldw;
using lbcrypto::DCRTPoly;

static std::vector<std::complex<double>> Slots(const DCRTPoly &poly,
                                               uint32_t M);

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
  // The slot values, as CryptoEngine::Embed computes them (scale 1)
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
  size_t users = argc > 1 ? std::stoul(argv[1]) : 200;
  std::string out = argc > 2 ? argv[2] : "build/offset-probe";
  PKEConfig config; // production defaults
  CryptoEngine engine(config);
  const size_t N = config.N, S = N / 2, l = engine.Width();
  const double s = engine.OffsetSigma();
  std::cout << "N = " << N << ", l = " << l << ", s = " << s
            << ", users = " << users << std::endl;

  auto [pk, msk] = engine.Setup();
  std::vector<std::complex<double>> C(S * l * l), P(S * l * l);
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
    }
    if ((u + 1) % 20 == 0) {
      std::cout << "  " << (u + 1) << " users" << std::endl;
    }
  }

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

  std::string cmd = "mkdir -p " + out;
  if (std::system(cmd.c_str()) != 0) {
    return 1;
  }
  std::ofstream f(out + "/slot_cov.bin", std::ios::binary);
  for (size_t k = 0; k < S; ++k) {
    f.write(reinterpret_cast<const char *>(&C[k * l * l]),
            sizeof(std::complex<double>) * l * l);
    f.write(reinterpret_cast<const char *>(&P[k * l * l]),
            sizeof(std::complex<double>) * l * l);
  }
  {
    // The trapdoor's per-slot energies (see the header)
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
  std::cout << "wrote " << out << "/slot_cov.bin" << std::endl;
  return 0;
}
